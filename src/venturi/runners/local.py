"""Runner local : poste de développement ou VM, tout sur le disque du projet."""

from __future__ import annotations

from functools import cached_property
from typing import TYPE_CHECKING

from ..config import PROJECT_ROOT
from .base import Runner

if TYPE_CHECKING:
    from ..landing.base import LandingStore
    from ..tables.base import TableReader


class LocalRunner(Runner):
    name = "local"

    @cached_property
    def landing_store(self) -> LandingStore:
        from ..landing.local import LocalLandingStore

        return LocalLandingStore(PROJECT_ROOT)

    @cached_property
    def table_reader(self) -> TableReader:
        from ..tables.deltalake import DeltaLakeTableReader

        return DeltaLakeTableReader(PROJECT_ROOT)

    def table_location(self, table_path: str) -> str:
        return str(PROJECT_ROOT / table_path)
