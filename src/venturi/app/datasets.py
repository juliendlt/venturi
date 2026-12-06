"""Jeux de données servis à la carte, lus dans les tables gold par le `TableReader`.

Chaque jeu renomme les colonnes par un dictionnaire explicite `{nom servi: colonne}`
et arrondit les coordonnées : la page ne reçoit que ce qu'elle affiche.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..core.model.table_model import TableModel
    from ..ports.tables import TableReader

# Coordonnées arrondies à 5 décimales (environ 1 m).
_COORDINATES = {"lon", "lat", "west", "east", "south", "north"}


def read_renamed(reader: TableReader, table: TableModel, columns: dict[str, str]) -> list[dict[str, Any]]:
    rows = reader.read(table, list(columns.values()))
    renamed = []
    for row in rows:
        item = {}
        for served, column in columns.items():
            value = row[column]
            if served in _COORDINATES and value is not None:
                value = round(value, 5)
            # Un timestamp Delta est en UTC ; s'il arrive sans fuseau (selon l'encodage
            # Parquet de Spark), on le rend explicite pour que la page ne le lise pas en
            # heure locale.
            if isinstance(value, datetime) and value.tzinfo is None:
                value = value.replace(tzinfo=UTC)
            item[served] = value
        renamed.append(item)
    return renamed


REGION_COLUMNS = {
    "code": "region_code",
    "department_count": "department_count",
    "farm_count": "farm_count",
    "turbine_count": "turbine_count",
    "capacity_mw": "capacity_mw",
    "operating_turbine_count": "operating_turbine_count",
    "operating_capacity_mw": "operating_capacity_mw",
    "avg_turbine_capacity_mw": "avg_turbine_capacity_mw",
    "max_tip_height_m": "max_tip_height_m",
    "manufacturer": "main_manufacturer",
    "lon": "longitude",
    "lat": "latitude",
    "west": "min_longitude",
    "east": "max_longitude",
    "south": "min_latitude",
    "north": "max_latitude",
}

DEPARTMENT_COLUMNS = {
    "code": "department_code",
    "region": "region_code",
    "farm_count": "farm_count",
    "turbine_count": "turbine_count",
    "capacity_mw": "capacity_mw",
    "operating_turbine_count": "operating_turbine_count",
    "operating_capacity_mw": "operating_capacity_mw",
    "avg_turbine_capacity_mw": "avg_turbine_capacity_mw",
    "max_tip_height_m": "max_tip_height_m",
    "manufacturer": "main_manufacturer",
    "lon": "longitude",
    "lat": "latitude",
    "west": "min_longitude",
    "east": "max_longitude",
    "south": "min_latitude",
    "north": "max_latitude",
}

FARM_COLUMNS = {
    "id": "farm_id",
    "name": "farm_name",
    "department": "department_code",
    "region": "region_code",
    "capacity_mw": "capacity_mw",
    "turbine_count": "turbine_count",
    "located_turbine_count": "located_turbine_count",
    "manufacturer": "main_manufacturer",
    "commissioning_date": "commissioning_date",
    "state": "operating_state",
    "permit_status": "permit_status",
    "updated_at": "updated_at",
    "lon": "longitude",
    "lat": "latitude",
}

TURBINE_COLUMNS = {
    "id": "turbine_id",
    "name": "turbine_name",
    "farm_id": "farm_id",
    "commune": "commune_name",
    "capacity_mw": "capacity_mw",
    "tip_height_m": "tip_height_m",
    "hub_height_m": "hub_height_m",
    "rotor_diameter_m": "rotor_diameter_m",
    "manufacturer": "manufacturer",
    "model": "model",
    "lon": "longitude",
    "lat": "latitude",
}


def regions(reader: TableReader, table: TableModel) -> list[dict[str, Any]]:
    return read_renamed(reader, table, REGION_COLUMNS)


def departments(reader: TableReader, table: TableModel) -> list[dict[str, Any]]:
    return read_renamed(reader, table, DEPARTMENT_COLUMNS)


def farms(reader: TableReader, table: TableModel) -> list[dict[str, Any]]:
    return read_renamed(reader, table, FARM_COLUMNS)


def turbines(reader: TableReader, table: TableModel) -> list[dict[str, Any]]:
    # Un aérogénérateur sans coordonnées ne peut pas être placé sur la carte.
    return [row for row in read_renamed(reader, table, TURBINE_COLUMNS) if row["lon"] is not None and row["lat"] is not None]


# --- Production éolienne régionale (RTE eco2mix croisé avec OREOL) ---------------

ENERGY_COLUMNS = {
    "code": "region_code",
    "name": "region_name",
    "measured_at": "measured_at",
    "wind_mw": "wind_mw",
    "consumption_mw": "consumption_mw",
    "wind_coverage_pct": "wind_coverage_pct",
    "rte_load_factor_pct": "rte_load_factor_pct",
    "rte_implied_capacity_mw": "rte_implied_capacity_mw",
    "oreol_capacity_mw": "oreol_operating_capacity_mw",
    "oreol_turbine_count": "oreol_operating_turbine_count",
    "oreol_farm_count": "oreol_farm_count",
    "oreol_load_factor_pct": "oreol_load_factor_pct",
    "load_factor_gap_pct": "load_factor_gap_pct",
}

# Profondeur de la courbe de production envoyée avec chaque région.
SERIES_HOURS = 24


def regional_energy(reader: TableReader, table: TableModel) -> list[dict[str, Any]]:
    """Dernier quart d'heure publié de chaque région, avec sa courbe des 24 dernières heures."""
    rows = sorted(read_renamed(reader, table, ENERGY_COLUMNS), key=lambda row: row["measured_at"])
    by_region: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_region.setdefault(row["code"], []).append(row)

    regions = []
    for measures in by_region.values():
        latest = dict(measures[-1])
        since = latest["measured_at"] - timedelta(hours=SERIES_HOURS)
        latest["series"] = [[row["measured_at"], row["wind_mw"]] for row in measures if row["measured_at"] > since]
        regions.append(latest)
    return regions


# --- Vent par département (Open-Meteo) -------------------------------------------

WEATHER_COLUMNS = {
    "code": "department_code",
    "region": "region_code",
    "observed_at": "observed_at",
    "lon": "longitude",
    "lat": "latitude",
    "wind_10m_ms": "wind_speed_10m_ms",
    "wind_100m_ms": "wind_speed_100m_ms",
    "direction_deg": "wind_direction_100m_deg",
    "gusts_ms": "wind_gusts_10m_ms",
    "temperature_c": "temperature_2m_c",
    "regime": "production_regime",
    "turbine_count": "turbine_count",
    "capacity_mw": "operating_capacity_mw",
}


def department_weather(reader: TableReader, table: TableModel) -> list[dict[str, Any]]:
    """Dernière mesure de chaque département."""
    latest: dict[str, dict[str, Any]] = {}
    for row in read_renamed(reader, table, WEATHER_COLUMNS):
        current = latest.get(row["code"])
        if current is None or row["observed_at"] > current["observed_at"]:
            latest[row["code"]] = row
    return list(latest.values())
