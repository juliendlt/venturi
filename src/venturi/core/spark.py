from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import SparkSession


def on_databricks() -> bool:
    return "DATABRICKS_RUNTIME_VERSION" in os.environ


def build_spark(app_name: str) -> SparkSession:
    """Session Spark : celle de Databricks si elle existe, sinon Spark local avec Delta."""
    from pyspark.sql import SparkSession

    if on_databricks():
        return SparkSession.builder.appName(app_name).getOrCreate()

    from delta import configure_spark_with_delta_pip

    builder = (
        SparkSession.builder.appName(app_name)
        .master("local[*]")
        # En local, le driver et les exécuteurs se parlent sur la boucle locale : sans
        # cela, Spark annonce l'adresse du nom de machine (VPN, carte réseau
        # d'entreprise) et l'enregistrement du BlockManager échoue (NullPointerException
        # sur idWithoutTopologyInfo, puis attente infinie).
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        # Les petites tables du projet n'ont pas besoin de 200 partitions de shuffle.
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.ui.showConsoleProgress", "false")
        # En mode local, le premier battement de l'exécuteur part 10 à 20 s après le
        # démarrage du planificateur. Si le BlockManager n'est pas encore initialisé
        # (démarrage lent sous Windows), il se réenregistre sans identifiant et le driver
        # journalise une NullPointerException sans conséquence. Un intervalle plus long
        # laisse le temps au démarrage. Il reste inférieur à spark.network.timeout (120 s).
        .config("spark.executor.heartbeatInterval", "30s")
    )
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    # Les journaux du projet passent par le logger venturi ; ceux de Spark se limitent
    # aux erreurs.
    spark.sparkContext.setLogLevel("ERROR")
    return spark


class SparkProvider:
    """Crée la session Spark au premier besoin et la partage entre les pipelines d'un job.

    Un pipeline qui n'utilise pas Spark (extraction vers la landing) ne paie pas le
    démarrage de la JVM.
    """

    def __init__(self, app_name: str):
        self.app_name = app_name
        self._session: SparkSession | None = None

    def get(self) -> SparkSession:
        if self._session is None:
            self._session = build_spark(self.app_name)
        return self._session

    def stop(self) -> None:
        if self._session is not None:
            self._session.stop()
            self._session = None
