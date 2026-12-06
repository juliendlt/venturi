"""Registre des pipelines exécutables depuis le point d'entrée.

Pour rendre un pipeline exécutable : l'ajouter à la liste ci-dessous.
"""

from .base import Pipeline
from .bronze.department_weather import BronzeDepartmentWeather
from .bronze.regional_energy import BronzeRegionalEnergy
from .bronze.wind_farm import BronzeWindFarm
from .bronze.wind_turbine import BronzeWindTurbine
from .gold.department_weather import GoldDepartmentWeather
from .gold.regional_energy import GoldRegionalEnergy
from .gold.wind_farm import GoldWindFarm
from .gold.wind_turbine import GoldWindTurbine
from .gold.wind_turbine_department import GoldWindTurbineDepartment
from .gold.wind_turbine_region import GoldWindTurbineRegion
from .landing.department_weather import LandingDepartmentWeather
from .landing.eco2mix_regional import LandingEco2mixRegional
from .landing.versioned_files import LandingVersionedFiles
from .silver.department_weather import SilverDepartmentWeather
from .silver.regional_energy import SilverRegionalEnergy
from .silver.wind_farm import SilverWindFarm
from .silver.wind_turbine import SilverWindTurbine

_PIPELINES: list[type[Pipeline]] = [
    LandingVersionedFiles,
    LandingEco2mixRegional,
    LandingDepartmentWeather,
    BronzeWindFarm,
    BronzeWindTurbine,
    SilverWindFarm,
    SilverWindTurbine,
    GoldWindFarm,
    GoldWindTurbine,
    GoldWindTurbineDepartment,
    GoldWindTurbineRegion,
    BronzeRegionalEnergy,
    SilverRegionalEnergy,
    GoldRegionalEnergy,
    BronzeDepartmentWeather,
    SilverDepartmentWeather,
    GoldDepartmentWeather,
]


def _build_registry(pipelines: list[type[Pipeline]]) -> dict[str, type[Pipeline]]:
    registry: dict[str, type[Pipeline]] = {}
    for pipeline in pipelines:
        if pipeline.name in registry:
            raise ValueError(f"Nom de pipeline en double : {pipeline.name!r}")
        registry[pipeline.name] = pipeline
    return registry


PIPELINES = _build_registry(_PIPELINES)
