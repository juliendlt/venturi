from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from venturi.config import PROJECT_ROOT

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

LOG4J2_CONFIG = PROJECT_ROOT / "config" / "log4j2-spark.properties"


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
        # En local, le driver écoute sur la boucle locale plutôt que sur l'adresse du nom
        # de machine, qui peut être celle d'un VPN ou d'une carte réseau d'entreprise.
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
        # Niveaux de journaux de la JVM, appliqués dès son démarrage.
        .config("spark.driver.extraJavaOptions", f"-Dlog4j2.configurationFile={LOG4J2_CONFIG.as_uri()}")
    )
    return configure_spark_with_delta_pip(_with_s3(builder), extra_packages=_s3_packages()).getOrCreate()


def _uses_s3() -> bool:
    from .storage import storage

    return "s3" in (storage().lake, storage().landing)


def _hadoop_version() -> str:
    """Version de Hadoop livrée avec PySpark : hadoop-aws doit être la même."""
    import pyspark

    jars = Path(pyspark.__file__).parent / "jars"
    api = next(jars.glob("hadoop-client-api-*.jar"))
    return api.stem.removeprefix("hadoop-client-api-")


def _s3_packages() -> list[str]:
    return [f"org.apache.hadoop:hadoop-aws:{_hadoop_version()}"] if _uses_s3() else []


def _with_s3(builder):
    """Accès `s3a://` au stockage objet (ADR 0016). Les clés viennent des variables
    d'environnement AWS_ACCESS_KEY_ID et AWS_SECRET_ACCESS_KEY, lues par la chaîne
    d'authentification par défaut de S3A."""
    if not _uses_s3():
        return builder
    from .storage import storage

    s3 = storage().s3
    builder = builder.config("spark.hadoop.fs.s3a.endpoint.region", s3.region)
    if s3.endpoint:
        # Stockage compatible S3 (Backblaze B2…) : adresse du service, chemins de style « path ».
        builder = (
            builder.config("spark.hadoop.fs.s3a.endpoint", s3.endpoint)
            .config("spark.hadoop.fs.s3a.path.style.access", "true")
        )
    return builder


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
