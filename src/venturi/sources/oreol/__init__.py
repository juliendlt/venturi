"""Registre OREOL des parcs éoliens et des aérogénérateurs, versionné dans le dépôt
(`data/raw/oreol/`) et mis à jour à la main."""

from ...core.config.settings import REPO_RAW
from ..source import Source

SOURCE = Source(
    key="oreol",
    label="Registre OREOL – parcs et aérogénérateurs",
    attribution="Registre OREOL",
    license="Licence Ouverte Etalab 2.0",
    url="https://www.data.gouv.fr/fr/datasets/?q=OREOL",
)

WIND_FARM_FOLDER = REPO_RAW / "oreol" / "wind_farm"
WIND_TURBINE_FOLDER = REPO_RAW / "oreol" / "wind_turbine"
