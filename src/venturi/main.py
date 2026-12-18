"""Commande `venturi` : lancer des jobs, ou exporter la carte en site statique.

    venturi run [job …] [--env local|github]       sans job : tous, dans l'ordre de JOBS
                [--force]                          écrire sur S3 hors de GitHub Actions
    venturi export [dossier] [--env local|github]  sans dossier : _site
"""

from __future__ import annotations

import argparse
import logging
import sys
import uuid

from .core.context import EXECUTION_CONTEXTS, ExecutionContext
from .core.monitoring.runs import save_runs
from .jobs import JOBS, StepRun, run_job

logger = logging.getLogger("venturi")


def run(jobs: list[str], execution: ExecutionContext) -> bool:
    """Lance les jobs dans l'ordre et enregistre leurs étapes ; True si tout a réussi."""
    ctx = execution.configure(app_name=f"venturi-{'-'.join(jobs)}")
    execution_id = uuid.uuid4().hex[:12]
    runs: list[StepRun] = []
    try:
        for job in jobs:
            logger.info("Début du job %s", job)
            run_job(job, ctx, execution_id, runs)
    finally:
        # Même après une interruption, les étapes déjà terminées sont enregistrées.
        try:
            save_runs(runs, execution.get_storage())
        finally:
            ctx.stop()
    failed = [run.step for run in runs if run.status == "failed"]
    if failed:
        logger.error("Étapes en échec : %s", ", ".join(failed))
    return not failed


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--env", choices=sorted(EXECUTION_CONTEXTS), default="local", help="emplacement des données (défaut : local)")

    parser = argparse.ArgumentParser(prog="venturi", description="Données VENTURI : jobs et carte.")
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", parents=[common], help="lance des jobs (tous si aucun n'est donné)")
    run_parser.add_argument("jobs", nargs="*", metavar="job", help=f"parmi {', '.join(JOBS)}")
    run_parser.add_argument("--force", action="store_true", help="écrit sur S3 hors de GitHub Actions (aucun workflow ne doit tourner)")

    export_parser = commands.add_parser("export", parents=[common], help="écrit la carte et la supervision en site statique")
    export_parser.add_argument("out", nargs="?", default="_site", help="dossier de sortie, vidé puis réécrit (défaut : _site)")

    args = parser.parse_args(argv)
    unknown = [job for job in getattr(args, "jobs", []) if job not in JOBS]
    if unknown:
        run_parser.error(f"job inconnu : {', '.join(unknown)} (parmi {', '.join(JOBS)})")
    return args


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    execution = EXECUTION_CONTEXTS[args.env]()
    if args.command == "run":
        if not execution.may_write(args.force):
            sys.exit(
                f"L'environnement {execution.name} est écrit par GitHub Actions, un seul écrivain à la fois : "
                "deux exécutions simultanées peuvent corrompre une table. Lancer le workflow, ou ajouter --force "
                "après avoir vérifié qu'aucun workflow ne tourne."
            )
        jobs = args.jobs or list(JOBS)
        if not run(jobs, execution):
            sys.exit(1)
    else:
        from pathlib import Path

        from .site.export import export

        export(Path(args.out).resolve(), execution)


if __name__ == "__main__":
    main()
