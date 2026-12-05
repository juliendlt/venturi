"""Application : cache des jeux de données et supervision, avec un faux lecteur de tables."""

import gzip
import json
from datetime import UTC, datetime

from venturi.app.monitoring import MonitoringService
from venturi.app.server import DatasetCache
from venturi.config import load_jobs, load_landing, load_tables
from venturi.ports.monitoring import Run, RunStatus
from venturi.ports.tables import TableInfo


class FakeReader:
    def __init__(self):
        self.version = 0
        self.reads = 0

    def info(self, table):
        return TableInfo(self.version, datetime(2026, 12, 5, tzinfo=UTC), 3)

    def read(self, table, columns):
        self.reads += 1
        # Colonnes datées (`*_at`) : une vieille date, pour tester la fraîcheur.
        return [{column: datetime(2026, 1, 1) if column.endswith("_at") else 1 for column in columns}]


class FakeLanding:
    def list_files(self, file_path):
        return []


def test_dataset_is_rebuilt_only_when_version_changes():
    reader = FakeReader()
    table = load_tables().gold["wind_farm"]
    cache = DatasetCache(reader, [table], lambda: reader.read(table, ["farm_id"]), refresh_seconds=0)

    assert json.loads(gzip.decompress(cache.get())) == [{"farm_id": 1}]
    cache.get()
    assert reader.reads == 1
    reader.version = 1
    cache.get()
    assert reader.reads == 2


def test_failed_rebuild_keeps_previous_body():
    reader = FakeReader()
    calls = {"n": 0}

    def build():
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("table illisible")
        return [1]

    cache = DatasetCache(reader, [load_tables().gold["wind_farm"]], build, refresh_seconds=0)
    first = cache.get()
    reader.version = 1
    assert cache.get() == first


def test_overview_lists_every_pipeline_with_never_run_status(store):
    store.start(Run("r1", "bronze.wind_farm", RunStatus.FAILED, datetime.now(UTC), job="oreol", error="boom"))
    service = MonitoringService(store, FakeReader(), FakeLanding(), load_tables(), load_landing(), load_jobs)

    overview = service.overview()
    by_name = {p["name"]: p for p in overview["pipelines"]}
    assert by_name["bronze.wind_farm"]["last_run"]["status"] == "failed"
    assert by_name["gold.wind_farm"]["last_run"] is None
    assert overview["summary"]["failed_24h"] == 1
    assert [run["error"] for run in overview["errors_24h"]] == ["boom"]
    # Pipelines triés par zone : bronze avant silver avant gold.
    zones = [p["zone"] for p in overview["pipelines"]]
    assert zones == sorted(zones, key=["landing", "bronze", "silver", "gold"].index)


def test_freshness_reports_missing_sources_and_tables(store):
    service = MonitoringService(store, FakeReader(), FakeLanding(), load_tables(), load_landing(), load_jobs)
    freshness = service.freshness()
    assert all(source["file_count"] == 0 for source in freshness["sources"])
    # La fraîcheur se juge sur la donnée : une donnée de janvier est en retard.
    eco2mix = next(source for source in freshness["sources"] if source["key"] == "eco2mix_regional")
    assert eco2mix["data_at"] == datetime(2026, 1, 1, tzinfo=UTC)
    assert eco2mix["late"] is True
    assert all(table["version"] == 0 for table in freshness["tables"])


class RowsReader:
    def __init__(self, rows):
        self.rows = rows

    def read(self, table, columns):
        return [{column: row.get(column) for column in columns} for row in self.rows]


def test_regional_energy_keeps_latest_measure_and_24h_series():
    from datetime import timedelta

    from venturi.app.datasets import department_weather, regional_energy

    t0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    rows = [
        {"region_code": "44", "measured_at": t0 - timedelta(hours=h), "wind_mw": 100.0 + h}
        for h in (30, 23, 1, 0)
    ] + [{"region_code": "32", "measured_at": t0, "wind_mw": 50.0}]
    energy = {region["code"]: region for region in regional_energy(RowsReader(rows), None)}

    assert energy["44"]["wind_mw"] == 100.0
    assert energy["44"]["measured_at"] == t0
    # La mesure de 30 h n'entre pas dans la courbe des 24 dernières heures.
    assert [point[1] for point in energy["44"]["series"]] == [123.0, 101.0, 100.0]

    weather = department_weather(RowsReader([
        {"department_code": "08", "observed_at": t0 - timedelta(hours=1), "wind_speed_100m_ms": 4.0},
        {"department_code": "08", "observed_at": t0, "wind_speed_100m_ms": 9.0},
    ]), None)
    assert [(w["code"], w["wind_100m_ms"]) for w in weather] == [("08", 9.0)]
