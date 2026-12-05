"""Point d'entrée : `venturi <pipeline>`, `venturi --job <job>`, `venturi --all` ou `venturi --list`."""

from __future__ import annotations

import argparse
import logging
import sys

from .bootstrap import build_landing_store, build_run_store, build_source_client
from .config import PROJECT_ROOT, load_jobs, load_landing, load_platform, load_tables
from .core.runner import Runtime, run_job, run_pipeline
from .core.spark import SparkProvider
from .pipeline.registry import PIPELINES

logger = logging.getLogger("venturi.main")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    jobs = load_jobs()
    parser = argparse.ArgumentParser(prog="venturi", description="Lance un pipeline ou un job VENTURI.")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("pipeline", nargs="?", choices=sorted(PIPELINES), help="pipeline à lancer")
    target.add_argument("--job", choices=sorted(name for name, _ in jobs.items()), help="job de config/jobs.yaml à lancer")
    target.add_argument("--all", action="store_true", help="lance tous les jobs, dans l'ordre de config/jobs.yaml")
    target.add_argument("--list", action="store_true", help="affiche les pipelines et les jobs disponibles")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    args = parser.parse_args(argv)
    if not (args.list or args.all or args.job or args.pipeline):
        parser.error("indiquer un pipeline, --job, --all, ou --list pour voir ceux disponibles")
    return args


def print_catalog() -> None:
    print("Pipelines :")
    for name, pipeline in sorted(PIPELINES.items()):
        print(f"  {name:<32}{pipeline.description}")
    print("\nJobs (config/jobs.yaml) :")
    for name, job in load_jobs().items():
        every = f"toutes les {job.every_minutes} min" if job.every_minutes else "manuel"
        print(f"  {name:<32}{job.description} ({len(job.pipelines)} pipelines, {every})")


def build_runtime(app_name: str) -> Runtime:
    platform = load_platform()
    return Runtime(
        tables=load_tables(),
        landing=load_landing(),
        project_root=PROJECT_ROOT,
        run_store=build_run_store(platform, PROJECT_ROOT),
        source_client=build_source_client(platform),
        landing_store=build_landing_store(platform, PROJECT_ROOT),
        spark=SparkProvider(app_name),
    )


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.list:
        print_catalog()
        return

    logging.basicConfig(level=args.log_level, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    # Le niveau choisi s'applique à la console ; la supervision garde toujours les logs INFO.
    for handler in logging.getLogger().handlers:
        handler.setLevel(args.log_level)
    jobs = load_jobs()
    if args.pipeline:
        selected = [(None, [args.pipeline])]
    elif args.job:
        selected = [(args.job, jobs[args.job].pipelines)]
    else:
        selected = [(name, job.pipelines) for name, job in jobs.items()]

    unknown = sorted({name for _, names in selected for name in names if name not in PIPELINES})
    if unknown:
        logger.error("config/jobs.yaml cite des pipelines inconnus du registre : %s", ", ".join(unknown))
        sys.exit(2)

    runtime = build_runtime(f"venturi-{args.job or args.pipeline or 'all'}")
    succeeded = True
    try:
        for job, names in selected:
            pipelines = [PIPELINES[name] for name in names]
            if job is None:
                ok = run_pipeline(runtime, pipelines[0])
            else:
                logger.info("Début du job %s (%d pipelines)", job, len(pipelines))
                ok = run_job(runtime, job, pipelines)
                logger.log(logging.INFO if ok else logging.ERROR, "Fin du job %s : %s", job, "succès" if ok else "échec")
            succeeded = succeeded and ok
    finally:
        runtime.spark.stop()
    if not succeeded:
        sys.exit(1)


if __name__ == "__main__":
    main()
