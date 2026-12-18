"""Contours des régions et des départements (france-geojson), versionnés dans le dépôt
et servis tels quels à la carte."""

from ...core.config.settings import REPO_RAW
from ..source import Source

SOURCE = Source(
    key="geo",
    label="Contours des régions et départements (france-geojson)",
    attribution="france-geojson",
    license="Licence Ouverte Etalab 2.0",
    url="https://github.com/gregoiredavid/france-geojson",
)

REGION_BOUNDARY = REPO_RAW / "geo" / "region_boundary" / "regions.geojson"
DEPARTMENT_BOUNDARY = REPO_RAW / "geo" / "department_boundary" / "departements.geojson"
