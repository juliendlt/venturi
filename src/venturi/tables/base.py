"""Interface de lecture des tables pour l'application (sans Spark)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..core.model.table_model import TableModel


@dataclass(frozen=True)
class TableInfo:
    version: int
    updated_at: datetime
    # Lignes écrites par la dernière opération (toute la table en annule et remplace).
    last_rows: int | None


class TableReader(ABC):
    @abstractmethod
    def info(self, table: TableModel) -> TableInfo | None:
        """Version et date de la dernière écriture ; None si la table n'existe pas."""
        ...

    @abstractmethod
    def read(self, table: TableModel, columns: list[str]) -> list[dict[str, Any]]:
        """Lignes de la table, limitées aux colonnes demandées."""
        ...
