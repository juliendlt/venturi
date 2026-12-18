"""Transformations silver et gold, sur de petits DataFrames et sur les fichiers OREOL du dépôt.

Ces tests démarrent Spark : ils sont ignorés si Java 17 ou plus n'est pas disponible
(Spark 4), par exemple sur un poste de développement en Java 8.
"""

import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta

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

    # Sous Windows, Spark cherche `python3` pour ses processus Python : on lui donne celui des tests.
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    session = (
        SparkSession.builder.master("local[1]").appName("venturi-tests")
        .config("spark.sql.shuffle.partitions", "1").config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.ansi.enabled", "true")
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
    from venturi.sources.eco2mix.silver import transform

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
    assert rows[0].measured_at.astimezone(UTC) == datetime(2026, 12, 5, 11, 45, tzinfo=UTC)


def test_gold_regional_energy_load_factors(spark):
    from venturi.sources.eco2mix.gold import transform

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
    from venturi.sources.weather.gold import transform

    weather = spark.createDataFrame(
        [("08", "44", 49.6, 4.6, datetime(2026, 12, 5, 12, 0), 2.0, 2.5, 270.0, 4.0, 3.0),
         ("57", "44", 49.0, 6.6, datetime(2026, 12, 5, 12, 0), 9.0, 13.0, 250.0, 18.0, 5.0)],
        "department_code string, region_code string, latitude double, longitude double, observed_at timestamp, wind_speed_10m_ms double, "
        "wind_speed_100m_ms double, wind_direction_100m_deg double, wind_gusts_10m_ms double, temperature_2m_c double",
    )
    department = spark.createDataFrame(
        [("08", "44", 400, 900.0)], "department_code string, region_code string, turbine_count int, operating_capacity_mw double"
    )
    rows = {row.department_code: row for row in transform(weather, department).collect()}

    assert rows["08"].production_regime == "Sous le seuil de démarrage"
    assert rows["57"].production_regime == "Pleine puissance"
    assert rows["08"].operating_capacity_mw == 900.0
    # Département sans aérogénérateur OREOL : la région vient de la météo, la puissance est à zéro.
    assert rows["57"].region_code == "44"
    assert (rows["57"].turbine_count, rows["57"].operating_capacity_mw) == (0, 0.0)


def test_silver_department_weather_flattens_and_keeps_latest_extraction(spark):
    from pyspark.sql.types import StringType, StructField, StructType

    from venturi.sources.weather.bronze import SCHEMA
    from venturi.sources.weather.silver import transform

    def line(wind_100m, source_file):
        current = ("1796472000", "900", "2.0", wind_100m, "270", "4.0", "3.5")
        return ("08", "44", "49.6", "4.6", ("49.62", "4.62", "150.0", current), source_file)

    bronze = spark.createDataFrame(
        [line("7.5", "file:/raw/20261205T120000Z.jsonl"), line("8.5", "file:/raw/20261205T130000Z.jsonl")],
        StructType([*SCHEMA.fields, StructField("_source_file", StringType(), True)]),
    )
    rows = transform(bronze).collect()

    assert len(rows) == 1
    assert (rows[0].department_code, rows[0].region_code, rows[0].wind_speed_100m_ms) == ("08", "44", 8.5)
    assert rows[0].observed_at.astimezone(UTC) == datetime.fromtimestamp(1796472000, UTC)
    assert rows[0].model_elevation_m == 150.0


def test_lambert93_origin_is_3_degrees_east_46_5_north(spark):
    """Le point d'origine de la projection (X0 = 700 000 m, Y0 = 6 600 000 m) est
    par définition à 3° Est et 46,5° Nord."""
    from pyspark.sql import functions as F

    from venturi.sources.oreol.lambert93 import lambert93_to_latitude, lambert93_to_longitude

    point = spark.createDataFrame([(700000.0, 6600000.0)], "x double, y double")
    row = point.select(
        lambert93_to_longitude(F.col("x"), F.col("y")).alias("longitude"),
        lambert93_to_latitude(F.col("x"), F.col("y")).alias("latitude"),
    ).first()

    assert row.longitude == pytest.approx(3.0, abs=1e-6)
    assert row.latitude == pytest.approx(46.5, abs=1e-6)


def test_read_csv_fails_when_the_header_differs_from_the_schema(spark, tmp_path):
    from pyspark.sql.types import StringType, StructField, StructType

    from venturi.core.spark.lake import read_csv

    schema = StructType([StructField("a", StringType(), True), StructField("b", StringType(), True)])
    expected, shifted = tmp_path / "expected", tmp_path / "shifted"
    expected.mkdir()
    shifted.mkdir()
    # Avec la marque d'ordre des octets (BOM) des exports ODRÉ.
    (expected / "file.csv").write_bytes("\ufeffa;b\n1;2\n".encode())
    (shifted / "file.csv").write_bytes(b"b;a\n1;2\n")

    rows = read_csv(spark, str(expected), schema, sep=";").collect()
    assert (rows[0].a, rows[0].b) == ("1", "2")
    with pytest.raises(Exception, match="(?i)header"):
        read_csv(spark, str(shifted), schema, sep=";").collect()


def test_check_key_rejects_empty_null_and_duplicate_keys(spark):
    from venturi.core.spark.lake import DataQualityError, check_key

    schema = "region_code string, measured_at string, wind_mw double"
    check_key(spark.createDataFrame([("44", "t1", 1.0), ("44", "t2", 2.0)], schema), "silver.t", ["region_code", "measured_at"])
    with pytest.raises(DataQualityError, match="aucune ligne"):
        check_key(spark.createDataFrame([], schema), "silver.t", ["region_code", "measured_at"])
    with pytest.raises(DataQualityError, match="1 ligne\\(s\\) sans clé"):
        check_key(spark.createDataFrame([("44", None, 1.0)], schema), "silver.t", ["region_code", "measured_at"])
    with pytest.raises(DataQualityError, match="1 ligne\\(s\\) en double"):
        check_key(spark.createDataFrame([("44", "t1", 1.0), ("44", "t1", 2.0)], schema), "silver.t", ["region_code", "measured_at"])


def test_gold_energy_daily_sums_the_day_in_paris_time_and_flags_incomplete_days(spark):
    from venturi.sources.eco2mix import gold

    def measures(region, name, day_start_utc, count, wind_mw, capacity_mw):
        return [
            (region, name, day_start_utc + timedelta(minutes=15 * index), wind_mw, 4 * wind_mw, 20.0, 5 * wind_mw, capacity_mw)
            for index in range(count)
        ]

    # Le 5 décembre à Paris commence le 4 à 23 h UTC.
    start = datetime(2026, 12, 4, 23, 0, tzinfo=UTC)
    energy = spark.createDataFrame(
        measures("44", "Grand Est", start, 96, 1000.0, 4000.0)
        + measures("53", "Bretagne", start, 96, 200.0, 1000.0)
        + measures("44", "Grand Est", start + timedelta(days=1), 10, 1000.0, 4000.0),
        "region_code string, region_name string, measured_at timestamp, wind_mw double, consumption_mw double, "
        "rte_load_factor_pct double, rte_implied_capacity_mw double, oreol_operating_capacity_mw double",
    )
    regional = gold.transform_regional_daily(energy)
    rows = {(row.region_code, str(row.day)): row for row in regional.collect()}

    full = rows[("44", "2026-12-05")]
    assert (full.measure_count, full.is_complete) == (96, True)
    assert (full.wind_energy_mwh, full.wind_coverage_pct) == (24000.0, 25.0)
    assert (full.oreol_load_factor_pct, full.rte_load_factor_pct, full.load_factor_gap_pts) == (25.0, 20.0, 5.0)
    assert rows[("44", "2026-12-06")].is_complete is False

    national = {str(row.day): row for row in gold.transform_national_daily(regional.where("day = '2026-12-05'")).collect()}
    france = national["2026-12-05"]
    # Somme des régions ; le taux est celui du pays, pas la moyenne des taux régionaux (25 % et 20 %).
    assert france.wind_energy_mwh == 28800.0
    assert france.oreol_load_factor_pct == 24.0
    # Deux régions sur douze : le jour national n'est pas complet.
    assert (france.region_count, france.is_complete) == (2, False)


def test_gold_weather_daily_weights_departments_by_operating_capacity(spark):
    from venturi.sources.weather import gold

    start = datetime(2026, 12, 4, 23, 0, tzinfo=UTC)
    weather = spark.createDataFrame(
        [("08", "44", start + timedelta(hours=hour), 10.0, 15.0, 300.0) for hour in range(24)]
        + [("57", "44", start + timedelta(hours=hour), 4.0, 9.0, 100.0) for hour in range(24)]
        + [("75", "11", start + timedelta(hours=hour), 6.0, 8.0, 0.0) for hour in range(3)],
        "department_code string, region_code string, observed_at timestamp, wind_speed_100m_ms double, "
        "wind_gusts_10m_ms double, operating_capacity_mw double",
    )
    regional = {row.region_code: row for row in gold.transform_regional_daily(weather).collect()}

    assert (regional["44"].hour_count, regional["44"].is_complete) == (24, True)
    assert regional["44"].wind_speed_100m_ms == 8.5  # (10 × 300 + 4 × 100) / 400
    assert regional["44"].max_gust_10m_ms == 15.0
    # Région sans puissance en exploitation : pas de vent pondéré, et trop peu d'heures.
    assert regional["11"].wind_speed_100m_ms is None and regional["11"].is_complete is False
    assert gold.transform_national_daily(weather).first().wind_speed_100m_ms == 8.5


def test_oreol_chain_on_the_versioned_files(spark):
    """Bronze → gold OREOL sur les fichiers du dépôt, sans écrire de table."""
    from venturi.core.spark.lake import read_csv
    from venturi.sources.oreol import WIND_FARM_FOLDER, WIND_TURBINE_FOLDER, gold, silver
    from venturi.sources.oreol.bronze import WIND_FARM_SCHEMA, WIND_TURBINE_SCHEMA

    farm = silver.transform_wind_farm(read_csv(spark, str(WIND_FARM_FOLDER), WIND_FARM_SCHEMA)).cache()
    turbine = silver.transform_wind_turbine(read_csv(spark, str(WIND_TURBINE_FOLDER), WIND_TURBINE_SCHEMA)).cache()

    # Guillemets doublés dans le CSV : la valeur garde un seul guillemet, sans les délimiteurs.
    names = {row.farm_name for row in farm.where(farm.farm_id == "0005521130").collect()}
    assert names == {'Parc éolien Bourbriac Nord "les landes"'}

    gold_turbine = gold.transform_wind_turbine(turbine, farm).cache()
    placed = gold_turbine.where("latitude IS NOT NULL").first()
    assert 41 < placed.latitude < 52 and -6 < placed.longitude < 10

    regions = gold.transform_region(gold_turbine).collect()
    departments = gold.transform_department(gold_turbine).collect()
    assert 10 <= len(regions) <= 18 and 60 < len(departments) <= 96
    assert gold.transform_wind_farm(farm, turbine).count() == farm.select("farm_id").distinct().count()
