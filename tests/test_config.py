"""Cohérence des fichiers de config/ : ils sont la source de vérité des jobs et des tables."""

import pytest
from pydantic import ValidationError

from venturi.config import load_jobs, load_landing, load_platform, load_tables
from venturi.core.model.job_model import JobsModel
from venturi.pipeline.registry import PIPELINES


def test_all_configs_load():
    load_tables()
    load_landing()
    load_platform()
    load_jobs()


def test_jobs_only_reference_registered_pipelines():
    for name, job in load_jobs().items():
        unknown = [pipeline for pipeline in job.pipelines if pipeline not in PIPELINES]
        assert not unknown, f"job {name} : pipelines inconnus {unknown}"


def test_every_registered_pipeline_belongs_to_a_job():
    scheduled = {pipeline for _, job in load_jobs().items() for pipeline in job.pipelines}
    assert set(PIPELINES) <= scheduled


def test_jobs_respect_zone_order():
    # Dans un job, une zone ne précède jamais une zone amont.
    order = ["landing", "bronze", "silver", "gold"]
    for name, job in load_jobs().items():
        zones = [order.index(pipeline.split(".", 1)[0]) for pipeline in job.pipelines]
        assert zones == sorted(zones), f"job {name} : zones dans le désordre"


def test_pipeline_table_keys_exist():
    tables = load_tables()
    for name, pipeline in PIPELINES.items():
        zone = name.split(".", 1)[0]
        key = getattr(pipeline, "table_key", None)
        if zone != "landing" and key is not None:
            assert key in getattr(tables, zone), f"{name} : table {zone}.{key} absente de tables.yaml"


def test_landing_keys_of_pipelines_exist():
    landing = load_landing()
    declared = {key for _, key, _ in landing.items()}
    for name, pipeline in PIPELINES.items():
        key = getattr(pipeline, "landing_key", None)
        if key is not None:
            assert key in declared, f"{name} : jeu {key} absent de landing.yaml"


def test_job_without_pipeline_is_rejected():
    with pytest.raises(ValidationError):
        JobsModel.model_validate({"vide": {"description": "x", "pipelines": []}})
