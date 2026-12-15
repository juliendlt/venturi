"""Bronze Open-Meteo : tous les fichiers de la landing, structure imbriquée conservée,
toutes valeurs en chaîne (y compris les nombres)."""

from __future__ import annotations

from pyspark.sql.types import StringType, StructField, StructType

from ...core.context import Context
from ...core.lake import read_json_lines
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
    df = read_json_lines(ctx.spark, ctx.landing.spark_uri(LANDING_FOLDER), SCHEMA)
    return ctx.write(df, "bronze/department_weather")
