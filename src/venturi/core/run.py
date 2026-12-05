"""Enregistrement d'un run dans la supervision : sorties écrites et logs."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime

from ..ports.monitoring import LogEntry, RunOutput, RunStore

# Valeurs à masquer dans les logs avant de les stocker (US-07) : jetons, clés, mots
# de passe passés en paramètre d'URL ou en « clé=valeur ».
_SECRET = re.compile(r"(?i)\b(token|api[_-]?key|apikey|password|passwd|secret|authorization)(\s*[=:]\s*)([^\s&,;\"']+)")


def redact(message: str) -> str:
    return _SECRET.sub(r"\1\2***", message)


class RunRecorder:
    """Ce qu'un pipeline déclare pendant son run, via `context.run`."""

    def __init__(self, store: RunStore, run_id: str):
        self.store = store
        self.run_id = run_id
        self.rows_written: int | None = None

    def output(self, target: str, rows: int | None) -> None:
        """Déclare une table ou un fichier écrit, avec son nombre de lignes."""
        self.store.add_output(self.run_id, RunOutput(target, rows, datetime.now(UTC)))
        if rows is not None:
            self.rows_written = (self.rows_written or 0) + rows


class RunLogHandler(logging.Handler):
    """Recopie les logs du run dans la supervision, secrets masqués."""

    def __init__(self, store: RunStore, run_id: str, level: int = logging.INFO):
        super().__init__(level)
        self.store = store
        self.run_id = run_id

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            if record.exc_info:
                message += "\n" + logging.Formatter().formatException(record.exc_info)
            self.store.add_log(
                self.run_id,
                LogEntry(
                    logged_at=datetime.fromtimestamp(record.created, UTC),
                    level=record.levelname,
                    logger=record.name,
                    message=redact(message),
                ),
            )
        except Exception:
            # La supervision ne doit jamais faire échouer un pipeline.
            self.handleError(record)
