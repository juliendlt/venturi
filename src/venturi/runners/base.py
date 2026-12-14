"""Runner : exécute les pipelines et les jobs sur une plateforme, avec leur trace dans la
supervision (ADR 0014, 0017).

Un runner par plateforme d'exécution (poste ou VM, GitHub Actions…), pas par
combinaison de réglages. La classe de base porte l'exécution et la construction du
`Context` ; chaque sous-classe dit où vivent la landing et les tables, et règle les
services. C'est la seule classe qui connaît la plateforme : les pipelines ne voient
que le `Context`, l'application et le planificateur ne voient que le runner.
"""

from __future__ import annotations

import logging
import socket
import uuid
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import cached_property
from typing import TYPE_CHECKING

from ..config import PROJECT_ROOT, load_landing, load_tables
from ..core.context import Context
from ..core.model.table_model import TablesModel
from ..core.run import RunLogHandler, RunRecorder, redact
from ..core.spark import SparkProvider
from ..monitoring.base import Run, RunStatus

if TYPE_CHECKING:
    from ..core.model.landing_model import LandingsModel
    from ..landing.base import LandingStore
    from ..monitoring.base import RunStore
    from ..pipeline.base import Pipeline
    from ..s3 import S3Settings
    from ..source.base import SourceClient
    from ..tables.base import TableReader

# Longueur maximale du message d'erreur résumé d'un run ; la trace complète est
# dans ses logs.
_ERROR_MAX_LENGTH = 500


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


# Hors de la hiérarchie `venturi` : ses messages ne repartent pas vers la supervision.
_fallback = logging.getLogger("monitoring.fallback")


def _record(action, *args) -> None:
    """Appelle le `RunStore` sans jamais faire échouer le pipeline (ADR 0014)."""
    try:
        action(*args)
    except Exception:
        _fallback.exception("Supervision indisponible : %s non enregistré", action.__name__)


def _summary(error: Exception) -> str:
    """Message lisible : celui de l'exception, sans la trace Java de Spark."""
    first_line = (str(error).strip().splitlines() or [""])[0]
    return redact(f"{type(error).__name__} : {first_line}")[:_ERROR_MAX_LENGTH]


