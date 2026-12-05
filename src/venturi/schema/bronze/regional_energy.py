"""Schéma bronze de RTE eco2mix régional temps réel (export CSV d'ODRÉ, séparateur `;`).

En bronze, toutes les colonnes sont lues en chaîne : le typage se fait en silver.
Seules les colonnes demandées dans `config/landing.yaml` (paramètre `select`) sont
présentes, dans cet ordre.
"""

from pyspark.sql.types import StringType, StructField, StructType

regional_energy_schema = StructType(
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
