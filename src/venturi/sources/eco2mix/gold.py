"""Gold eco2mix : production éolienne régionale croisée avec la puissance OREOL, au
quart d'heure, puis par jour pour chaque région et pour la France."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.context import Context
from ...core.settings import CONFIG

if TYPE_CHECKING:
    from pyspark.sql import DataFrame

# Durée d'une mesure eco2mix, en heures : une puissance moyenne en MW × 0,25 h = une énergie en MWh.
MEASURE_HOURS = 0.25
# Un jour compte 96 quarts d'heure ; en dessous de ce nombre il est dit incomplet (config/venturi.toml).
MIN_QUARTER_HOURS = CONFIG["history"]["energy_min_quarter_hours"]
# Régions métropolitaines couvertes par eco2mix (la Corse ne l'est pas).
REGION_COUNT = 12
# Les jours sont ceux du calendrier français.
DAY_TIME_ZONE = "Europe/Paris"


def transform(energy: DataFrame, region: DataFrame) -> DataFrame:
    """Fait production éolienne régionale, une ligne par région et par quart d'heure.

    Croise la production mesurée par RTE (eco2mix) et la puissance en exploitation
    recensée par OREOL (`gold/wind_turbine_region`, job oreol) :

    - `rte_load_factor_pct` : taux de charge publié par RTE, rapporté à la capacité
      que RTE considère installée ;
    - `oreol_load_factor_pct` : production RTE / puissance en exploitation OREOL ;
    - `rte_implied_capacity_mw` : capacité installée que suppose le taux de RTE
      (production / taux de charge) ;
    - `load_factor_gap_pct` : écart relatif entre les deux taux de charge. Il mesure
      la différence de périmètre entre les deux sources (parcs recensés, date de
      mise à jour), pas une perte de production.

    La jointure est à gauche : une région eco2mix sans aérogénérateur OREOL garde sa
    production, avec les colonnes OREOL à null.
    """
    e = energy.alias("e")
    r = region.alias("r")
    # try_divide : un dénominateur nul (taux de charge à 0, région sans parc en
    # exploitation) donne null au lieu de faire échouer le pipeline en mode ANSI.
    oreol_load_factor = F.try_divide(F.col("e.wind_mw"), F.col("r.operating_capacity_mw")) * F.lit(100)
    rte_load_factor = F.col("e.wind_load_factor_pct")

    return e.join(r, F.col("e.region_code") == F.col("r.region_code"), "left").select(
        F.col("e.region_code").alias("region_code"),
        F.col("e.region_name").alias("region_name"),
        F.col("e.measured_at").alias("measured_at"),
        F.col("e.data_nature").alias("data_nature"),
        F.col("e.wind_mw").alias("wind_mw"),
        F.col("e.consumption_mw").alias("consumption_mw"),
        F.col("e.solar_mw").alias("solar_mw"),
        F.col("e.nuclear_mw").alias("nuclear_mw"),
        F.col("e.hydro_mw").alias("hydro_mw"),
        F.col("e.thermal_mw").alias("thermal_mw"),
        F.col("e.bioenergy_mw").alias("bioenergy_mw"),
        F.col("e.wind_coverage_pct").alias("wind_coverage_pct"),
        rte_load_factor.alias("rte_load_factor_pct"),
        F.round(F.try_divide(F.col("e.wind_mw") * F.lit(100), rte_load_factor), 0).alias("rte_implied_capacity_mw"),
        F.col("r.operating_capacity_mw").alias("oreol_operating_capacity_mw"),
        F.col("r.operating_turbine_count").alias("oreol_operating_turbine_count"),
        F.col("r.farm_count").alias("oreol_farm_count"),
        F.round(oreol_load_factor, 2).alias("oreol_load_factor_pct"),
        F.round(F.try_divide(oreol_load_factor - rte_load_factor, rte_load_factor) * F.lit(100), 1).alias("load_factor_gap_pct"),
    )


def transform_regional_daily(energy: DataFrame) -> DataFrame:
    """Production éolienne par région et par jour (heure de Paris), une ligne par région et par jour.

    - `wind_energy_mwh`, `consumption_mwh` : énergie du jour, somme des puissances
      moyennes de chaque quart d'heure × 0,25 h ;
    - `wind_coverage_pct` : production éolienne / consommation du jour ;
    - `rte_load_factor_pct` : moyenne du taux de charge publié par RTE ;
    - `oreol_load_factor_pct` : puissance moyenne du jour / puissance en exploitation
      OREOL. La puissance OREOL est celle d'aujourd'hui, appliquée à tout le passé :
      la puissance installée d'une date passée n'est pas connue ;
    - `load_factor_gap_pts` : écart entre les deux taux de charge, en points ;
    - `is_complete` : le jour compte assez de quarts d'heure pour être comparé aux autres.
    """
    day = F.to_date(F.from_utc_timestamp(F.col("measured_at"), DAY_TIME_ZONE))
    oreol_load_factor = F.try_divide(F.avg("wind_mw"), F.max("oreol_operating_capacity_mw")) * F.lit(100)

    return energy.groupBy(F.col("region_code"), day.alias("day")).agg(
        F.max("region_name").alias("region_name"),
        F.count("*").cast("int").alias("measure_count"),
        (F.count("*") >= F.lit(MIN_QUARTER_HOURS)).alias("is_complete"),
        F.round(F.sum("wind_mw") * F.lit(MEASURE_HOURS), 1).alias("wind_energy_mwh"),
        F.round(F.sum("consumption_mw") * F.lit(MEASURE_HOURS), 1).alias("consumption_mwh"),
        F.round(F.try_divide(F.sum("wind_mw"), F.sum("consumption_mw")) * F.lit(100), 2).alias("wind_coverage_pct"),
        F.round(F.avg("rte_load_factor_pct"), 2).alias("rte_load_factor_pct"),
        F.round(F.avg("rte_implied_capacity_mw"), 0).alias("rte_capacity_mw"),
        F.max("oreol_operating_capacity_mw").alias("oreol_capacity_mw"),
        F.round(oreol_load_factor, 2).alias("oreol_load_factor_pct"),
        F.round(oreol_load_factor - F.avg("rte_load_factor_pct"), 2).alias("load_factor_gap_pts"),
        F.max("measured_at").alias("last_measured_at"),
    )


def transform_national_daily(regional_daily: DataFrame) -> DataFrame:
    """Production éolienne de la France par jour, une ligne par jour : la somme des régions.

    Les taux ne sont pas des moyennes de pourcentages régionaux : l'énergie du pays
    est rapportée à la puissance du pays sur les heures mesurées (`measure_count` ×
    0,25 h par région). `is_complete` : les douze régions ont un jour complet.
    """
    hours = F.col("measure_count") * F.lit(MEASURE_HOURS)
    rte_load_factor = F.try_divide(F.sum("wind_energy_mwh"), F.sum(F.col("rte_capacity_mw") * hours)) * F.lit(100)
    oreol_load_factor = F.try_divide(F.sum("wind_energy_mwh"), F.sum(F.col("oreol_capacity_mw") * hours)) * F.lit(100)

    return regional_daily.groupBy("day").agg(
        F.count("*").cast("int").alias("region_count"),
        F.sum("measure_count").cast("int").alias("measure_count"),
        (F.min("is_complete") & (F.count("*") == F.lit(REGION_COUNT))).alias("is_complete"),
        F.round(F.sum("wind_energy_mwh"), 1).alias("wind_energy_mwh"),
        F.round(F.sum("consumption_mwh"), 1).alias("consumption_mwh"),
        F.round(F.try_divide(F.sum("wind_energy_mwh"), F.sum("consumption_mwh")) * F.lit(100), 2).alias("wind_coverage_pct"),
        F.round(rte_load_factor, 2).alias("rte_load_factor_pct"),
        F.round(F.sum("rte_capacity_mw"), 0).alias("rte_capacity_mw"),
        F.round(F.sum("oreol_capacity_mw"), 2).alias("oreol_capacity_mw"),
        F.round(oreol_load_factor, 2).alias("oreol_load_factor_pct"),
        F.round(oreol_load_factor - rte_load_factor, 2).alias("load_factor_gap_pts"),
        F.max("last_measured_at").alias("last_measured_at"),
    )


def regional_energy(ctx: Context) -> int | None:
    df = transform(ctx.read("silver/regional_energy"), ctx.read("gold/wind_turbine_region"))
    return ctx.write(df, "gold/regional_energy", key=["region_code", "measured_at"])


def regional_energy_daily(ctx: Context) -> int | None:
    df = transform_regional_daily(ctx.read("gold/regional_energy"))
    return ctx.write(df, "gold/regional_energy_daily", key=["region_code", "day"])


def national_energy_daily(ctx: Context) -> int | None:
    df = transform_national_daily(ctx.read("gold/regional_energy_daily"))
    return ctx.write(df, "gold/national_energy_daily", key=["day"])
