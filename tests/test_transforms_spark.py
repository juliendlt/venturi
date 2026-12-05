"""Transformations silver et gold des sources temps réel, sur de petits DataFrames.

Ces tests démarrent Spark : ils sont ignorés si Java 17 ou plus n'est pas disponible
(Spark 4), par exemple sur un poste de développement en Java 8.
"""

import re
import shutil
import subprocess
from datetime import UTC, datetime

import pytest


def _java_major() -> int:
    if shutil.which("java") is None:
        return 0
    output = subprocess.run(["java", "-version"], capture_output=True, text=True).stderr
    match = re.search(r'version "(\d+)(?:\.(\d+))?', output)
    if not match:
        return 0
    major = int(match.group(1))
    return int(match.group(2)) if major == 1 else major


pytestmark = pytest.mark.skipif(_java_major() < 17, reason="Spark 4 demande Java 17 ou plus")


@pytest.fixture(scope="module")
def spark():
    from pyspark.sql import SparkSession

    session = (
        SparkSession.builder.master("local[1]").appName("venturi-tests")
        .config("spark.sql.shuffle.partitions", "1").config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )
    yield session
    session.stop()


ECO2MIX_COLUMNS = [
    "code_insee_region", "libelle_region", "nature", "date_heure", "consommation", "eolien", "solaire",
    "nucleaire", "hydraulique", "thermique", "bioenergies", "tco_eolien", "tch_eolien", "_source_file",
]


def _eco2mix(region, date_heure, eolien, tch, source_file):
    return (region, "Grand Est", "Données temps réel", date_heure, "5000", eolien, "10", "0", "0", "0", "0", "4.0", tch, source_file)


def test_silver_regional_energy_types_filters_and_keeps_latest_extraction(spark):
    from venturi.pipeline.silver.regional_energy import transform

    bronze = spark.createDataFrame(
        [
            _eco2mix("44", "2026-12-05T11:45:00+00:00", "1000", "20.0", "file:/raw/20261205T120000Z.csv"),
            _eco2mix("44", "2026-12-05T11:45:00+00:00", "1100", "22.0", "file:/raw/20261205T130000Z.csv"),
            _eco2mix("44", "2026-12-05T12:00:00+00:00", None, None, "file:/raw/20261205T130000Z.csv"),
        ],
        ECO2MIX_COLUMNS,
    )
    rows = transform(bronze).collect()

    assert len(rows) == 1
    assert rows[0].wind_mw == 1100.0
    assert rows[0].wind_load_factor_pct == 22.0
    assert rows[0].measured_at.replace(tzinfo=UTC) == datetime(2026, 12, 5, 11, 45, tzinfo=UTC)


def test_gold_regional_energy_load_factors(spark):
    from venturi.pipeline.gold.regional_energy import transform

    energy = spark.createDataFrame(
        [("44", "Grand Est", datetime(2026, 12, 5, 11, 45), "Données temps réel", 1000.0, 5000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 20.0, 25.0),
         ("93", "PACA", datetime(2026, 12, 5, 11, 45), "Données temps réel", 0.0, 5000.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)],
        "region_code string, region_name string, measured_at timestamp, data_nature string, wind_mw double, "
        "consumption_mw double, solar_mw double, nuclear_mw double, hydro_mw double, thermal_mw double, "
        "bioenergy_mw double, wind_coverage_pct double, wind_load_factor_pct double",
    )
    region = spark.createDataFrame(
        [("44", 5000.0, 2000, 300)],
        "region_code string, operating_capacity_mw double, operating_turbine_count int, farm_count int",
    )
    rows = {row.region_code: row for row in transform(energy, region).collect()}

    assert rows["44"].oreol_load_factor_pct == 20.0
    assert rows["44"].rte_implied_capacity_mw == 4000.0
    assert rows["44"].load_factor_gap_pct == -20.0
    # Taux de charge nul et région sans parc OREOL : null, pas d'échec en mode ANSI.
    assert rows["93"].oreol_load_factor_pct is None
    assert rows["93"].rte_implied_capacity_mw is None


def test_gold_department_weather_regime(spark):
    from venturi.pipeline.gold.department_weather import transform

    weather = spark.createDataFrame(
        [("08", 49.6, 4.6, datetime(2026, 12, 5, 12, 0), 2.0, 2.5, 270.0, 4.0, 3.0),
         ("57", 49.0, 6.6, datetime(2026, 12, 5, 12, 0), 9.0, 13.0, 250.0, 18.0, 5.0)],
        "department_code string, latitude double, longitude double, observed_at timestamp, wind_speed_10m_ms double, "
        "wind_speed_100m_ms double, wind_direction_100m_deg double, wind_gusts_10m_ms double, temperature_2m_c double",
    )
    department = spark.createDataFrame(
        [("08", "44", 400, 900.0)], "department_code string, region_code string, turbine_count int, operating_capacity_mw double"
    )
    rows = {row.department_code: row for row in transform(weather, department).collect()}

    assert rows["08"].production_regime == "Sous le seuil de démarrage"
    assert rows["57"].production_regime == "Pleine puissance"
    assert rows["57"].region_code is None
