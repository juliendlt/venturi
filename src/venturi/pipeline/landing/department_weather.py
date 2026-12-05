from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from pyspark.sql import functions as F

from ...core.commons.reader import read_table
from ...core.context import Context
from ..base import Pipeline


def to_json_lines(locations: list, payload: object, label: str) -> list[str]:
    """Une ligne JSON par point : le point interrogé et la réponse brute qui lui correspond.

    `locations` : lignes avec `department_code`, `latitude`, `longitude`, dans l'ordre
    de la requête. Open-Meteo répond dans le même ordre, par une liste, ou par un
    objet s'il n'y a qu'un point.
    """
    responses = payload if isinstance(payload, list) else [payload]
    if len(responses) != len(locations):
        raise ValueError(f"{label} : {len(responses)} réponses reçues pour {len(locations)} points demandés")
    return [
        json.dumps(
            {"department_code": row.department_code, "latitude": row.latitude, "longitude": row.longitude, "response": response},
            ensure_ascii=False,
        )
        for row, response in zip(locations, responses, strict=True)
    ]


class LandingDepartmentWeather(Pipeline):
    """Vent actuel au centre de chaque département qui a des aérogénérateurs.

    Les points interrogés sont les centres des aérogénérateurs de chaque département
    (`gold.wind_turbine_department`, alimenté par le job OREOL). Open-Meteo répond à
    tous les points en une requête, dans l'ordre demandé : chaque ligne du fichier
    déposé associe le point interrogé à sa réponse brute, pour que le bronze sache à
    quel département elle correspond.
    """

    name = "landing.department_weather"
    description = "Extraction du vent Open-Meteo au centre des départements éoliens"

    landing_key = "department_weather"
    locations_key = "wind_turbine_department"

    def run(self, context: Context) -> None:
        landing = context.landing.open_meteo[self.landing_key]
        extract = landing.extract
        locations_table = context.tables.gold[self.locations_key]
        now = datetime.now(UTC)

        context.logger.info("Lecture des points à interroger dans %s", locations_table.full_table_name)
        locations = (
            read_table(context.spark, locations_table)
            .where(F.col("department_code").isNotNull() & F.col("latitude").isNotNull() & F.col("longitude").isNotNull())
            .select("department_code", "latitude", "longitude")
            .orderBy("department_code")
            .collect()
        )
        if not locations:
            raise ValueError(f"Aucun département à interroger : lancer d'abord le job oreol ({locations_table.full_table_name} vide)")

        params = {
            **extract.params,
            "latitude": ",".join(f"{row.latitude:.4f}" for row in locations),
            "longitude": ",".join(f"{row.longitude:.4f}" for row in locations),
        }
        context.logger.info("Extraction de %s pour %d départements", landing.label, len(locations))
        payload = json.loads(context.source_client.fetch(extract.url, params, landing.label))
        lines = to_json_lines(locations, payload, landing.label)
        landed = context.landing_store.save(landing.file_path, "\n".join(lines).encode("utf-8"), extract.file_extension, now)
        context.logger.info("%d lignes déposées dans %s", len(lines), landed.path)
        context.run.output(landed.path, len(lines))

        if extract.retention_days is not None:
            purged = context.landing_store.purge(landing.file_path, now - timedelta(days=extract.retention_days))
            context.logger.info("%d fichier(s) de plus de %d jours supprimé(s)", purged, extract.retention_days)
