"""Composition : assemble les adaptateurs choisis dans `config/platform.yaml` (ADR 0013).

C'est le seul module, avec les points d'entrée, qui importe `venturi.adapters`.
Ajouter un adaptateur : l'écrire dans `adapters/`, ajouter sa valeur au `Literal` du
modèle de config, puis sa branche ici.
"""

from __future__ import annotations

from pathlib import Path

from .core.model.platform_model import PlatformModel
from .ports.landing import LandingStore
from .ports.monitoring import RunStore
from .ports.source import SourceClient
from .ports.tables import TableReader


def build_run_store(platform: PlatformModel, project_root: Path) -> RunStore:
    match platform.monitoring.adapter:
        case "sqlite":
            from .adapters.sqlite_run_store import SqliteRunStore

            return SqliteRunStore(project_root / platform.monitoring.path)


def build_source_client(platform: PlatformModel) -> SourceClient:
    from .adapters.http_source import HttpSourceClient

    return HttpSourceClient(
        timeout_seconds=platform.http.timeout_seconds,
        retries=platform.http.retries,
        backoff_seconds=platform.http.backoff_seconds,
        user_agent=platform.http.user_agent,
    )


def build_landing_store(platform: PlatformModel, project_root: Path) -> LandingStore:
    match platform.storage.landing:
        case "local":
            from .adapters.local_landing import LocalLandingStore

            return LocalLandingStore(project_root)
        case "s3":
            from .adapters.s3 import s3_client
            from .adapters.s3_landing import S3LandingStore

            s3 = platform.storage.s3
            return S3LandingStore(s3_client(s3), s3.bucket, s3.prefix)


def build_table_reader(platform: PlatformModel, project_root: Path) -> TableReader:
    match platform.storage.table_reader:
        case "deltalake":
            from .adapters.delta_table_reader import DeltaLakeTableReader

            if platform.storage.lake == "s3":
                from .adapters.s3 import deltalake_options

                s3 = platform.storage.s3
                return DeltaLakeTableReader(f"s3://{s3.bucket}/{s3.prefix}", deltalake_options(s3))
            return DeltaLakeTableReader(project_root)


def build_s3_client(platform: PlatformModel):
    """Client du stockage objet déclaré dans `storage.s3` (copie de la supervision)."""
    from .adapters.s3 import s3_client

    return s3_client(platform.storage.s3)
