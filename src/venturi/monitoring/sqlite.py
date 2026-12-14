"""Supervision dans une base SQLite locale : adapté à une VM, sans serveur à gérer.

Le planificateur écrit pendant que l'application lit : la base est en mode WAL et
chaque appel ouvre sa propre connexion, ce qui la rend sûre entre processus et
entre threads du serveur.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from .base import LogEntry, Run, RunOutput, RunStatus, RunStore

_SCHEMA = """
CREATE TABLE IF NOT EXISTS run (
    run_id       TEXT PRIMARY KEY,
    pipeline     TEXT NOT NULL,
    status       TEXT NOT NULL,
    started_at   TEXT NOT NULL,
    ended_at     TEXT,
    job          TEXT,
    job_run_id   TEXT,
    rows_written INTEGER,
    error        TEXT,
    host         TEXT
);
CREATE INDEX IF NOT EXISTS run_pipeline_started ON run (pipeline, started_at);
CREATE INDEX IF NOT EXISTS run_job_started ON run (job, started_at);

CREATE TABLE IF NOT EXISTS run_output (
    run_id     TEXT NOT NULL REFERENCES run (run_id) ON DELETE CASCADE,
    target     TEXT NOT NULL,
    rows       INTEGER,
    written_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS run_output_run ON run_output (run_id);

CREATE TABLE IF NOT EXISTS run_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id    TEXT NOT NULL REFERENCES run (run_id) ON DELETE CASCADE,
    logged_at TEXT NOT NULL,
    level     TEXT NOT NULL,
    logger    TEXT NOT NULL,
    message   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS run_log_run ON run_log (run_id, id);
"""

_RUN_COLUMNS = "run_id, pipeline, status, started_at, ended_at, job, job_run_id, rows_written, error, host"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None


def _to_run(row: sqlite3.Row) -> Run:
    return Run(
        run_id=row["run_id"],
        pipeline=row["pipeline"],
        status=RunStatus(row["status"]),
        started_at=datetime.fromisoformat(row["started_at"]),
        ended_at=_dt(row["ended_at"]),
        job=row["job"],
        job_run_id=row["job_run_id"],
        rows_written=row["rows_written"],
        error=row["error"],
        host=row["host"],
    )


class SqliteRunStore(RunStore):
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection, connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _execute(self, sql: str, params: tuple = ()) -> int:
        with closing(self._connect()) as connection, connection:
            return connection.execute(sql, params).rowcount

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with closing(self._connect()) as connection:
            return connection.execute(sql, params).fetchall()

    # --- Écriture -----------------------------------------------------------

    def start(self, run: Run) -> None:
        self._execute(
            f"INSERT INTO run ({_RUN_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run.run_id, run.pipeline, run.status.value, _iso(run.started_at), _iso(run.ended_at),
                run.job, run.job_run_id, run.rows_written, run.error, run.host,
            ),
        )

    def finish(self, run_id: str, status: RunStatus, ended_at: datetime, rows_written: int | None, error: str | None) -> None:
        self._execute(
            "UPDATE run SET status = ?, ended_at = ?, rows_written = ?, error = ? WHERE run_id = ?",
            (status.value, _iso(ended_at), rows_written, error, run_id),
        )

    def add_output(self, run_id: str, output: RunOutput) -> None:
        self._execute(
            "INSERT INTO run_output (run_id, target, rows, written_at) VALUES (?, ?, ?, ?)",
            (run_id, output.target, output.rows, _iso(output.written_at)),
        )

    def add_log(self, run_id: str, entry: LogEntry) -> None:
        self._execute(
            "INSERT INTO run_log (run_id, logged_at, level, logger, message) VALUES (?, ?, ?, ?, ?)",
            (run_id, _iso(entry.logged_at), entry.level, entry.logger, entry.message),
        )

    def fail_running(self, ended_at: datetime, error: str, job: str | None = None) -> int:
        sql = "UPDATE run SET status = ?, ended_at = ?, error = ? WHERE status = ?"
        params: tuple = (RunStatus.FAILED.value, _iso(ended_at), error, RunStatus.RUNNING.value)
        if job is not None:
            sql += " AND job = ?"
            params += (job,)
        return self._execute(sql, params)

    def purge(self, before: datetime, keep_per_pipeline: int) -> int:
        return self._execute(
            """
            DELETE FROM run
            WHERE started_at < ?
              AND run_id NOT IN (
                  SELECT run_id FROM (
                      SELECT run_id, ROW_NUMBER() OVER (PARTITION BY pipeline ORDER BY started_at DESC) AS rank
                      FROM run
                  ) WHERE rank <= ?
              )
            """,
            (_iso(before), keep_per_pipeline),
        )

    # --- Lecture ------------------------------------------------------------

    def recent_runs(self, limit: int, pipeline: str | None = None) -> list[Run]:
        if pipeline is None:
            rows = self._query(f"SELECT {_RUN_COLUMNS} FROM run ORDER BY started_at DESC LIMIT ?", (limit,))
        else:
            rows = self._query(
                f"SELECT {_RUN_COLUMNS} FROM run WHERE pipeline = ? ORDER BY started_at DESC LIMIT ?",
                (pipeline, limit),
            )
        return [_to_run(row) for row in rows]

    def latest_by_pipeline(self) -> dict[str, Run]:
        rows = self._query(
            f"""
            SELECT {_RUN_COLUMNS} FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY pipeline ORDER BY started_at DESC) AS rank
                FROM run
            ) WHERE rank = 1
            """
        )
        return {row["pipeline"]: _to_run(row) for row in rows}

    def last_job_start(self, job: str) -> datetime | None:
        rows = self._query("SELECT MAX(started_at) AS started_at FROM run WHERE job = ?", (job,))
        return _dt(rows[0]["started_at"])

    def run(self, run_id: str) -> Run | None:
        rows = self._query(f"SELECT {_RUN_COLUMNS} FROM run WHERE run_id = ?", (run_id,))
        return _to_run(rows[0]) if rows else None

    def outputs(self, run_id: str) -> list[RunOutput]:
        rows = self._query("SELECT target, rows, written_at FROM run_output WHERE run_id = ? ORDER BY written_at", (run_id,))
        return [RunOutput(row["target"], row["rows"], datetime.fromisoformat(row["written_at"])) for row in rows]

    def logs(self, run_id: str) -> list[LogEntry]:
        rows = self._query("SELECT logged_at, level, logger, message FROM run_log WHERE run_id = ? ORDER BY id", (run_id,))
        return [LogEntry(datetime.fromisoformat(row["logged_at"]), row["level"], row["logger"], row["message"]) for row in rows]
