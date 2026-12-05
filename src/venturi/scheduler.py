"""Planificateur : `venturi-scheduler`, lance les jobs de config/jobs.yaml à leur fréquence.

Un seul processus, prévu pour tourner en service systemd sur la VM. Il lance chaque
job dû dans un sous-processus `venturi --job <job>`, l'un après l'autre : jamais deux
JVM Spark en même temps, et un job qui plante n'arrête pas le planificateur.

La date du dernier lancement d'un job est lue dans la supervision : après un
redémarrage de la VM, le planificateur reprend là où il en était.
"""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

from .bootstrap import build_run_store
from .config import PROJECT_ROOT, load_jobs, load_platform
from .core.model.job_model import JobsModel
from .ports.monitoring import RunStore

logger = logging.getLogger("venturi.scheduler")


def due_jobs(jobs: JobsModel, store: RunStore, now: datetime, attempts: dict[str, datetime]) -> list[str]:
    """Jobs planifiés dont le dernier lancement date d'au moins `every_minutes`.

    `attempts` garde les lancements de ce processus : un job qui échoue avant
    d'écrire dans la supervision (config invalide) n'est pas relancé en boucle.
    """
    due = []
    for name, job in jobs.items():
        if job.every_minutes is None:
            continue
        starts = [start for start in (store.last_job_start(name), attempts.get(name)) if start is not None]
        if not starts or now - max(starts) >= timedelta(minutes=job.every_minutes):
            due.append(name)
    return due


def launch(job: str) -> int:
    logger.info("Lancement du job %s", job)
    completed = subprocess.run([sys.executable, "-m", "venturi.main", "--job", job], cwd=PROJECT_ROOT)
    logger.info("Job %s terminé (code %d)", job, completed.returncode)
    return completed.returncode


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="venturi-scheduler", description="Lance les jobs VENTURI à leur fréquence.")
    parser.add_argument("--once", action="store_true", help="lance les jobs dus une fois, puis s'arrête")
    args = parser.parse_args(argv)
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s - %(message)s")

    platform = load_platform()
    store = build_run_store(platform, PROJECT_ROOT)
    # Un run resté « en cours » vient d'un processus interrompu (arrêt de la VM).
    stale = store.fail_running(datetime.now(UTC), "Interrompu : processus arrêté avant la fin du run")
    if stale:
        logger.warning("%d run(s) interrompu(s) passé(s) en échec", stale)

    attempts: dict[str, datetime] = {}
    while True:
        # La config est relue à chaque tour : un job ajouté est pris en compte sans redémarrage.
        try:
            jobs = load_jobs()
        except Exception:
            # Une config en cours d'édition ne doit pas arrêter le service.
            logger.exception("config/jobs.yaml invalide : nouvel essai au prochain tour")
            time.sleep(platform.scheduler.poll_seconds)
            continue
        for job in due_jobs(jobs, store, datetime.now(UTC), attempts):
            attempts[job] = datetime.now(UTC)
            launch(job)
        purged = store.purge(datetime.now(UTC) - timedelta(days=platform.monitoring.retention_days))
        if purged:
            logger.info("%d run(s) de plus de %d jours supprimé(s)", purged, platform.monitoring.retention_days)
        if args.once:
            return
        time.sleep(platform.scheduler.poll_seconds)


if __name__ == "__main__":
    main()
