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
from .core.model.platform_model import PlatformModel
from .ports.monitoring import RunStore

logger = logging.getLogger("venturi.scheduler")


def due_jobs(
    jobs: JobsModel, store: RunStore, now: datetime, attempts: dict[str, datetime], grace: timedelta = timedelta(0)
) -> list[str]:
    """Jobs planifiés dont le dernier lancement date d'au moins `every_minutes`, moins `grace`.

    `attempts` garde les lancements de ce processus : un job qui échoue avant
    d'écrire dans la supervision (config invalide) n'est pas relancé en boucle.
    `grace` absorbe le retard d'un déclencheur externe (cron de la CI) : sans elle, un
    job horaire lancé à 59 min d'intervalle attendrait le tour suivant.
    """
    due = []
    for name, job in jobs.items():
        if job.every_minutes is None:
            continue
        starts = [start for start in (store.last_job_start(name), attempts.get(name)) if start is not None]
        if not starts or now - max(starts) >= timedelta(minutes=job.every_minutes) - grace:
            due.append(name)
    return due


# Derniers runs de chaque pipeline toujours conservés par la purge (US-07).
KEEP_RUNS_PER_PIPELINE = 10


def launch(job: str, store: RunStore, timeout_minutes: int) -> int:
    """Lance le job dans un sous-processus et attend sa fin, dans la limite du délai."""
    logger.info("Lancement du job %s", job)
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "venturi.main", "--job", job], cwd=PROJECT_ROOT, timeout=timeout_minutes * 60
        )
        code = completed.returncode
        reason = f"Interrompu : le processus du job s'est arrêté (code {code}) avant la fin du run"
    except subprocess.TimeoutExpired:
        code = -1
        reason = f"Interrompu : job arrêté après {timeout_minutes} min (délai dépassé)"
    # Le processus est terminé : un run encore « en cours » ne finira jamais.
    stale = store.fail_running(datetime.now(UTC), reason, job=job)
    logger.log(logging.INFO if code == 0 and not stale else logging.ERROR, "Job %s terminé (code %d)", job, code)
    return code


def tick(store: RunStore, platform: PlatformModel, attempts: dict[str, datetime]) -> None:
    """Un tour du planificateur : lance les jobs dus, puis purge l'historique."""
    # La config est relue à chaque tour : un job ajouté est pris en compte sans redémarrage.
    jobs = load_jobs()
    grace = timedelta(minutes=platform.scheduler.grace_minutes)
    for job in due_jobs(jobs, store, datetime.now(UTC), attempts, grace):
        attempts[job] = datetime.now(UTC)
        launch(job, store, platform.scheduler.job_timeout_minutes)
    purged = store.purge(datetime.now(UTC) - timedelta(days=platform.monitoring.retention_days), KEEP_RUNS_PER_PIPELINE)
    if purged:
        logger.info("%d run(s) de plus de %d jours supprimé(s)", purged, platform.monitoring.retention_days)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="venturi-scheduler", description="Lance les jobs VENTURI à leur fréquence.")
    parser.add_argument("--once", action="store_true", help="lance les jobs dus une fois, puis s'arrête")
    args = parser.parse_args(argv)
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s - %(message)s")

    platform = load_platform()
    store = build_run_store(platform, PROJECT_ROOT)
    # Au démarrage du service, aucun job planifié ne tourne : un run resté « en cours »
    # vient d'un processus interrompu (arrêt de la VM). Ne pas lancer de job à la main
    # pendant le redémarrage du planificateur.
    stale = store.fail_running(datetime.now(UTC), "Interrompu : processus arrêté avant la fin du run")
    if stale:
        logger.warning("%d run(s) interrompu(s) passé(s) en échec", stale)

    attempts: dict[str, datetime] = {}
    while True:
        try:
            tick(store, platform, attempts)
        except Exception:
            # Config en cours d'édition, base verrouillée… : le service continue.
            logger.exception("Tour du planificateur en échec : nouvel essai au prochain tour")
        if args.once:
            return
        time.sleep(platform.scheduler.poll_seconds)


if __name__ == "__main__":
    main()
