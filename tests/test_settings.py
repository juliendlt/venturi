"""Emplacements des données selon l'environnement."""

from venturi.core.settings import GITHUB, LOCAL, PROJECT_ROOT


def test_local_paths_are_under_the_project():
    assert LOCAL.uri("silver/regional_energy") == str(PROJECT_ROOT / "data" / "silver" / "regional_energy")
    assert LOCAL.spark_uri("silver/regional_energy") == LOCAL.uri("silver/regional_energy")
    assert LOCAL.storage_options() is None


def test_github_paths_are_on_s3_with_s3a_for_spark():
    assert GITHUB.uri("gold/wind_farm") == "s3://venturi-lake/venturi/data/gold/wind_farm"
    assert GITHUB.spark_uri("gold/wind_farm") == "s3a://venturi-lake/venturi/data/gold/wind_farm"


def test_github_storage_options_take_keys_from_environment(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "id")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    options = GITHUB.storage_options()
    assert options["AWS_ENDPOINT_URL"] == "https://s3.eu-central-003.backblazeb2.com"
    assert (options["AWS_ACCESS_KEY_ID"], options["AWS_SECRET_ACCESS_KEY"]) == ("id", "secret")
