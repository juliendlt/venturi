from datetime import UTC, datetime, timedelta

from venturi.core.model.job_model import JobsModel
from venturi.ports.monitoring import Run, RunStatus
from venturi.scheduler import due_jobs

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
JOBS = JobsModel.model_validate({
    "hourly": {"description": "h", "every_minutes": 60, "pipelines": ["bronze.wind_farm"]},
    "daily": {"description": "d", "every_minutes": 1440, "pipelines": ["bronze.wind_farm"]},
    "manual": {"description": "m", "pipelines": ["bronze.wind_farm"]},
})


def test_never_run_jobs_are_due_except_manual(store):
    assert due_jobs(JOBS, store, NOW, {}) == ["hourly", "daily"]


def test_job_due_after_its_interval(store):
    store.start(Run("a", "bronze.wind_farm", RunStatus.SUCCESS, NOW - timedelta(minutes=61), job="hourly"))
    store.start(Run("b", "bronze.wind_farm", RunStatus.SUCCESS, NOW - timedelta(hours=2), job="daily"))
    assert due_jobs(JOBS, store, NOW, {}) == ["hourly"]


def test_recent_attempt_prevents_relaunch_loop(store):
    # Un job qui plante avant d'écrire dans la supervision n'est pas relancé à chaque tour.
    assert due_jobs(JOBS, store, NOW, {"hourly": NOW - timedelta(minutes=1), "daily": NOW}) == []


def test_grace_absorbs_a_late_external_trigger(store):
    # Cron de la CI : le run précédent a démarré avec 5 min de retard, celui-ci est à l'heure.
    store.start(Run("a", "bronze.wind_farm", RunStatus.SUCCESS, NOW - timedelta(minutes=55), job="hourly"))
    store.start(Run("b", "bronze.wind_farm", RunStatus.SUCCESS, NOW - timedelta(hours=1), job="daily"))
    assert due_jobs(JOBS, store, NOW, {}) == []
    assert due_jobs(JOBS, store, NOW, {}, grace=timedelta(minutes=15)) == ["hourly"]