class Runner(ABC):
    """Exécution sur une plateforme. Les composants sont créés au premier usage : un
    runner qui ne sert qu'à la carte ne démarre ni Spark ni client inutile."""

    name: str

    # Supervision : base SQLite, relative au projet.
    monitoring_path = "data/monitoring/venturi.db"
    retention_days = 30
    # Extraction des sources externes.
    http_timeout_seconds = 30.0
    http_retries = 3
    http_backoff_seconds = 5.0
    http_user_agent = "venturi-data-prep (projet open data)"
    # Carte : pas d'authentification, rester sur 127.0.0.1 et exposer la VM par un
    # proxy (nginx, Caddy) qui porte HTTPS et l'authentification.
    server_host = "127.0.0.1"
    server_port = 8050
    # Délai minimal entre deux vérifications de la version d'une table.
    refresh_seconds = 30
    # Planificateur : délai entre deux tours, arrêt d'un job bloqué, et avance tolérée
    # sur `every_minutes` (retard d'un déclencheur externe).
    poll_seconds = 30
    job_timeout_minutes = 60
    grace_minutes = 0
    # Stockage objet utilisé par la plateforme ; None : aucun.
    s3: S3Settings | None = None

    def __init__(self, app_name: str = "venturi"):
        self.spark = SparkProvider(app_name, self.s3)

    # --- Ce qui distingue une plateforme ---------------------------------------

    @property
    @abstractmethod
    def landing_store(self) -> LandingStore:
        """Dépôt des fichiers bruts."""

    @property
    @abstractmethod
    def table_reader(self) -> TableReader:
        """Lecture des tables par l'application, sans Spark, sur les tables de `tables.yaml`."""

    @abstractmethod
    def table_location(self, table_path: str) -> str:
        """Emplacement, pour Spark, d'une table déclarée sous `table_path` (relatif)."""

    @contextmanager
    def monitoring_session(self, push: bool = True) -> Iterator[None]:
        """Encadre un processus qui lit ou écrit la supervision. Ne fait rien par défaut ;
        une plateforme sans disque durable y récupère la base puis la renvoie.

        À n'ouvrir que dans le processus le plus externe (le planificateur, pas les jobs
        qu'il lance) : une base remplacée sous un processus qui l'a ouverte perd ses écritures.
        """
        yield

    # --- Services communs --------------------------------------------------------

    @cached_property
    def run_store(self) -> RunStore:
        from ..monitoring.sqlite import SqliteRunStore

        return SqliteRunStore(PROJECT_ROOT / self.monitoring_path)

    @cached_property
    def source_client(self) -> SourceClient:
        from ..source.http import HttpSourceClient

        return HttpSourceClient(
            timeout_seconds=self.http_timeout_seconds,
            retries=self.http_retries,
            backoff_seconds=self.http_backoff_seconds,
            user_agent=self.http_user_agent,
        )

    @cached_property
    def landing(self) -> LandingsModel:
        return load_landing()

    @cached_property
    def tables(self) -> TablesModel:
        """Tables de `tables.yaml`, avec `table_path` résolu pour Spark par `table_location`.

        `write_table` et `read_table` gardent ainsi leur signature (ADR 0008). Le lecteur
        de l'application garde les tables brutes, qu'il résout sous sa propre racine.
        """
        declared = load_tables()

        def resolve(zone: dict) -> dict:
            return {key: table.model_copy(update={"table_path": self.table_location(table.table_path)}) for key, table in zone.items()}

        return TablesModel(bronze=resolve(declared.bronze), silver=resolve(declared.silver), gold=resolve(declared.gold))

    # --- Exécution -----------------------------------------------------------------

    def run_pipeline(self, pipeline: type[Pipeline], job: str | None = None, job_run_id: str | None = None) -> bool:
        """Exécute un pipeline et trace son run. Ne lève pas : retourne False en cas d'échec."""
        run_id = _new_id()
        store = self.run_store
        _record(store.start, Run(
            run_id=run_id, pipeline=pipeline.name, status=RunStatus.RUNNING, started_at=datetime.now(UTC),
            job=job, job_run_id=job_run_id, host=socket.gethostname(),
        ))

        # Tous les loggers `venturi.*` (pipeline, landing, source…) alimentent les logs du run.
        handler = RunLogHandler(store, run_id)
        root = logging.getLogger("venturi")
        root.addHandler(handler)
        # La supervision garde au moins les logs INFO, quel que soit le niveau de la console.
        if root.getEffectiveLevel() > logging.INFO:
            root.setLevel(logging.INFO)
        logger = logging.getLogger(f"venturi.{pipeline.name}")
        recorder = RunRecorder(store, run_id)
        status, error_summary = RunStatus.FAILED, "Interrompu avant la fin du run"
        try:
            context = Context(
                spark_provider=self.spark,
                tables=self.tables,
                landing=self.landing,
                logger=logger,
                project_root=PROJECT_ROOT,
                run=recorder,
                source_client=self.source_client,
                landing_store=self.landing_store,
            )
            logger.info("Début du pipeline %s", pipeline.name)
            pipeline().run(context)
            logger.info("Fin du pipeline %s", pipeline.name)
            status, error_summary = RunStatus.SUCCESS, None
        except Exception as error:
            logger.exception("Échec du pipeline %s", pipeline.name)
            error_summary = _summary(error)
        finally:
            # Dans le finally : même un arrêt clavier ferme le run au lieu de le laisser « en cours ».
            root.removeHandler(handler)
            _record(store.finish, run_id, status, datetime.now(UTC), recorder.rows_written, error_summary)
        return status == RunStatus.SUCCESS

    def run_job(self, job: str, pipelines: list[type[Pipeline]]) -> bool:
        """Exécute les pipelines dans l'ordre ; après un échec, les suivants sont « non lancés »."""
        job_run_id = _new_id()
        failed: str | None = None
        for pipeline in pipelines:
            if failed is not None:
                now = datetime.now(UTC)
                _record(self.run_store.start, Run(
                    run_id=_new_id(), pipeline=pipeline.name, status=RunStatus.SKIPPED, started_at=now, ended_at=now,
                    job=job, job_run_id=job_run_id, error=f"Non lancé : {failed} en échec", host=socket.gethostname(),
                ))
                continue
            if not self.run_pipeline(pipeline, job, job_run_id):
                failed = pipeline.name
        return failed is None
