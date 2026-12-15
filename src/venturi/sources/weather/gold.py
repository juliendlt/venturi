"""Gold Open-Meteo : vent par département, régime de production attendu et puissance
éolienne en exploitation (OREOL), puis vent moyen par jour, par région et pour la France."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.context import Context
from ...core.settings import CONFIG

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

# Un jour compte 24 relevés horaires ; en dessous de ce nombre il est dit incomplet (config/venturi.toml).
MIN_HOURS = CONFIG["history"]["weather_min_hours"]
# Les jours sont ceux du calendrier français.
DAY_TIME_ZONE = "Europe/Paris"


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


def _daily_wind(weather: DataFrame, by: list[F.Column]) -> DataFrame:
    """Vent moyen à 100 m par jour (heure de Paris), pour chaque valeur des colonnes `by`.

    Chaque département pèse sa puissance éolienne en exploitation (OREOL) : le vent
    retenu est celui qui souffle là où sont les éoliennes. C'est le vent du modèle
    Open-Meteo au centre des départements, pas une mesure au mât. `hour_count` est le
    nombre d'heures distinctes relevées ; `is_complete` dit s'il y en a assez.
    """
    day = F.to_date(F.from_utc_timestamp(F.col("observed_at"), DAY_TIME_ZONE))
    hour = F.date_trunc("hour", F.col("observed_at"))
    weight = F.when(F.col("wind_speed_100m_ms").isNotNull(), F.col("operating_capacity_mw"))

    return weather.groupBy(*by, day.alias("day")).agg(
        F.count_distinct(hour).cast("int").alias("hour_count"),
        (F.count_distinct(hour) >= F.lit(MIN_HOURS)).alias("is_complete"),
        F.round(F.try_divide(F.sum(F.col("wind_speed_100m_ms") * weight), F.sum(weight)), 2).alias("wind_speed_100m_ms"),
        F.round(F.max("wind_gusts_10m_ms"), 1).alias("max_gust_10m_ms"),
        F.max("observed_at").alias("last_observed_at"),
    )


def transform_regional_daily(weather: DataFrame) -> DataFrame:
    """Vent moyen par région et par jour, une ligne par région et par jour."""
    return _daily_wind(weather, [F.col("region_code")])


def transform_national_daily(weather: DataFrame) -> DataFrame:
    """Vent moyen de la France par jour, une ligne par jour : tous les départements,
    pondérés par leur puissance en exploitation."""
    return _daily_wind(weather, [])


def department_weather(ctx: Context) -> int | None:
    df = transform(ctx.read("silver/department_weather"), ctx.read("gold/wind_turbine_department"))
    return ctx.write(df, "gold/department_weather", key=["department_code", "observed_at"])


def regional_weather_daily(ctx: Context) -> int | None:
    df = transform_regional_daily(ctx.read("gold/department_weather"))
    return ctx.write(df, "gold/regional_weather_daily", key=["region_code", "day"])


def national_weather_daily(ctx: Context) -> int | None:
    df = transform_national_daily(ctx.read("gold/department_weather"))
    return ctx.write(df, "gold/national_weather_daily", key=["day"])
