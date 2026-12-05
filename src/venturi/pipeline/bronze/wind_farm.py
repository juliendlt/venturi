from ...core.commons.reader import CsvReader
from ...core.commons.writer import write_table
from ...core.context import Context
from ...schema.bronze.wind_farm import wind_farm_schema
from ..base import Pipeline


class BronzeWindFarm(Pipeline):
    name = "bronze.wind_farm"
    description = "Registre OREOL des parcs éoliens"

    landing_key = "wind_farm"
    table_key = "wind_farm"

    def run(self, context: Context) -> None:
        source = context.landing_store.resolve(context.landing.oreol[self.landing_key].file_path)
        table = context.tables.bronze[self.table_key]

        context.logger.info("Lecture de %s", source)
        df = CsvReader(context.spark, source, schema=wind_farm_schema).read()

        context.logger.info("Écriture de %s", table.full_table_name)
        context.run.output(table.full_table_name, write_table(df, table, mode="overwrite"))
