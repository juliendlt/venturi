"""Site statique : jeux de données, supervision et export, sans lac réel."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from venturi.site import datasets, export, supervision
from venturi.sources import ECO2MIX, OREOL

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def _energy(code, minutes_ago, wind):
    return {column: None for column in datasets.ENERGY_COLUMNS.values()} | {
        "region_code": code, "measured_at": NOW - timedelta(minutes=minutes_ago), "wind_mw": wind,
    }


def test_latest_energy_keeps_last_measure_and_24h_series():
    rows = [_energy("44", 15, 900.0), _energy("44", 0, 1000.0), _energy("44", 25 * 60, 100.0), _energy("93", 0, 50.0)]
    regions = {region["code"]: region for region in datasets.latest_energy(rows)}
    assert regions["44"]["wind_mw"] == 1000.0
    assert [value for _, value in regions["44"]["series"]] == [900.0, 1000.0]
    assert regions["93"]["series"] == [[NOW, 50.0]]


def test_turbines_without_coordinates_are_not_placed():
    row = {column: None for column in datasets.TURBINE_COLUMNS.values()}
    assert datasets.placed_turbines([row | {"longitude": 4.123456789, "latitude": 49.1}, row]) == [
        {name: None for name in datasets.TURBINE_COLUMNS} | {"lon": 4.12346, "lat": 49.1}
    ]


def _run(step, status, hours_ago, execution="e1", rows=10):
    started = NOW - timedelta(hours=hours_ago)
    return {
        "execution_id": execution, "job": step.split(".")[0], "step": step, "status": status, "started_at": started,
        "ended_at": started + timedelta(seconds=30), "rows": rows, "error": "boom" if status == "failed" else None,
        "log_url": "https://ci/1",
    }


def test_supervision_summarizes_the_last_24_hours_and_each_step():
    runs = [
        _run("eco2mix.landing.regional_energy", "failed", 1, "e2"),
        _run("eco2mix.landing.regional_energy", "success", 2),
        _run("eco2mix.landing.regional_energy", "success", 30, "e0"),
    ]
    payload = supervision.build(runs, ["eco2mix.landing.regional_energy", "eco2mix.bronze.regional_energy"], [], [], NOW)

    assert payload["summary"]["runs_24h"] == 2
    assert payload["summary"]["failed_24h"] == 1
    assert payload["summary"]["success_rate_24h"] == 50.0
    assert [step["name"] for step in payload["steps"]] == ["eco2mix.landing.regional_energy", "eco2mix.bronze.regional_energy"]
    assert len(payload["steps"][0]["history"]) == 3 and payload["steps"][1]["history"] == []
    assert payload["steps"][0]["history"][0]["duration_s"] == 30.0
    assert [run["execution_id"] for run in payload["last_execution"]] == ["e2"]
    assert len(payload["errors_24h"]) == 1


def test_source_is_late_when_its_data_is_too_old():
    assert supervision.freshness(ECO2MIX, NOW - timedelta(hours=1), NOW)["late"] is False
    assert supervision.freshness(ECO2MIX, NOW - timedelta(hours=4), NOW)["late"] is True
    assert supervision.freshness(ECO2MIX, None, NOW)["late"] is True
    # Fichier versionné : jamais en retard.
    assert supervision.freshness(OREOL, None, NOW) | {"late": False} == supervision.freshness(OREOL, None, NOW)


def test_export_refuses_a_folder_that_is_not_an_export(tmp_path, local_settings):
    (tmp_path / "notes.txt").write_text("à garder", encoding="utf-8")
    with pytest.raises(SystemExit):
        export.export(tmp_path, local_settings)
    assert (tmp_path / "notes.txt").exists()


def test_export_writes_page_datasets_contours_and_supervision(tmp_path, local_settings):
    out = tmp_path / "site"
    export.export(out, local_settings)
    export.export(out, local_settings)  # un export précédent est remplacé

    for path in ["index.html", "static/map.js", "api/meta.json", "api/regions.json", "api/energy.json", "api/sources.json",
                 "api/geo/regions.json", "api/geo/departments.json", "api/monitoring.json"]:
        assert (out / path).is_file(), path
    # Lac vide : jeux vides, toutes les étapes « jamais exécutées », sources en retard.
    assert json.loads((out / "api" / "regions.json").read_text(encoding="utf-8")) == []
    monitoring = json.loads((out / "api" / "monitoring.json").read_text(encoding="utf-8"))
    assert all(step["history"] == [] for step in monitoring["steps"])
    assert {source["key"]: source["late"] for source in monitoring["sources"]} == {
        "oreol": False, "eco2mix": True, "weather": True, "geo": False,
    }
    assert set(json.loads((out / "api" / "sources.json").read_text(encoding="utf-8"))) == {"oreol", "eco2mix", "weather", "geo"}
