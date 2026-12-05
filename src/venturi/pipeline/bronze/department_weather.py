from pyspark.sql import functions as F

from ...core.commons.reader import JsonReader
from ...core.commons.writer import write_table
from ...core.context import Context
from ...schema.bronze.department_weather import department_weather_schema
from ..base import Pipeline


class BronzeDepartmentWeather(Pipeline):
    """Tous les fichiers Open-Meteo de la landing, structure imbriquée conservée."""

    name = "bronze.department_weather"
    description = "Open-Meteo : fichiers de la landing, toutes valeurs en chaîne"

    landing_key = "department_weather"
    table_key = "department_weather"

    def run(self, context: Context) -> None:
        source = context.landing_store.resolve(context.landing.open_meteo[self.landing_key].file_path)
        table = context.tables.bronze[self.table_key]

        context.logger.info("Lecture de %s", source)
        df = JsonReader(context.spark, source, schema=department_weather_schema).read()
        df = df.select("*", F.col("_metadata.file_path").alias("_source_file"))

        context.logger.info("Écriture de %s", table.full_table_name)
        context.run.output(table.full_table_name, write_table(df, table, mode="overwrite"))
