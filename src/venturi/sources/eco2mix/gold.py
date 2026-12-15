"""Gold eco2mix : production éolienne régionale croisée avec la puissance OREOL."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.context import Context

if TYPE_CHECKING:
    from pyspark.sql import DataFrame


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


def regional_energy(ctx: Context) -> int | None:
    df = transform(ctx.read("silver/regional_energy"), ctx.read("gold/wind_turbine_region"))
    return ctx.write(df, "gold/regional_energy", key=["region_code", "measured_at"])
