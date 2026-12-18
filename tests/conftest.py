import io
from datetime import UTC, datetime

import pytest

from venturi.core.context import LocalExecutionContext


class FakeS3:
    """Le sous-ensemble de l'API boto3 utilisé par le stockage S3, en mémoire."""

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


class NoSparkExecutionContext(LocalExecutionContext):
    """Environnement local sans session Spark : pour les étapes qui n'en ont pas besoin."""

    def get_spark(self, app_name):
        return None


@pytest.fixture
def local_execution(tmp_path) -> NoSparkExecutionContext:
    """Environnement local dont les données sont dans un dossier temporaire."""
    return NoSparkExecutionContext(data_dir=tmp_path / "data")


@pytest.fixture
def fake_s3() -> FakeS3:
    return FakeS3()
