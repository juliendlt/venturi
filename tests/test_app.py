"""Application : cache des jeux de données et supervision, avec un faux lecteur de tables."""

import gzip
import json
from datetime import UTC, datetime

from venturi.app.monitoring import MonitoringService
from venturi.app.server import DatasetCache
from venturi.config import load_jobs, load_landing, load_tables
from venturi.ports.monitoring import Run, RunStatus
from venturi.ports.tables import TableInfo


class FakeReader:
    def __init__(self):
        self.version = 0
        self.reads = 0

    def info(self, table):
        return TableInfo(self.version, datetime(2026, 12, 5, tzinfo=UTC), 3)

    def read(self, table, columns):
        self.reads += 1
        return [{column: 1 for column in columns}]


class FakeLanding:
    def list_files(self, file_path):
        return []


def test_dataset_is_rebuilt_only_when_version_changes():
    reader = FakeReader()
    table = load_tables().gold["wind_farm"]
    cache = DatasetCache(reader, [table], lambda: reader.read(table, ["farm_id"]), refresh_seconds=0)

    assert json.loads(gzip.decompress(cache.get())) == [{"farm_id": 1}]
    cache.get()
    assert reader.reads == 1
    reader.version = 1
    cache.get()
    assert reader.reads == 2


def test_failed_rebuild_keeps_previous_body():
    reader = FakeReader()
    calls = {"n": 0}

    def build():
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("table illisible")
        return [1]

    cache = DatasetCache(reader, [load_tables().gold["wind_farm"]], build, refresh_seconds=0)
    first = cache.get()
    reader.version = 1
    assert cache.get() == first


def test_overview_lists_every_pipeline_with_never_run_status(store):
    store.start(Run("r1", "bronze.wind_farm", RunStatus.FAILED, datetime.now(UTC), job="oreol", error="boom"))
    service = MonitoringService(store, FakeReader(), FakeLanding(), load_tables(), load_landing(), load_jobs)

    overview = service.overview()
    by_name = {p["name"]: p for p in overview["pipelines"]}
    assert by_name["bronze.wind_farm"]["last_run"]["status"] == "failed"
    assert by_name["gold.wind_farm"]["last_run"] is None
    assert overview["summary"]["failed_24h"] == 1
    assert [run["error"] for run in overview["errors_24h"]] == ["boom"]
    # Pipelines triés par zone : bronze avant silver avant gold.
    zones = [p["zone"] for p in overview["pipelines"]]
    assert zones == sorted(zones, key=["landing", "bronze", "silver", "gold"].index)


def test_freshness_reports_missing_sources_and_tables(store):
    service = MonitoringService(store, FakeReader(), FakeLanding(), load_tables(), load_landing(), load_jobs)
    freshness = service.freshness()
    assert all(source["file_count"] == 0 for source in freshness["sources"])
    assert all(table["version"] == 0 for table in freshness["tables"])
