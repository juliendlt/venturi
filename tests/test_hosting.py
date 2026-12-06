"""Hébergement sur GitHub Actions et stockage objet S3 (ADR 0016), sans réseau."""

import io
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from venturi.adapters.local_landing import LocalLandingStore
from venturi.adapters.s3 import split_uri
from venturi.adapters.s3_landing import S3LandingStore
from venturi.app.export import _run_ids, export
from venturi.config import PROJECT_ROOT, load_landing, load_platform, load_tables, platform_config_path
from venturi.core.context import Context
from venturi.core.model.platform_model import PlatformModel
from venturi.core.run import RunRecorder
from venturi.pipeline.landing.versioned_files import LandingVersionedFiles
from venturi.state import pull, push


class FakeS3:
    """Le sous-ensemble de l'API boto3 utilisé par les adaptateurs, en mémoire."""

    def __init__(self):
        self.objects: dict[tuple[str, str], tuple[bytes, datetime]] = {}

    def put_object(self, Bucket, Key, Body):
        self.objects[(Bucket, Key)] = (Body, datetime.now(UTC))

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)][0])}

    def delete_object(self, Bucket, Key):
        del self.objects[(Bucket, Key)]

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        client = self

        class Paginator:
            def paginate(self, Bucket, Prefix):
                contents = [
                    {"Key": key, "Size": len(body), "LastModified": modified}
                    for (bucket, key), (body, modified) in client.objects.items()
                    if bucket == Bucket and key.startswith(Prefix)
                ]
                yield {"Contents": contents} if contents else {}

        return Paginator()

    def upload_file(self, filename, bucket, key):
        self.put_object(bucket, key, Path(filename).read_bytes())

    def download_file(self, bucket, key, filename):
        from botocore.exceptions import ClientError

        if (bucket, key) not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        Path(filename).write_bytes(self.objects[(bucket, key)][0])


def test_split_uri():
    assert split_uri("s3a://lake/venturi/data/raw/a.csv") == ("lake", "venturi/data/raw/a.csv")
    assert split_uri("s3://lake/venturi") == ("lake", "venturi")


def test_s3_landing_save_list_read_purge():
    client = FakeS3()
    landing = S3LandingStore(client, "lake", "/venturi/")
    assert landing.resolve("data/raw/odre/eco2mix/") == "s3a://lake/venturi/data/raw/odre/eco2mix/"

    old = landing.save("data/raw/odre/eco2mix/", b"a\n1\n", "csv", datetime(2026, 1, 1, tzinfo=UTC))
    assert old.path == "s3a://lake/venturi/data/raw/odre/eco2mix/20260101T000000Z.csv"
    client.objects[("lake", split_uri(old.path)[1])] = (b"a\n1\n", datetime.now(UTC) - timedelta(days=10))
    new = landing.save("data/raw/odre/eco2mix/", b"a\n2\n", "csv", datetime.now(UTC))
    # Un sous-dossier n'est pas un fichier du dossier, comme sur la landing locale.
    landing.put("data/raw/odre/eco2mix/archive", "x.csv", b"x")

    files = landing.list_files("data/raw/odre/eco2mix")
    assert [file.path for file in files] == [new.path, old.path]
    assert landing.read(new.path) == b"a\n2\n"
    assert landing.purge("data/raw/odre/eco2mix/", datetime.now(UTC) - timedelta(days=1)) == 1
    assert [file.path for file in landing.list_files("data/raw/odre/eco2mix/")] == [new.path]


def test_local_landing_put_keeps_the_name(tmp_path):
    landed = LocalLandingStore(tmp_path).put("data/raw/geo/", "regions.geojson", b"{}")
    assert Path(landed.path) == tmp_path / "data/raw/geo/regions.geojson"
    assert landed.size_bytes == 2


