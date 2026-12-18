"""Site statique : jeux de données, supervision et export, sans lac réel."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest

from venturi.site import datasets, export, history, supervision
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


def test_export_refuses_a_folder_that_is_not_an_export(tmp_path, local_execution):
    (tmp_path / "notes.txt").write_text("à garder", encoding="utf-8")
    with pytest.raises(SystemExit):
        export.export(tmp_path, local_execution)
    assert (tmp_path / "notes.txt").exists()


def test_export_writes_page_datasets_contours_and_supervision(tmp_path, local_execution):
    out = tmp_path / "site"
    export.export(out, local_execution)
    export.export(out, local_execution)  # un export précédent est remplacé

    for path in ["index.html", "static/map.js", "api/meta.json", "api/regions.json", "api/energy.json", "api/sources.json",
                 "api/geo/regions.json", "api/geo/departments.json", "api/monitoring.json", "api/history.json"]:
        assert (out / path).is_file(), path
    # Lac vide : jeux vides, toutes les étapes « jamais exécutées », sources en retard.
    assert json.loads((out / "api" / "regions.json").read_text(encoding="utf-8")) == []
    assert json.loads((out / "api" / "history.json").read_text(encoding="utf-8"))["scopes"] == []
    monitoring = json.loads((out / "api" / "monitoring.json").read_text(encoding="utf-8"))
    assert all(step["history"] == [] for step in monitoring["steps"])
    assert {source["key"]: source["late"] for source in monitoring["sources"]} == {
        "oreol": False, "eco2mix": True, "weather": True, "geo": False,
    }
    assert set(json.loads((out / "api" / "sources.json").read_text(encoding="utf-8"))) == {"oreol", "eco2mix", "weather", "geo"}


DAY0 = date(2026, 11, 1)


def _energy_day(offset, energy_mwh, complete=True, **region):
    return region | {
        "day": DAY0 + timedelta(days=offset), "is_complete": complete, "wind_energy_mwh": energy_mwh,
        "wind_coverage_pct": 10.0, "rte_load_factor_pct": 20.0, "oreol_load_factor_pct": 22.0, "load_factor_gap_pts": 2.0,
        "last_measured_at": NOW,
    }


def test_history_current_value_is_the_last_complete_day_with_its_context():
    # 40 jours à 1 000 MWh, un dernier jour complet à 1 200 MWh, puis le jour en cours, incomplet.
    national = [_energy_day(offset, 1000.0) for offset in range(40)] + [_energy_day(40, 1200.0), _energy_day(41, 300.0, complete=False)]
    payload = history.build([], national, [], [], depth_days=365)

    assert payload["days"][0] == DAY0 and len(payload["days"]) == 42
    energy = payload["scopes"][0]["kpis"]["wind_energy_gwh"]
    assert payload["scopes"][0]["code"] == "FR"
    assert energy["current"] == {"day": DAY0 + timedelta(days=40), "value": 1.2}
    assert energy["values"][-1] is None  # jour incomplet : un trou, pas une valeur
    assert energy["avg_7d"] == {"average": 1.0, "difference": 0.2, "percent": 20.0}
    assert energy["avg_30d"]["percent"] == 20.0
    assert energy["trend"] == "up"
    assert energy["periods"]["14"]["max"] == {"day": DAY0 + timedelta(days=40), "value": 1.2}
    assert energy["periods"]["all"]["day_count"] == 41
    # Un KPI en pourcentage se compare en points, sans pourcentage de pourcentage.
    load_factor = payload["scopes"][0]["kpis"]["oreol_load_factor_pct"]
    assert load_factor["avg_7d"] == {"average": 22.0, "difference": 0.0, "percent": None}
    assert load_factor["trend"] == "stable"
    assert payload["coverage"]["energy"]["day_count"] == 41 and payload["coverage"]["weather"] is None


def test_history_says_nothing_when_the_history_is_too_short():
    payload = history.build([], [_energy_day(offset, 1000.0) for offset in range(5)], [], [], depth_days=365)
    energy = payload["scopes"][0]["kpis"]["wind_energy_gwh"]

    assert energy["current"]["value"] == 1.0
    assert energy["avg_7d"] is None and energy["avg_30d"] is None and energy["trend"] is None
    # Aucune donnée météo : le KPI existe, sans valeur.
    wind = payload["scopes"][0]["kpis"]["wind_speed_100m_ms"]
    assert wind["current"] is None and set(wind["values"]) == {None}


def test_history_has_one_scope_per_region_and_keeps_missing_days_as_gaps():
    regional = [
        _energy_day(0, 100.0, region_code="44", region_name="Grand Est"),
        _energy_day(2, 300.0, region_code="44", region_name="Grand Est"),
        _energy_day(2, 50.0, region_code="53", region_name="Bretagne"),
    ]
    payload = history.build(regional, [_energy_day(0, 150.0), _energy_day(2, 350.0)], [], [], depth_days=365)

    assert [scope["name"] for scope in payload["scopes"]] == ["France", "Bretagne", "Grand Est"]
    assert payload["scopes"][2]["kpis"]["wind_energy_gwh"]["values"] == [0.1, None, 0.3]
    assert payload["scopes"][1]["kpis"]["wind_energy_gwh"]["values"] == [None, None, 0.05]


def test_history_is_limited_to_the_exported_depth():
    payload = history.build([], [_energy_day(offset, 1000.0) for offset in range(30)], [], [], depth_days=10)
    assert len(payload["days"]) == 10 and payload["days"][-1] == DAY0 + timedelta(days=29)
