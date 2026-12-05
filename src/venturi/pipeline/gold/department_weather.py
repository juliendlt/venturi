from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.commons.reader import read_table
from ...core.commons.writer import write_table
from ...core.context import Context
from ..base import Pipeline

if TYPE_CHECKING:
    from pyspark.sql import DataFrame

# Plage de fonctionnement typique d'une éolienne terrestre de 2 à 3 MW, vent à
# hauteur de moyeu (≈ 100 m). Valeurs indicatives : chaque modèle a les siennes
# (Senvion MM82 du cadrage : démarrage 3,5 m/s, nominal 14,5 m/s, coupure 25 m/s).
# Repris dans la légende et la fiche vent de la carte (app/static/layers.js,
# WIND_CLASSES) : les modifier ensemble.
CUT_IN_SPEED_MS = 3.0
RATED_SPEED_MS = 12.0
CUT_OUT_SPEED_MS = 25.0


def production_regime(wind_speed: F.Column) -> F.Column:
    """Régime de production attendu pour une vitesse de vent (RG-01 du cadrage)."""
    return (
        F.when(wind_speed.isNull(), F.lit(None))
        .when(wind_speed < F.lit(CUT_IN_SPEED_MS), F.lit("Sous le seuil de démarrage"))
        .when(wind_speed < F.lit(RATED_SPEED_MS), F.lit("Charge partielle"))
        .when(wind_speed < F.lit(CUT_OUT_SPEED_MS), F.lit("Pleine puissance"))
        .otherwise(F.lit("Au-delà de la vitesse de coupure"))
    )


def transform(weather: DataFrame, department: DataFrame) -> DataFrame:
    """Fait vent par département, une ligne par département et par mesure Open-Meteo.

    Chaque mesure reçoit la puissance éolienne en exploitation du département
    (`gold.wind_turbine_department`) et le régime de production attendu pour le vent
    à 100 m. La jointure est à gauche : une mesure garde sa ligne même si le
    département a disparu du registre depuis l'extraction.
    """
    w = weather.alias("w")
    d = department.alias("d")

    return w.join(d, F.col("w.department_code") == F.col("d.department_code"), "left").select(
        F.col("w.department_code").alias("department_code"),
        F.col("d.region_code").alias("region_code"),
        F.col("w.observed_at").alias("observed_at"),
        F.col("w.latitude").alias("latitude"),
        F.col("w.longitude").alias("longitude"),
        F.col("w.wind_speed_10m_ms").alias("wind_speed_10m_ms"),
        F.col("w.wind_speed_100m_ms").alias("wind_speed_100m_ms"),
        F.col("w.wind_direction_100m_deg").alias("wind_direction_100m_deg"),
        F.col("w.wind_gusts_10m_ms").alias("wind_gusts_10m_ms"),
        F.col("w.temperature_2m_c").alias("temperature_2m_c"),
        production_regime(F.col("w.wind_speed_100m_ms")).alias("production_regime"),
        F.col("d.turbine_count").alias("turbine_count"),
        F.col("d.operating_capacity_mw").alias("operating_capacity_mw"),
    )


class GoldDepartmentWeather(Pipeline):
    name = "gold.department_weather"
    description = "Fait vent par département : mesures Open-Meteo et puissance en exploitation"

    table_key = "department_weather"
    department_key = "wind_turbine_department"

    def run(self, context: Context) -> None:
        weather_source = context.tables.silver[self.table_key]
        department_source = context.tables.gold[self.department_key]
        table = context.tables.gold[self.table_key]

        context.logger.info("Lecture de %s", weather_source.full_table_name)
        weather = read_table(context.spark, weather_source)

        context.logger.info("Lecture de %s", department_source.full_table_name)
        department = read_table(context.spark, department_source)

        context.logger.info("Écriture de %s", table.full_table_name)
        context.run.output(table.full_table_name, write_table(transform(weather, department), table, mode="overwrite"))
