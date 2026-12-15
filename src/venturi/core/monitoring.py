"""Supervision : une table Delta `monitoring/runs`, une ligne par étape exécutée.

Écrite et lue avec la bibliothèque `deltalake`, sans Spark : une étape qui fait
échouer Spark est tout de même enregistrée. Les logs détaillés restent dans la
sortie de la commande (les logs de GitHub Actions en CI) ; chaque exécution garde le
lien vers la sienne.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

import pyarrow as pa

if TYPE_CHECKING:
    from ..jobs import StepRun
    from .settings import Settings

RUNS_TABLE = "monitoring/runs"

RUNS_SCHEMA = pa.schema(
    [
        pa.field("execution_id", pa.string()),
        pa.field("job", pa.string()),
        pa.field("step", pa.string()),
        pa.field("status", pa.string()),
        pa.field("started_at", pa.timestamp("us", tz="UTC")),
        pa.field("ended_at", pa.timestamp("us", tz="UTC")),
        pa.field("rows", pa.int64()),
        pa.field("error", pa.string()),
        pa.field("log_url", pa.string()),
    ]
)


def log_url() -> str | None:
    """Lien vers les logs de l'exécution GitHub Actions en cours ; None hors CI."""
    server, repository, run_id = (os.environ.get(name) for name in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    if not (server and repository and run_id):
        return None
    return f"{server}/{repository}/actions/runs/{run_id}"


def save_runs(runs: list[StepRun], settings: Settings) -> None:
    """Ajoute les étapes d'une exécution à la table de supervision."""
    if not runs:
        return
    from deltalake import write_deltalake

    url = log_url()
    rows = [{**asdict(run), "log_url": url} for run in runs]
    write_deltalake(
        settings.uri(RUNS_TABLE), pa.Table.from_pylist(rows, schema=RUNS_SCHEMA), mode="append",
        storage_options=settings.storage_options(),
    )


def load_runs(settings: Settings) -> list[dict[str, Any]]:
    """Toutes les étapes enregistrées, de la plus récente à la plus ancienne ; [] si la
    table n'existe pas encore."""
    from deltalake import DeltaTable
    from deltalake.exceptions import TableNotFoundError

    try:
        table = DeltaTable(settings.uri(RUNS_TABLE), storage_options=settings.storage_options())
    except TableNotFoundError:
        return []
    return sorted(table.to_pyarrow_table(engine="datafusion").to_pylist(), key=lambda run: run["started_at"], reverse=True)
