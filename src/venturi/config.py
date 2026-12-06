import os
from pathlib import Path

import yaml

from .core.model.job_model import JobsModel
from .core.model.landing_model import LandingsModel
from .core.model.platform_model import PlatformModel
from .core.model.table_model import TablesModel

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TABLES_CONFIG_PATH = PROJECT_ROOT / "config" / "tables.yaml"
LANDING_CONFIG_PATH = PROJECT_ROOT / "config" / "landing.yaml"
JOBS_CONFIG_PATH = PROJECT_ROOT / "config" / "jobs.yaml"
PLATFORM_CONFIG_PATH = PROJECT_ROOT / "config" / "platform.yaml"


def _load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_tables(path: Path = TABLES_CONFIG_PATH) -> TablesModel:
    """Charge et valide les tables du YAML"""
    return TablesModel.model_validate(_load_yaml(path))


def load_landing(path: Path = LANDING_CONFIG_PATH) -> LandingsModel:
    """Charge et valide les jeux de données de la landing"""
    return LandingsModel.model_validate(_load_yaml(path))


def load_jobs(path: Path = JOBS_CONFIG_PATH) -> JobsModel:
    """Charge et valide les jobs (enchaînements de pipelines)"""
    return JobsModel.model_validate(_load_yaml(path))


def platform_config_path() -> Path:
    """Fichier de plateforme : `VENTURI_PLATFORM` s'il est défini (ex. la CI), sinon
    `config/platform.yaml`. Un chemin relatif part de la racine du projet."""
    chosen = os.environ.get("VENTURI_PLATFORM")
    return PROJECT_ROOT / chosen if chosen else PLATFORM_CONFIG_PATH


def load_platform(path: Path | None = None) -> PlatformModel:
    """Charge et valide les services de la plateforme et leurs adaptateurs"""
    return PlatformModel.model_validate(_load_yaml(path or platform_config_path()))
