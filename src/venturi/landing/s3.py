"""Landing sur un stockage objet compatible S3 (ADR 0016).

Un fichier déposé est un objet `<prefix>/<file_path><horodatage>.<extension>`.
Spark le lit par `s3a://` ; l'application et la supervision par l'API S3.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..s3 import split_uri
from .base import LandedFile, LandingStore


class S3LandingStore(LandingStore):
    def __init__(self, client: Any, bucket: str, prefix: str):
        self.client = client
        self.bucket = bucket
        self.prefix = prefix.strip("/")

    def _key(self, file_path: str) -> str:
        return f"{self.prefix}/{file_path.strip('/')}/"

    def _uri(self, key: str) -> str:
        return f"s3a://{self.bucket}/{key}"

    def resolve(self, file_path: str) -> str:
        return self._uri(self._key(file_path))

    def save(self, file_path: str, content: bytes, extension: str, landed_at: datetime) -> LandedFile:
        return self.put(file_path, f"{landed_at.astimezone(UTC):%Y%m%dT%H%M%SZ}.{extension}", content)

    def put(self, file_path: str, name: str, content: bytes) -> LandedFile:
        # Un objet S3 n'est visible qu'une fois entièrement écrit : pas de fichier temporaire.
        key = self._key(file_path) + name
        self.client.put_object(Bucket=self.bucket, Key=key, Body=content)
        return LandedFile(self._uri(key), len(content), datetime.now(UTC))

    def read(self, path: str) -> bytes:
        bucket, key = split_uri(path)
        return self.client.get_object(Bucket=bucket, Key=key)["Body"].read()

    def list_files(self, file_path: str) -> list[LandedFile]:
        prefix = self._key(file_path)
        files = []
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix):
            for item in page.get("Contents", []):
                name = item["Key"][len(prefix):]
                # Seuls les fichiers du dossier lui-même, comme la landing locale.
                if name and "/" not in name and not name.startswith("."):
                    files.append(LandedFile(self._uri(item["Key"]), item["Size"], item["LastModified"].astimezone(UTC)))
        return sorted(files, key=lambda file: file.modified_at, reverse=True)

    def purge(self, file_path: str, before: datetime) -> int:
        old = [file for file in self.list_files(file_path) if file.modified_at < before]
        for file in old:
            self.client.delete_object(Bucket=self.bucket, Key=split_uri(file.path)[1])
        return len(old)
