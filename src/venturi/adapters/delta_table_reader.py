"""Lecture des tables Delta sans Spark, avec la bibliothèque `deltalake` (delta-rs).

L'application démarre en une seconde et relit une table dès que sa version change,
sans session Spark. Les tables sont lues à leur `table_path`, comme `read_table` en
local (ADR 0008).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from deltalake import DeltaTable
from deltalake.exceptions import TableNotFoundError

from ..ports.tables import TableInfo

if TYPE_CHECKING:
    from ..core.model.table_model import TableModel


class DeltaLakeTableReader:
    def __init__(self, project_root: Path):
        self.project_root = project_root

    def _open(self, table: TableModel) -> DeltaTable | None:
        try:
            return DeltaTable(str(self.project_root / table.table_path))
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
