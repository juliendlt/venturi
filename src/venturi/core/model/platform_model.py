from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator


class MonitoringModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adapter: Literal["sqlite"]
    path: str
    retention_days: int = 30
    # Copie de la base sur le stockage objet entre deux exécutions : en CI, chaque
    # run démarre sur une machine vierge (`venturi-state pull` / `push`).
    backup: Literal["none", "s3"] = "none"


class HttpModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timeout_seconds: float = 30
    retries: int = 3
    backoff_seconds: float = 5
    user_agent: str = "venturi-data-prep"


class S3Model(BaseModel):
    """Stockage objet compatible S3 (AWS S3, Backblaze B2…). Les clés d'accès ne sont
    jamais dans la config : variables d'environnement AWS_ACCESS_KEY_ID et
    AWS_SECRET_ACCESS_KEY."""

    model_config = ConfigDict(extra="forbid")

    bucket: str
    # Dossier racine du projet dans le bucket.
    prefix: str = "venturi"
    # Absent pour AWS S3 ; URL du service pour un stockage compatible.
    endpoint: str | None = None
    region: str


class StorageModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Tables Delta (bronze, silver, gold) : disque local sous le projet, ou S3.
    lake: Literal["local", "s3"] = "local"
    # Dépôt des fichiers bruts extraits.
    landing: Literal["local", "s3"]
    # Lecture des tables par l'application, sans Spark.
    table_reader: Literal["deltalake"]
    s3: S3Model | None = None

    @model_validator(mode="after")
    def _s3_declared(self) -> "StorageModel":
        if self.s3 is None and "s3" in (self.lake, self.landing):
            raise ValueError("storage.s3 est requis quand lake ou landing vaut s3")
        return self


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
    # Avance tolérée sur `every_minutes` : retard d'un déclencheur externe (cron de la CI).
    grace_minutes: int = 0


class PlatformModel(BaseModel):
    """Services techniques de la plateforme et adaptateurs choisis (ADR 0013)."""

    model_config = ConfigDict(extra="forbid")

    monitoring: MonitoringModel
    http: HttpModel
    storage: StorageModel
    server: ServerModel
    scheduler: SchedulerModel

    @model_validator(mode="after")
    def _backup_storage(self) -> "PlatformModel":
        if self.monitoring.backup == "s3" and self.storage.s3 is None:
            raise ValueError("storage.s3 est requis quand monitoring.backup vaut s3")
        return self
