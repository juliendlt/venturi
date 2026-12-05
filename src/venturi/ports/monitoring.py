"""Port de supervision : historique des runs de pipelines, lignes écrites et logs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    # Non lancé, parce qu'un pipeline précédent du même job a échoué.
    SKIPPED = "skipped"


@dataclass(frozen=True)
class Run:
    run_id: str
    pipeline: str
    status: RunStatus
    started_at: datetime
    # Lancement d'un job : tous les pipelines d'un même lancement le partagent.
    job: str | None = None
    job_run_id: str | None = None
    ended_at: datetime | None = None
    rows_written: int | None = None
    error: str | None = None
    host: str | None = None

    @property
    def duration_s(self) -> float | None:
        if self.ended_at is None:
            return None
        return (self.ended_at - self.started_at).total_seconds()


@dataclass(frozen=True)
class RunOutput:
    """Une table ou un fichier écrit par un run."""

    target: str
    rows: int | None
    written_at: datetime


@dataclass(frozen=True)
class LogEntry:
    logged_at: datetime
    level: str
    logger: str
    message: str


class RunStore(Protocol):
    # --- Écriture, par le lanceur de pipelines -----------------------------
    def start(self, run: Run) -> None: ...

    def finish(self, run_id: str, status: RunStatus, ended_at: datetime, rows_written: int | None, error: str | None) -> None: ...

    def add_output(self, run_id: str, output: RunOutput) -> None: ...

    def add_log(self, run_id: str, entry: LogEntry) -> None: ...

    def fail_running(self, ended_at: datetime, error: str, job: str | None = None) -> int:
        """Passe en échec les runs restés « en cours » (processus interrompu), d'un job ou de tous."""
        ...

    def purge(self, before: datetime, keep_per_pipeline: int) -> int:
        """Supprime les runs commencés avant `before`, avec leurs logs, en gardant
        toujours les `keep_per_pipeline` derniers runs de chaque pipeline."""
        ...

    # --- Lecture, par l'onglet Supervision et le planificateur -------------
    def recent_runs(self, limit: int, pipeline: str | None = None) -> list[Run]: ...

    def latest_by_pipeline(self) -> dict[str, Run]: ...

    def last_job_start(self, job: str) -> datetime | None: ...

    def run(self, run_id: str) -> Run | None: ...

    def outputs(self, run_id: str) -> list[RunOutput]: ...

    def logs(self, run_id: str) -> list[LogEntry]: ...
