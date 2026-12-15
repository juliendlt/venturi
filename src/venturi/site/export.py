"""Export de la carte et de la supervision en site statique : `venturi export <dossier>`.

Écrit la page, ses fichiers et chaque jeu de données en JSON (`api/regions.json`,
`api/history.json`, `api/monitoring.json`…).
Le dossier se publie tel quel sur GitHub Pages ; en local, il se sert avec
`python -m http.server -d <dossier>`.
"""

from __future__ import annotations

import json
import logging
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..core.monitoring import load_runs
from ..core.settings import CONFIG
from ..jobs import all_step_names
from ..sources import SOURCES
from ..sources.geo import DEPARTMENT_BOUNDARY, REGION_BOUNDARY
from . import datasets, history, supervision
from .tables import read_table, table_info

if TYPE_CHECKING:
    from ..core.settings import Settings

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"
# La carte montre les dernières valeurs des sources temps réel : les tables historisées
# ne sont relues que sur cette profondeur.
RECENT_DAYS = 7
# Profondeur de l'onglet Historique (config/venturi.toml).
HISTORY_DAYS = CONFIG["history"]["days"]


def to_json(payload: Any) -> str:
    def default(value: Any) -> str:
        if isinstance(value, datetime | date):
            return value.isoformat()
        raise TypeError(f"type non sérialisable : {type(value).__name__}")

    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=default)


def write_json(out: Path, path: str, payload: Any) -> None:
    target = out / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(to_json(payload), encoding="utf-8")


def map_datasets(settings: Settings, now: datetime) -> dict[str, Any]:
    """Jeux de données de la carte, par chemin servi."""
    recent = now - timedelta(days=RECENT_DAYS)

    def read(table: str, columns: dict[str, str], since: tuple[str, datetime] | None = None) -> datasets.Rows:
        return read_table(settings, table, list(columns.values()), since)

    return {
        "api/regions.json": datasets.rename(read("gold/wind_turbine_region", datasets.REGION_COLUMNS), datasets.REGION_COLUMNS),
        "api/departments.json": datasets.rename(
            read("gold/wind_turbine_department", datasets.DEPARTMENT_COLUMNS), datasets.DEPARTMENT_COLUMNS
        ),
        "api/farms.json": datasets.rename(read("gold/wind_farm", datasets.FARM_COLUMNS), datasets.FARM_COLUMNS),
        "api/turbines.json": datasets.placed_turbines(read("gold/wind_turbine", datasets.TURBINE_COLUMNS)),
        "api/energy.json": datasets.latest_energy(
            read("gold/regional_energy", datasets.ENERGY_COLUMNS, since=("measured_at", recent))
        ),
        "api/weather.json": datasets.latest_weather(
            read("gold/department_weather", datasets.WEATHER_COLUMNS, since=("observed_at", recent))
        ),
        # Source, licence et lien de chaque source, pour l'attribution affichée (US-05).
        "api/sources.json": {
            source.key: {"label": source.label, "attribution": source.attribution, "license": source.license, "url": source.url}
            for source in SOURCES
        },
    }


ENERGY_DAILY_COLUMNS = [
    "day", "is_complete", "wind_energy_mwh", "wind_coverage_pct", "rte_load_factor_pct", "oreol_load_factor_pct",
    "load_factor_gap_pts", "last_measured_at",
]
WEATHER_DAILY_COLUMNS = ["day", "is_complete", "wind_speed_100m_ms", "last_observed_at"]


def history_dataset(settings: Settings) -> dict[str, Any]:
    """KPI journaliers de l'onglet Historique, lus dans les agrégats gold journaliers (US-17)."""
    return history.build(
        read_table(settings, "gold/regional_energy_daily", ["region_code", "region_name", *ENERGY_DAILY_COLUMNS]),
        read_table(settings, "gold/national_energy_daily", ENERGY_DAILY_COLUMNS),
        read_table(settings, "gold/regional_weather_daily", ["region_code", *WEATHER_DAILY_COLUMNS]),
        read_table(settings, "gold/national_weather_daily", WEATHER_DAILY_COLUMNS),
        HISTORY_DAYS,
    )


def latest_data_at(settings: Settings, table: str, column: str) -> datetime | None:
    values = [row[column] for row in read_table(settings, table, [column]) if row[column] is not None]
    if not values:
        return None
    latest = max(values)
    return latest if latest.tzinfo else latest.replace(tzinfo=UTC)


def monitoring(settings: Settings, now: datetime) -> dict[str, Any]:
    step_names = all_step_names()
    sources = [
        supervision.freshness(
            source,
            latest_data_at(settings, source.freshness_table, source.freshness_column) if source.freshness_table else None,
            now,
        )
        for source in SOURCES
    ]
    # Une table par étape bronze, silver ou gold : `eco2mix.silver.regional_energy` -> `silver/regional_energy`.
    tables = [
        table_info(settings, f"{layer}/{table}")
        for layer, table in (name.split(".")[1:] for name in step_names)
        if layer != "landing"
    ]
    return supervision.build(load_runs(settings), step_names, sources, tables, now)


def export(out: Path, settings: Settings) -> None:
    # Le dossier est vidé : on refuse un dossier qui n'est pas un export précédent.
    if out.exists() and any(out.iterdir()) and not (out / "api" / "meta.json").exists():
        raise SystemExit(f"{out} n'est ni vide ni un export VENTURI : choisir un autre dossier")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    now = datetime.now(UTC)
    # Écrit en premier : il marque le dossier comme un export, même interrompu.
    write_json(out, "api/meta.json", {"generated_at": now})

    shutil.copy(STATIC_DIR / "index.html", out / "index.html")
    shutil.copytree(STATIC_DIR, out / "static", ignore=shutil.ignore_patterns("index.html"))
    # Les fichiers commençant par « _ » restent servis tels quels par GitHub Pages.
    (out / ".nojekyll").touch()

    (out / "api" / "geo").mkdir(parents=True)
    shutil.copy(REGION_BOUNDARY, out / "api" / "geo" / "regions.json")
    shutil.copy(DEPARTMENT_BOUNDARY, out / "api" / "geo" / "departments.json")

    payloads = map_datasets(settings, now)
    payloads["api/history.json"] = history_dataset(settings)
    payloads["api/monitoring.json"] = monitoring(settings, now)
    for path, payload in payloads.items():
        write_json(out, path, payload)
    logger.info("Site exporté dans %s : %d jeux de données", out, len(payloads))
