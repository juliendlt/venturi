"""Lanceur de jobs, sans Spark : les faux pipelines n'accèdent jamais à `context.spark`."""

from venturi.core.run import redact
from venturi.monitoring.base import RunStatus
from venturi.pipeline.base import Pipeline
from venturi.runners.base import Runner


class NoSpark:
    def get(self):
        raise AssertionError("Spark ne doit pas démarrer")

    def stop(self):
        pass


class Writes(Pipeline):
    name = "bronze.fake"
    description = "écrit 10 lignes"

    def run(self, context):
        context.logger.info("token=abc123 dans un message")
        context.run.output("venturi.bronze.fake", 10)


class Fails(Pipeline):
    name = "silver.fake"
    description = "échoue"

    def run(self, context):
        raise ValueError("colonne puissance_mw invalide\nTrace Java…")


class Downstream(Pipeline):
    name = "gold.fake"
    description = "dépend du silver"

    def run(self, context):
        raise AssertionError("ne doit pas être lancé")


class FakeRunner(Runner):
    """Runner sans Spark, sans landing ni lecteur de tables."""

    name = "test"
    landing_store = None
    table_reader = None

    def table_location(self, table_path: str) -> str:
        return table_path


def _runner(store) -> FakeRunner:
    runner = FakeRunner()
    runner.spark = NoSpark()
    runner.run_store = store
    runner.source_client = None
    return runner


def test_job_stops_after_failure_and_marks_followers_skipped(store):
    assert _runner(store).run_job("test", [Writes, Fails, Downstream]) is False

    latest = store.latest_by_pipeline()
    assert latest["bronze.fake"].status == RunStatus.SUCCESS
    assert latest["bronze.fake"].rows_written == 10
    assert latest["silver.fake"].status == RunStatus.FAILED
    assert latest["silver.fake"].error == "ValueError : colonne puissance_mw invalide"
    assert latest["gold.fake"].status == RunStatus.SKIPPED
    assert "silver.fake" in latest["gold.fake"].error
    # Les trois runs partagent le même lancement de job.
    assert len({run.job_run_id for run in latest.values()}) == 1


def test_logs_are_recorded_with_secrets_masked(store):
    _runner(store).run_job("test", [Writes])
    run = store.latest_by_pipeline()["bronze.fake"]
    messages = [entry.message for entry in store.logs(run.run_id)]
    assert "token=*** dans un message" in messages
    assert not any("abc123" in message for message in messages)


def test_failed_run_logs_contain_traceback(store):
    _runner(store).run_job("test", [Fails])
    run = store.latest_by_pipeline()["silver.fake"]
    assert any("Traceback" in entry.message for entry in store.logs(run.run_id))


def test_redact():
    assert redact("https://api?apikey=XYZ&x=1") == "https://api?apikey=***&x=1"
    assert redact("password: hunter2") == "password: ***"
    assert redact("access_token=abc&x=1") == "access_token=***&x=1"
    assert redact("client_secret=zz") == "client_secret=***"
    assert redact("Authorization: Bearer eyJabc.def") == "Authorization: ***"
    assert redact('{"api_key": "k1"}') == '{"api_key": "***"}'
    assert redact("Lecture de 4024 lignes") == "Lecture de 4024 lignes"


class BrokenStore:
    """Supervision indisponible (base verrouillée, disque plein)."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise OSError("database is locked")
        return fail


def test_monitoring_failure_never_fails_the_pipeline():
    assert _runner(BrokenStore()).run_job("test", [Writes]) is True
