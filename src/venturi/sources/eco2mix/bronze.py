"""Bronze eco2mix : tous les fichiers de la landing, toutes colonnes en chaîne.

Les extractions successives se recouvrent (fenêtre glissante de 48 h) : le bronze
garde les doublons, avec `_source_file` pour savoir quelle extraction est la plus
récente. Le dédoublonnage se fait en silver.
"""

from __future__ import annotations

from pyspark.sql.types import StringType, StructField, StructType

from ...core.context import Context
from ...core.lake import read_csv
from . import LANDING_FOLDER

# Colonnes demandées à l'extraction (`landing.PARAMS["select"]`), dans cet ordre.
SCHEMA = StructType(
    [
        StructField("code_insee_region", StringType(), True),
        StructField("libelle_region", StringType(), True),
        StructField("nature", StringType(), True),
        StructField("date_heure", StringType(), True),
        StructField("consommation", StringType(), True),
        StructField("eolien", StringType(), True),
        StructField("solaire", StringType(), True),
        StructField("nucleaire", StringType(), True),
        StructField("hydraulique", StringType(), True),
        StructField("thermique", StringType(), True),
        StructField("bioenergies", StringType(), True),
        StructField("tco_eolien", StringType(), True),
        StructField("tch_eolien", StringType(), True),
    ]
)


def regional_energy(ctx: Context) -> int | None:
    df = read_csv(ctx.spark, ctx.landing.spark_uri(LANDING_FOLDER), SCHEMA, sep=";")
    return ctx.write(df, "bronze/regional_energy")
