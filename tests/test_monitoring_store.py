from datetime import UTC, datetime, timedelta

from venturi.ports.monitoring import LogEntry, Run, RunOutput, RunStatus

T0 = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


def _run(run_id: str, pipeline: str, started_at: datetime, status=RunStatus.RUNNING, job=None) -> Run:
    return Run(run_id=run_id, pipeline=pipeline, status=status, started_at=started_at, job=job)


def test_run_lifecycle(store):
    store.start(_run("r1", "bronze.wind_farm", T0, job="oreol"))
    store.add_output("r1", RunOutput("venturi.bronze.wind_farm", 4024, T0))
    store.add_log("r1", LogEntry(T0, "INFO", "venturi.bronze.wind_farm", "Lecture"))
    store.finish("r1", RunStatus.SUCCESS, T0 + timedelta(seconds=12), 4024, None)

    run = store.run("r1")
    assert run.status == RunStatus.SUCCESS
    assert run.duration_s == 12
    assert run.rows_written == 4024
    assert [o.rows for o in store.outputs("r1")] == [4024]
    assert [entry.message for entry in store.logs("r1")] == ["Lecture"]


def test_latest_by_pipeline_and_history(store):
    store.start(_run("a", "silver.wind_farm", T0, RunStatus.FAILED))
    store.start(_run("b", "silver.wind_farm", T0 + timedelta(hours=1), RunStatus.SUCCESS))
    store.start(_run("c", "gold.wind_farm", T0, RunStatus.SUCCESS))

    latest = store.latest_by_pipeline()
    assert latest["silver.wind_farm"].run_id == "b"
    assert latest["gold.wind_farm"].run_id == "c"
    assert [run.run_id for run in store.recent_runs(10, "silver.wind_farm")] == ["b", "a"]


def test_last_job_start(store):
    assert store.last_job_start("oreol") is None
    store.start(_run("a", "bronze.wind_farm", T0, job="oreol"))
    store.start(_run("b", "bronze.wind_turbine", T0 + timedelta(minutes=1), job="oreol"))
    assert store.last_job_start("oreol") == T0 + timedelta(minutes=1)


def test_fail_running_and_purge(store):
    store.start(_run("old", "bronze.wind_farm", T0 - timedelta(days=40), RunStatus.SUCCESS))
    store.add_log("old", LogEntry(T0, "INFO", "x", "ancien"))
    store.start(_run("stuck", "bronze.wind_farm", T0))

    assert store.fail_running(T0, "Interrompu") == 1
    assert store.run("stuck").status == RunStatus.FAILED
    assert store.purge(T0 - timedelta(days=30)) == 1
    assert store.run("old") is None
    assert store.logs("old") == []
