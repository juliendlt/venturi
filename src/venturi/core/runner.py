"""Exécution des pipelines et des jobs, avec leur trace dans la supervision (ADR 0014)."""

from __future__ import annotations

import logging
import socket
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from ..ports.monitoring import Run, RunStatus
from .context import Context
from .run import RunLogHandler, RunRecorder, redact

if TYPE_CHECKING:
    from ..pipeline.base import Pipeline
    from ..ports.landing import LandingStore
    from ..ports.monitoring import RunStore
    from ..ports.source import SourceClient
    from .model.landing_model import LandingsModel
    from .model.table_model import TablesModel
    from .spark import SparkProvider

# Longueur maximale du message d'erreur résumé d'un run ; la trace complète est
# dans ses logs.
_ERROR_MAX_LENGTH = 500


@dataclass(frozen=True)
class Runtime:
    """Config et adaptateurs partagés par tous les pipelines d'un lancement."""

    tables: TablesModel
    landing: LandingsModel
    project_root: Path
    run_store: RunStore
    source_client: SourceClient
    landing_store: LandingStore
    spark: SparkProvider


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _summary(error: Exception) -> str:
    """Message lisible : celui de l'exception, sans la trace Java de Spark."""
    first_line = (str(error).strip().splitlines() or [""])[0]
    return redact(f"{type(error).__name__} : {first_line}")[:_ERROR_MAX_LENGTH]


def run_pipeline(runtime: Runtime, pipeline: type[Pipeline], job: str | None = None, job_run_id: str | None = None) -> bool:
    """Exécute un pipeline et trace son run. Ne lève pas : retourne False en cas d'échec."""
    run_id = _new_id()
    store = runtime.run_store
    store.start(Run(
        run_id=run_id, pipeline=pipeline.name, status=RunStatus.RUNNING, started_at=datetime.now(UTC),
        job=job, job_run_id=job_run_id, host=socket.gethostname(),
    ))

    # Tous les loggers `venturi.*` (pipeline, adaptateurs) alimentent les logs du run.
    handler = RunLogHandler(store, run_id)
    root = logging.getLogger("venturi")
    root.addHandler(handler)
    # La supervision garde au moins les logs INFO, quel que soit le niveau de la console.
    if root.getEffectiveLevel() > logging.INFO:
        root.setLevel(logging.INFO)
    logger = logging.getLogger(f"venturi.{pipeline.name}")
    recorder = RunRecorder(store, run_id)
    context = Context(
        spark_provider=runtime.spark,
        tables=runtime.tables,
        landing=runtime.landing,
        logger=logger,
        project_root=runtime.project_root,
        run=recorder,
        source_client=runtime.source_client,
        landing_store=runtime.landing_store,
    )
    try:
        logger.info("Début du pipeline %s", pipeline.name)
        pipeline().run(context)
        logger.info("Fin du pipeline %s", pipeline.name)
        store.finish(run_id, RunStatus.SUCCESS, datetime.now(UTC), recorder.rows_written, None)
        return True
    except Exception as error:
        logger.exception("Échec du pipeline %s", pipeline.name)
        store.finish(run_id, RunStatus.FAILED, datetime.now(UTC), recorder.rows_written, _summary(error))
        return False
    finally:
        root.removeHandler(handler)


def run_job(runtime: Runtime, job: str, pipelines: list[type[Pipeline]]) -> bool:
    """Exécute les pipelines dans l'ordre ; après un échec, les suivants sont « non lancés »."""
    job_run_id = _new_id()
    failed: str | None = None
    for pipeline in pipelines:
        if failed is not None:
            now = datetime.now(UTC)
            runtime.run_store.start(Run(
                run_id=_new_id(), pipeline=pipeline.name, status=RunStatus.SKIPPED, started_at=now, ended_at=now,
                job=job, job_run_id=job_run_id, error=f"Non lancé : {failed} en échec", host=socket.gethostname(),
            ))
            continue
        if not run_pipeline(runtime, pipeline, job, job_run_id):
            failed = pipeline.name
    return failed is None
