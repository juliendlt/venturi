"""Bronze Open-Meteo : toutes les extractions déposées dans la landing, structure
imbriquée conservée, toutes valeurs en chaîne (y compris les nombres), historisées.

Chaque exécution ajoute au bronze les fichiers de la landing qu'il ne contient pas
encore (`_source_file`) : la landing est purgée, le bronze garde tout (ADR 0021).
"""

from __future__ import annotations

from pyspark.sql.types import StringType, StructField, StructType

from ...core.context import Context
from ...core.landing.files import landing_uri
from ...core.spark.lake import read_json_lines
from . import LANDING_FOLDER

CURRENT_SCHEMA = StructType(
    [
        StructField("time", StringType(), True),
        StructField("interval", StringType(), True),
        StructField("wind_speed_10m", StringType(), True),
        StructField("wind_speed_100m", StringType(), True),
        StructField("wind_direction_100m", StringType(), True),
        StructField("wind_gusts_10m", StringType(), True),
        StructField("temperature_2m", StringType(), True),
    ]
)

RESPONSE_SCHEMA = StructType(
    [
        StructField("latitude", StringType(), True),
        StructField("longitude", StringType(), True),
        StructField("elevation", StringType(), True),
        StructField("current", CURRENT_SCHEMA, True),
    ]
)

SCHEMA = StructType(
    [
        StructField("department_code", StringType(), True),
        StructField("region_code", StringType(), True),
        StructField("latitude", StringType(), True),
        StructField("longitude", StringType(), True),
        StructField("response", RESPONSE_SCHEMA, True),
    ]
)


def department_weather(ctx: Context) -> int | None:
    df = read_json_lines(ctx.spark, landing_uri(ctx.storage, LANDING_FOLDER), SCHEMA)
    return ctx.append(df, "bronze.department_weather", key=["_source_file"])
