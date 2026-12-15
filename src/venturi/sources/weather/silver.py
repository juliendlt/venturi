"""Silver Open-Meteo : vent par département, typé, aplati et dédoublonné."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import Window
from pyspark.sql import functions as F

from ...core.context import Context

if TYPE_CHECKING:
    from pyspark.sql import DataFrame


def transform(bronze: DataFrame) -> DataFrame:
    """Vent au centre de chaque département, une ligne par département et par mesure.

    Les valeurs viennent du modèle météo d'Open-Meteo au point interrogé (pas d'une
    mesure au mât d'un parc). `time` est en secondes depuis 1970 (paramètre
    `timeformat=unixtime`), donc sans ambiguïté de fuseau. Vitesses en m/s
    (`wind_speed_unit=ms`), direction en degrés d'où vient le vent, température en °C.

    Si deux extractions donnent la même mesure, on garde la plus récente.
    """
    current = "response.current"
    typed = bronze.select(
        F.col("department_code").alias("department_code"),
        F.col("region_code").alias("region_code"),
        F.col("latitude").cast("double").alias("latitude"),
        F.col("longitude").cast("double").alias("longitude"),
        F.timestamp_seconds(F.col(f"{current}.time").cast("long")).alias("observed_at"),
        F.col(f"{current}.wind_speed_10m").cast("double").alias("wind_speed_10m_ms"),
        F.col(f"{current}.wind_speed_100m").cast("double").alias("wind_speed_100m_ms"),
        F.col(f"{current}.wind_direction_100m").cast("double").alias("wind_direction_100m_deg"),
        F.col(f"{current}.wind_gusts_10m").cast("double").alias("wind_gusts_10m_ms"),
        F.col(f"{current}.temperature_2m").cast("double").alias("temperature_2m_c"),
        F.col("response.elevation").cast("double").alias("model_elevation_m"),
        F.col("_source_file").alias("source_file"),
    )

    latest_first = Window.partitionBy("department_code", "observed_at").orderBy(F.col("source_file").desc())
    return (
        typed.withColumn("_rank", F.row_number().over(latest_first))
        .where(F.col("_rank") == 1)
        .drop("_rank")
    )


def department_weather(ctx: Context) -> int | None:
    df = transform(ctx.read("bronze/department_weather"))
    # Fusion : le bronze ne couvre que les derniers jours, le silver garde tout l'historique.
    return ctx.merge(df, "silver/department_weather", key=["department_code", "observed_at"])
