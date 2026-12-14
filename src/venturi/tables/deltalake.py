"""Lecture des tables Delta sans Spark, avec la bibliothèque `deltalake` (delta-rs).

L'application démarre en une seconde et relit une table dès que sa version change,
sans session Spark. Les tables sont lues à leur `table_path`, sous une racine locale
ou S3 (ADR 0008, 0016).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from deltalake import DeltaTable
from deltalake.exceptions import TableNotFoundError

from .base import TableInfo, TableReader

if TYPE_CHECKING:
    from ..core.model.table_model import TableModel


class DeltaLakeTableReader(TableReader):
    def __init__(self, root: Path | str, storage_options: dict[str, str] | None = None):
        """root : dossier local, ou URI `s3://bucket/préfixe` avec ses `storage_options`."""
        self.root = root
        self.storage_options = storage_options

    def _uri(self, table: TableModel) -> str:
        if isinstance(self.root, Path):
            return str(self.root / table.table_path)
        return f"{self.root}/{table.table_path}"

    def _open(self, table: TableModel) -> DeltaTable | None:
        try:
            return DeltaTable(self._uri(table), storage_options=self.storage_options)
        except TableNotFoundError:
            return None

    def info(self, table: TableModel) -> TableInfo | None:
        delta = self._open(table)
        if delta is None:
            return None
        last = next(iter(delta.history(1)), {})
        rows = (last.get("operationMetrics") or {}).get("numOutputRows")
        return TableInfo(
            version=delta.version(),
            updated_at=datetime.fromtimestamp(last.get("timestamp", 0) / 1000, UTC),
            last_rows=int(rows) if rows is not None else None,
        )

    def read(self, table: TableModel, columns: list[str]) -> list[dict[str, Any]]:
        delta = self._open(table)
        if delta is None:
            return []
        return delta.to_pyarrow_table(columns=columns, engine="datafusion").to_pylist()