def _context(project_root: Path, store, landing_store) -> Context:
    return Context(
        spark_provider=None, tables=load_tables(), landing=load_landing(), logger=logging.getLogger("venturi.test"),
        project_root=project_root, run=RunRecorder(store, "r1"), source_client=None, landing_store=landing_store,
    )


def _versioned_folders(root: Path) -> list[Path]:
    """Crée un fichier dans chaque dossier de jeu versionné (sans bloc `extract`)."""
    folders = []
    for _source, _key, landing in load_landing().items():
        if landing.extract is None:
            folder = root / landing.file_path
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "file.csv").write_bytes(b"a;b\n1;2\n")
            folders.append(folder)
    return folders


def test_versioned_files_are_copied_once_to_a_remote_landing(tmp_path, store):
    folders = _versioned_folders(tmp_path)
    assert folders
    client = FakeS3()
    context = _context(tmp_path, store, S3LandingStore(client, "lake", "venturi"))

    LandingVersionedFiles().run(context)
    assert len(client.objects) == len(folders)
    first = dict(client.objects)
    LandingVersionedFiles().run(context)
    assert client.objects == first


def test_versioned_files_do_nothing_on_the_local_landing(tmp_path, store):
    _versioned_folders(tmp_path)
    landing = LocalLandingStore(tmp_path)
    LandingVersionedFiles().run(_context(tmp_path, store, landing))
    for _source, _key, model in load_landing().items():
        if model.extract is None:
            assert [Path(file.path).name for file in landing.list_files(model.file_path)] == ["file.csv"]


def test_state_pull_then_push(tmp_path):
    import sqlite3

    client = FakeS3()
    database = tmp_path / "monitoring" / "venturi.db"
    assert pull(client, "lake", "venturi/db", database) is False
    assert push(client, "lake", "venturi/db", tmp_path / "absente.db") is False

    with sqlite3.connect(database) as connection:
        connection.execute("create table runs (id text)")
        connection.execute("insert into runs values ('r1')")
    connection.close()
    assert push(client, "lake", "venturi/db", database) is True

    restored = tmp_path / "ci" / "venturi.db"
    assert pull(client, "lake", "venturi/db", restored) is True
    connection = sqlite3.connect(restored)
    assert connection.execute("select id from runs").fetchall() == [("r1",)]
    connection.close()


def _platform(**storage) -> dict:
    platform = load_platform().model_dump()
    platform["storage"].update(storage)
    return platform


def test_s3_storage_requires_its_settings():
    with pytest.raises(ValidationError, match="storage.s3"):
        PlatformModel.model_validate(_platform(lake="s3"))
    with pytest.raises(ValidationError, match="storage.s3"):
        PlatformModel.model_validate(_platform(landing="s3"))
    platform = _platform()
    platform["monitoring"]["backup"] = "s3"
    with pytest.raises(ValidationError, match="storage.s3"):
        PlatformModel.model_validate(platform)


def test_ci_platform_is_chosen_by_environment(monkeypatch):
    monkeypatch.setenv("VENTURI_PLATFORM", "config/platform.ci.yaml")
    assert platform_config_path() == PROJECT_ROOT / "config/platform.ci.yaml"
    platform = load_platform()
    assert (platform.storage.lake, platform.storage.landing, platform.monitoring.backup) == ("s3", "s3", "s3")
    assert platform.scheduler.grace_minutes > 0
    monkeypatch.delenv("VENTURI_PLATFORM")
    assert load_platform().storage.lake == "local"


def test_run_ids_are_found_at_any_depth():
    payload = [{"run_id": "a", "runs": [{"run_id": "b"}, {"run_id": None}]}, {"last": {"run_id": "c"}}, "run_id"]
    assert _run_ids(payload) == {"a", "b", "c"}


def test_export_refuses_a_folder_that_is_not_an_export(tmp_path):
    (tmp_path / "notes.txt").write_text("à garder", encoding="utf-8")
    with pytest.raises(SystemExit):
        export(tmp_path)
    assert (tmp_path / "notes.txt").exists()
