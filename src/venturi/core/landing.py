"""Landing : dépôt des fichiers bruts extraits des sources, sur disque ou sur S3.

Chaque extraction dépose un fichier horodaté (`20261214T154020Z.csv`) dans le dossier
de sa source. Le bronze relit tout le dossier ; les fichiers trop anciens sont purgés.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path

from .settings import S3, Settings


def file_name(landed_at: datetime, extension: str) -> str:
    return f"{landed_at.astimezone(UTC):%Y%m%dT%H%M%SZ}.{extension}"


def s3_client(s3: S3):
    """Client boto3 du stockage objet ; les clés viennent des variables d'environnement AWS."""
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=s3.endpoint,
        region_name=s3.region,
        # Les sommes de contrôle ajoutées par défaut depuis boto3 1.36 ne sont pas
        # acceptées par tous les stockages compatibles S3.
        config=Config(request_checksum_calculation="when_required", response_checksum_validation="when_required"),
    )


class Landing(ABC):
    @abstractmethod
    def save(self, folder: str, content: bytes, extension: str, landed_at: datetime) -> str:
        """Dépose `content` dans `folder` (`odre/eco2mix_regional`) ; retourne son emplacement."""

    @abstractmethod
    def purge(self, folder: str, before: datetime) -> int:
        """Supprime les fichiers déposés avant `before` ; retourne leur nombre."""

    @abstractmethod
    def spark_uri(self, folder: str) -> str:
        """Emplacement du dossier pour Spark."""


class LocalLanding(Landing):
    def __init__(self, root: Path):
        self.root = root

    def save(self, folder: str, content: bytes, extension: str, landed_at: datetime) -> str:
        directory = self.root / folder
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / file_name(landed_at, extension)
        # Fichier temporaire puis renommage : Spark ne lit jamais un fichier à moitié écrit.
        partial = target.with_name(f".{target.name}.partial")
        partial.write_bytes(content)
        partial.replace(target)
        return str(target)

    def purge(self, folder: str, before: datetime) -> int:
        directory = self.root / folder
        if not directory.is_dir():
            return 0
        removed = 0
        for path in directory.iterdir():
            modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
            if path.is_file() and not path.name.startswith(".") and modified < before:
                path.unlink()
                removed += 1
        return removed

    def spark_uri(self, folder: str) -> str:
        return str(self.root / folder)


class S3Landing(Landing):
    def __init__(self, s3: S3, client=None):
        self.s3 = s3
        self._client = client

    @property
    def client(self):
        if self._client is None:
            self._client = s3_client(self.s3)
        return self._client

    def _prefix(self, folder: str) -> str:
        return f"{self.s3.prefix}/data/raw/{folder.strip('/')}/"

    def save(self, folder: str, content: bytes, extension: str, landed_at: datetime) -> str:
        # Un objet S3 n'est visible qu'une fois entièrement écrit : pas de fichier temporaire.
        key = self._prefix(folder) + file_name(landed_at, extension)
        self.client.put_object(Bucket=self.s3.bucket, Key=key, Body=content)
        return f"s3://{self.s3.bucket}/{key}"

    def purge(self, folder: str, before: datetime) -> int:
        old = []
        pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.s3.bucket, Prefix=self._prefix(folder))
        for page in pages:
            old += [item["Key"] for item in page.get("Contents", []) if item["LastModified"] < before]
        for key in old:
            self.client.delete_object(Bucket=self.s3.bucket, Key=key)
        return len(old)

    def spark_uri(self, folder: str) -> str:
        return f"s3a://{self.s3.bucket}/{self._prefix(folder)}"


def make_landing(settings: Settings) -> Landing:
    if settings.s3 is None:
        return LocalLanding(Path(settings.uri("raw")))
    return S3Landing(settings.s3)
