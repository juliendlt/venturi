from pyspark.sql import functions as F

from ...core.commons.options import CsvReadOptions
from ...core.commons.reader import CsvReader
from ...core.commons.writer import write_table
from ...core.context import Context
from ...schema.bronze.regional_energy import regional_energy_schema
from ..base import Pipeline


class BronzeRegionalEnergy(Pipeline):
    """Tous les fichiers eco2mix de la landing, tels quels.

    Les extractions successives se recouvrent (fenêtre glissante de 48 h) : le bronze
    garde tous les doublons, avec `_source_file` pour savoir quelle extraction est la
    plus récente. Le dédoublonnage se fait en silver.
    """

    name = "bronze.regional_energy"
    description = "RTE eco2mix régional : fichiers de la landing, toutes colonnes en chaîne"

    landing_key = "eco2mix_regional"
    table_key = "regional_energy"

    def run(self, context: Context) -> None:
        source = context.landing_store.resolve(context.landing.odre[self.landing_key].file_path)
        table = context.tables.bronze[self.table_key]

        context.logger.info("Lecture de %s", source)
        df = CsvReader(context.spark, source, options=CsvReadOptions(sep=";"), schema=regional_energy_schema).read()
        df = df.select("*", F.col("_metadata.file_path").alias("_source_file"))

        context.logger.info("Écriture de %s", table.full_table_name)
        context.run.output(table.full_table_name, write_table(df, table, mode="overwrite"))
