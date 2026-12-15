"""Context : ce dont une étape a besoin pour s'exécuter, construit par la commande."""

from __future__ import annotations

from functools import cached_property
from typing import TYPE_CHECKING

from . import lake
from .landing import Landing, make_landing

if TYPE_CHECKING:
    from pyspark.sql import DataFrame, SparkSession

    from .settings import Settings


class Context:
    """Réglages, landing et session Spark partagés par les étapes d'une exécution.

    La session Spark est créée au premier accès : une extraction n'en a pas besoin.
    """

    def __init__(self, settings: Settings, landing: Landing | None = None, app_name: str = "venturi"):
        self.settings = settings
        self.landing = landing or make_landing(settings)
        self.app_name = app_name

    @cached_property
    def spark(self) -> SparkSession:
        from .spark import build_spark

        return build_spark(self.app_name, self.settings.s3)

    def read(self, table: str) -> DataFrame:
        """Lit une table du lac : `silver/regional_energy`."""
        return lake.read_delta(self.spark, self.settings.spark_uri(table))

    def write(self, df: DataFrame, table: str, key: list[str] | None = None) -> int | None:
        """Remplace une table du lac ; retourne le nombre de lignes écrites.

        `key` est la clé de la table (silver et gold) : si elle est vide, absente ou en
        double dans `df`, l'étape échoue et la table en place n'est pas remplacée.
        """
        if key:
            lake.check_key(df, table, key)
        return lake.write_delta(df, self.settings.spark_uri(table))

    def merge(self, df: DataFrame, table: str, key: list[str]) -> int | None:
        """Fusionne `df` dans une table historisée, par sa clé ; retourne le nombre de
        lignes ajoutées ou mises à jour. Les lignes absentes de `df` sont conservées."""
        lake.check_key(df, table, key)
        return lake.merge_delta(df, self.settings.spark_uri(table), key)

    def stop(self) -> None:
        if "spark" in self.__dict__:
            self.spark.stop()
            del self.__dict__["spark"]
