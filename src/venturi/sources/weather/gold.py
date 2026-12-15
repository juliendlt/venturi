"""Gold Open-Meteo : vent par département, régime de production attendu et puissance
éolienne en exploitation (OREOL)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.context import Context

if TYPE_CHECKING:
    from pyspark.sql import DataFrame

# Plage de fonctionnement typique d'une éolienne terrestre de 2 à 3 MW, vent à
# hauteur de moyeu (≈ 100 m). Valeurs indicatives : chaque modèle a les siennes
# (Senvion MM82 du cadrage : démarrage 3,5 m/s, nominal 14,5 m/s, coupure 25 m/s).
# Repris dans la légende et la fiche vent de la carte (site/static/realtime.js,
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
    (`gold/wind_turbine_department`, job oreol) et le régime de production attendu
    pour le vent à 100 m. La jointure est à gauche : un département sans
    aérogénérateur garde sa mesure, avec un nombre et une puissance à zéro. La région
    vient du référentiel de la source météo, pas d'OREOL, qui ne couvre pas tous les
    départements.
    """
    w = weather.alias("w")
    d = department.alias("d")

    return w.join(d, F.col("w.department_code") == F.col("d.department_code"), "left").select(
        F.col("w.department_code").alias("department_code"),
        F.col("w.region_code").alias("region_code"),
        F.col("w.observed_at").alias("observed_at"),
        F.col("w.latitude").alias("latitude"),
        F.col("w.longitude").alias("longitude"),
        F.col("w.wind_speed_10m_ms").alias("wind_speed_10m_ms"),
        F.col("w.wind_speed_100m_ms").alias("wind_speed_100m_ms"),
        F.col("w.wind_direction_100m_deg").alias("wind_direction_100m_deg"),
        F.col("w.wind_gusts_10m_ms").alias("wind_gusts_10m_ms"),
        F.col("w.temperature_2m_c").alias("temperature_2m_c"),
        production_regime(F.col("w.wind_speed_100m_ms")).alias("production_regime"),
        F.coalesce(F.col("d.turbine_count"), F.lit(0)).alias("turbine_count"),
        F.coalesce(F.col("d.operating_capacity_mw"), F.lit(0.0)).alias("operating_capacity_mw"),
    )


def department_weather(ctx: Context) -> int | None:
    df = transform(ctx.read("silver/department_weather"), ctx.read("gold/wind_turbine_department"))
    return ctx.write(df, "gold/department_weather", key=["department_code", "observed_at"])
