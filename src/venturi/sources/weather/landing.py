"""Extraction Open-Meteo : vent actuel au centre de chaque département, vers la landing.

Les points interrogés sont une liste fixe, propre à cette source :
`department_centers.csv`, le centre géographique des 96 départements métropolitains
(calculé une fois à partir des contours france-geojson) et le code de leur région. L'extraction ne dépend donc
d'aucune autre source ni d'aucune table du lac.

Open-Meteo répond à tous les points en une requête, dans l'ordre demandé : chaque
ligne du fichier déposé associe le point interrogé à sa réponse brute, pour que le
bronze sache à quel département elle correspond.
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ...core.context import Context
from ...core.http_client import http_get
from ...core.settings import CONFIG
from . import LANDING_FOLDER, SOURCE

logger = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
PARAMS = {
    "current": "wind_speed_10m,wind_speed_100m,wind_direction_100m,wind_gusts_10m,temperature_2m",
    "wind_speed_unit": "ms",
    "timeformat": "unixtime",
}
# Fichiers plus anciens supprimés à chaque extraction (config/venturi.toml).
RETENTION_DAYS = CONFIG["sources"]["weather"]["retention_days"]
DEPARTMENT_CENTERS = Path(__file__).with_name("department_centers.csv")


def load_points(path: Path = DEPARTMENT_CENTERS) -> list[dict[str, str]]:
    """Points à interroger : `department_code`, `region_code`, `latitude`, `longitude`."""
    with open(path, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def to_json_lines(points: list[dict[str, str]], payload: object) -> list[str]:
    """Une ligne JSON par point : le point interrogé et la réponse qui lui correspond.

    Open-Meteo répond dans l'ordre de la requête, par une liste, ou par un objet s'il
    n'y a qu'un point.
    """
    responses = payload if isinstance(payload, list) else [payload]
    if len(responses) != len(points):
        raise ValueError(f"{SOURCE.label} : {len(responses)} réponses reçues pour {len(points)} points demandés")
    return [
        json.dumps(
            {
                "department_code": point["department_code"],
                "region_code": point["region_code"],
                "latitude": point["latitude"],
                "longitude": point["longitude"],
                "response": response,
            },
            ensure_ascii=False,
        )
        for point, response in zip(points, responses, strict=True)
    ]


def department_weather(ctx: Context) -> int:
    now = datetime.now(UTC)
    points = load_points()
    params = {
        **PARAMS,
        "latitude": ",".join(point["latitude"] for point in points),
        "longitude": ",".join(point["longitude"] for point in points),
    }
    payload = json.loads(http_get(URL, params, SOURCE.label))
    lines = to_json_lines(points, payload)
    path = ctx.landing.save(LANDING_FOLDER, "\n".join(lines).encode("utf-8"), "jsonl", now)
    logger.info("%d lignes déposées dans %s", len(lines), path)
    purged = ctx.landing.purge(LANDING_FOLDER, now - timedelta(days=RETENTION_DAYS))
    logger.info("%d fichier(s) de plus de %d jours supprimé(s)", purged, RETENTION_DAYS)
    return len(lines)
