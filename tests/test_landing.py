"""Pipelines landing, avec de faux adaptateurs : ni réseau ni Spark."""

import json
from collections import namedtuple
from datetime import UTC, datetime
from pathlib import Path

import pytest

from venturi.config import load_landing, load_tables
from venturi.core.context import Context
from venturi.core.run import RunRecorder
from venturi.landing.local import LocalLandingStore
from venturi.pipeline.landing.department_weather import to_json_lines
from venturi.pipeline.landing.eco2mix_regional import (
    LandingEco2mixRegional,
    count_csv_rows,
)

Location = namedtuple("Location", "department_code latitude longitude")


class FakeSource:
    def __init__(self, content: bytes):
        self.content = content
        self.calls = []

    def fetch(self, url, params, label):
        self.calls.append((url, dict(params), label))
        return self.content


def _context(tmp_path: Path, store, source) -> Context:
    import logging

    return Context(
        spark_provider=None, tables=load_tables(), landing=load_landing(), logger=logging.getLogger("venturi.test"),
        project_root=tmp_path, run=RunRecorder(store, "r1"), source_client=source,
        landing_store=LocalLandingStore(tmp_path),
    )


def test_count_csv_rows_ignores_bom_header_and_blank_lines():
    assert count_csv_rows("﻿a;b\n1;2\n\n3;4\n".encode()) == 2
    assert count_csv_rows(b"a;b\n") == 0


def test_eco2mix_landing_saves_file_with_config_params(tmp_path, store):
    source = FakeSource(b"code_insee_region;eolien\n44;1200\n32;900\n")
    context = _context(tmp_path, store, source)
    LandingEco2mixRegional().run(context)

    url, params, label = source.calls[0]
    assert "eco2mix-regional-tr" in url
    assert params["delimiter"] == ";"
    files = list((tmp_path / "data/raw/odre/eco2mix_regional").glob("*.csv"))
    assert len(files) == 1
    assert context.run.rows_written == 2


def test_eco2mix_empty_response_keeps_previous_files(tmp_path, store):
    landing = LocalLandingStore(tmp_path)
    landing.save("data/raw/odre/eco2mix_regional/", b"h\n1\n", "csv", datetime.now(UTC))
    LandingEco2mixRegional().run(_context(tmp_path, store, FakeSource(b"code_insee_region;eolien\n")))
    assert len(landing.list_files("data/raw/odre/eco2mix_regional/")) == 1


def test_weather_lines_pair_each_location_with_its_response():
    locations = [Location("08", 49.6, 4.6), Location("57", 49.0, 6.6)]
    payload = [{"current": {"wind_speed_100m": 7.1}}, {"current": {"wind_speed_100m": 9.4}, "location_id": 1}]
    lines = [json.loads(line) for line in to_json_lines(locations, payload, "Open-Meteo")]
    assert [line["department_code"] for line in lines] == ["08", "57"]
    assert lines[1]["response"]["current"]["wind_speed_100m"] == 9.4


def test_weather_single_location_object_response():
    lines = to_json_lines([Location("08", 49.6, 4.6)], {"current": {}}, "Open-Meteo")
    assert len(lines) == 1


def test_weather_response_count_mismatch_fails():
    with pytest.raises(ValueError, match="1 réponses reçues pour 2 points"):
        to_json_lines([Location("08", 1, 1), Location("57", 2, 2)], [{}], "Open-Meteo")
