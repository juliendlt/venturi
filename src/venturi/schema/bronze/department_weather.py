"""Schéma bronze du vent Open-Meteo par département (fichier JSON Lines de la landing).

Chaque ligne associe le point interrogé (département, coordonnées) à la réponse
brute d'Open-Meteo pour ce point, structure imbriquée conservée. Toutes les
valeurs sont lues en chaîne, y compris les nombres : le typage se fait en silver.
"""

from pyspark.sql.types import StringType, StructField, StructType

current_schema = StructType(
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

response_schema = StructType(
    [
        StructField("latitude", StringType(), True),
        StructField("longitude", StringType(), True),
        StructField("elevation", StringType(), True),
        StructField("current", current_schema, True),
    ]
)

department_weather_schema = StructType(
    [
        StructField("department_code", StringType(), True),
        StructField("latitude", StringType(), True),
        StructField("longitude", StringType(), True),
        StructField("response", response_schema, True),
    ]
)
