from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import Window
from pyspark.sql import functions as F

from ...core.commons.reader import read_table
from ...core.commons.writer import write_table
from ...core.context import Context
from ..base import Pipeline

if TYPE_CHECKING:
    from pyspark.sql import DataFrame


def transform(bronze: DataFrame) -> DataFrame:
    """Bilan électrique régional typé, une ligne par région et par quart d'heure.

    Les puissances sont des moyennes sur le quart d'heure, en MW. `tco_eolien` (taux
    de couverture : production éolienne / consommation) et `tch_eolien` (taux de
    charge : production éolienne / capacité éolienne installée selon RTE) sont en %.
    `date_heure` porte son décalage horaire : la conversion en timestamp est exacte.

    Les quarts d'heure à venir, publiés vides par RTE, sont écartés. Les extractions
    se recouvrant, un même quart d'heure peut venir de plusieurs fichiers : on garde
    celui de l'extraction la plus récente (nom de fichier horodaté le plus grand).
    """
    typed = bronze.select(
        F.col("code_insee_region").alias("region_code"),
        F.trim(F.col("libelle_region")).alias("region_name"),
        F.col("nature").alias("data_nature"),
        F.col("date_heure").cast("timestamp").alias("measured_at"),
        F.col("consommation").cast("double").alias("consumption_mw"),
        F.col("eolien").cast("double").alias("wind_mw"),
        F.col("solaire").cast("double").alias("solar_mw"),
        F.col("nucleaire").cast("double").alias("nuclear_mw"),
        F.col("hydraulique").cast("double").alias("hydro_mw"),
        F.col("thermique").cast("double").alias("thermal_mw"),
        F.col("bioenergies").cast("double").alias("bioenergy_mw"),
        F.col("tco_eolien").cast("double").alias("wind_coverage_pct"),
        F.col("tch_eolien").cast("double").alias("wind_load_factor_pct"),
        F.col("_source_file").alias("source_file"),
    ).where(F.col("wind_mw").isNotNull())

    latest_first = Window.partitionBy("region_code", "measured_at").orderBy(F.col("source_file").desc())
    return (
        typed.withColumn("_rank", F.row_number().over(latest_first))
        .where(F.col("_rank") == 1)
        .drop("_rank")
    )


class SilverRegionalEnergy(Pipeline):
    name = "silver.regional_energy"
    description = "Bilan électrique régional : typage, quarts d'heure publiés, dédoublonnage"

    table_key = "regional_energy"

    def run(self, context: Context) -> None:
        source = context.tables.bronze[self.table_key]
        table = context.tables.silver[self.table_key]

        context.logger.info("Lecture de %s", source.full_table_name)
        df = transform(read_table(context.spark, source))

        context.logger.info("Écriture de %s", table.full_table_name)
        context.run.output(table.full_table_name, write_table(df, table, mode="overwrite"))
