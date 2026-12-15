"""Lecture des tables du lac sans Spark, avec la bibliothèque `deltalake` (delta-rs)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from deltalake import DeltaTable
from deltalake.exceptions import TableNotFoundError

if TYPE_CHECKING:
    from ..core.settings import Settings

logger = logging.getLogger(__name__)


def open_table(settings: Settings, table: str) -> DeltaTable | None:
    try:
        return DeltaTable(settings.uri(table), storage_options=settings.storage_options())
    except TableNotFoundError:
        return None


def read_table(
    settings: Settings, table: str, columns: list[str], since: tuple[str, datetime] | None = None
) -> list[dict[str, Any]]:
    """Lignes de la table, limitées aux colonnes demandées ; [] si elle n'existe pas encore.

    `since` = (colonne, date) ne garde que les lignes à partir de cette date : une table
    historisée n'est pas relue en entier pour n'afficher que ses dernières valeurs.
    """
    delta = open_table(settings, table)
    if delta is None:
        logger.warning("Table %s absente : jeu de données vide", table)
        return []
    filters = [(since[0], ">=", since[1])] if since else None
    return delta.to_pyarrow_table(columns=columns, filters=filters, engine="datafusion").to_pylist()


def table_info(settings: Settings, table: str) -> dict[str, Any]:
    """Version, date et lignes de la dernière écriture de la table."""
    delta = open_table(settings, table)
    if delta is None:
        return {"name": table, "exists": False, "version": None, "updated_at": None, "rows": None}
    last = next(iter(delta.history(1)), {})
    rows = (last.get("operationMetrics") or {}).get("numOutputRows")
    return {
        "name": table,
        "exists": True,
        "version": delta.version(),
        "updated_at": datetime.fromtimestamp(last.get("timestamp", 0) / 1000, UTC),
        "rows": int(rows) if rows is not None else None,
    }
