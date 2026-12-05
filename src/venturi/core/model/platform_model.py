from typing import Literal

from pydantic import BaseModel, ConfigDict


class MonitoringModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adapter: Literal["sqlite"]
    path: str
    retention_days: int = 30


class HttpModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timeout_seconds: float = 30
    retries: int = 3
    backoff_seconds: float = 5
    user_agent: str = "venturi-data-prep"


class StorageModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Dépôt des fichiers bruts extraits.
    landing: Literal["local"]
    # Lecture des tables par l'application, sans Spark.
    table_reader: Literal["deltalake"]


class ServerModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = 8050
    # Délai minimal entre deux vérifications de la version d'une table.
    refresh_seconds: int = 30


class SchedulerModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Délai entre deux vérifications des jobs à lancer.
    poll_seconds: int = 30
    # Au-delà, le job est arrêté et ses runs en cours passent en échec.
    job_timeout_minutes: int = 60


class PlatformModel(BaseModel):
    """Services techniques de la plateforme et adaptateurs choisis (ADR 0013)."""

    model_config = ConfigDict(extra="forbid")

    monitoring: MonitoringModel
    http: HttpModel
    storage: StorageModel
    server: ServerModel
    scheduler: SchedulerModel
