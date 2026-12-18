"""Lecture des tables du lac sans Spark, avec la bibliothèque `deltalake` (delta-rs)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from deltalake import DeltaTable
from deltalake.exceptions import TableNotFoundError

from ..core.config.tables import get_table

if TYPE_CHECKING:
    from ..core.storage import Storage

logger = logging.getLogger(__name__)


def open_table(storage: Storage, table: str) -> DeltaTable | None:
    """Table de `config/tables.yaml` (`gold.regional_energy`) ; None si elle n'existe pas encore."""
    try:
        return DeltaTable(storage.uri(get_table(table).path), storage_options=storage.storage_options())
    except TableNotFoundError:
        return None


def read_table(
    storage: Storage, table: str, columns: list[str], since: tuple[str, datetime] | None = None
) -> list[dict[str, Any]]:
    """Lignes de la table, limitées aux colonnes demandées ; [] si elle n'existe pas encore.

    `since` = (colonne, date) ne garde que les lignes à partir de cette date : une table
    historisée n'est pas relue en entier pour n'afficher que ses dernières valeurs.
    """
    delta = open_table(storage, table)
    if delta is None:
        logger.warning("Table %s absente : jeu de données vide", table)
        return []
    filters = [(since[0], ">=", since[1])] if since else None
    return delta.to_pyarrow_table(columns=columns, filters=filters, engine="datafusion").to_pylist()


def table_info(storage: Storage, table: str) -> dict[str, Any]:
    """Version, date et lignes de la dernière écriture de la table."""
    delta = open_table(storage, table)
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
