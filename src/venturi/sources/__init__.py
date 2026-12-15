"""Sources de données : un dossier par source, un module par couche
(`landing`, `bronze`, `silver`, `gold`), une fonction par table."""

from .eco2mix import SOURCE as ECO2MIX
from .geo import SOURCE as GEO
from .oreol import SOURCE as OREOL
from .weather import SOURCE as WEATHER

SOURCES = [OREOL, ECO2MIX, WEATHER, GEO]
