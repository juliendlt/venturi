from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .model.landing_model import LandingsModel
from .model.table_model import TablesModel

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

    from ..landing.base import LandingStore
    from ..source.base import SourceClient
    from .run import RunRecorder
    from .spark import SparkProvider


@dataclass(frozen=True)
class Context:
    """Tout ce dont un pipeline a besoin pour s'exécuter. Créé par le lanceur.

    Les adaptateurs (`source_client`, `landing_store`) sont choisis par le runner de la plateforme ;
    le pipeline ne connaît que leur port.
    """

    spark_provider: SparkProvider
    tables: TablesModel
    landing: LandingsModel
    logger: logging.Logger
    project_root: Path
    run: RunRecorder
    source_client: SourceClient
    landing_store: LandingStore

    @property
    def spark(self) -> SparkSession:
        """Session Spark, créée au premier accès et partagée par le job."""
        return self.spark_provider.get()
