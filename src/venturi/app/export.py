"""Export statique de la carte et de la supervision : `venturi-export <dossier>` (ADR 0016).

Écrit la page, ses fichiers et chaque réponse de l'API dans des fichiers JSON, aux
mêmes chemins relatifs que le serveur `venturi-map` (`api/regions.json`…). Le
dossier se publie tel quel sur un hébergement statique (GitHub Pages). La
supervision est un instantané : historique des derniers runs de chaque pipeline et
détail (logs) de chaque run cité.
"""

from __future__ import annotations

import argparse
import gzip
import logging
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..pipeline.registry import PIPELINES
from ..runners import RUNNERS, Runner, add_env_argument
from .monitoring import MonitoringService
from .server import PIPELINE_HISTORY, STATIC_DIR, build_routes, to_json

logger = logging.getLogger("venturi.export")

# Runs listés dans `api/monitoring/runs.json`, comme la route du serveur par défaut.
RECENT_RUNS = 50


def _write(out: Path, path: str, body: bytes) -> None:
    target = out / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)


def _run_ids(payload: Any) -> set[str]:
    """Identifiants de runs cités dans une réponse, à toute profondeur."""
    if isinstance(payload, dict):
        found = {payload["run_id"]} if isinstance(payload.get("run_id"), str) else set()
        return found.union(*(_run_ids(value) for value in payload.values()))
    if isinstance(payload, list):
        return set().union(*(_run_ids(item) for item in payload))
    return set()


def export_monitoring(out: Path, monitoring: MonitoringService) -> int:
    payloads = {
        "api/monitoring/overview.json": monitoring.overview(),
        "api/monitoring/freshness.json": monitoring.freshness(),
        "api/monitoring/runs.json": monitoring.runs(RECENT_RUNS, None),
    }
    for name in PIPELINES:
        payloads[f"api/monitoring/pipelines/{name}.json"] = monitoring.runs(PIPELINE_HISTORY, name)
    for path, payload in payloads.items():
        _write(out, path, to_json(payload))

    run_ids = _run_ids(list(payloads.values()))
    for run_id in run_ids:
        detail = monitoring.run_detail(run_id)
        if detail is not None:
            _write(out, f"api/monitoring/runs/{run_id}.json", to_json(detail))
    return len(run_ids)


def export(out: Path, runner: Runner) -> None:
    # Le dossier est vidé : on refuse un dossier qui n'est pas un export précédent.
    if out.exists() and any(out.iterdir()) and not (out / "api" / "meta.json").exists():
        raise SystemExit(f"{out} n'est ni vide ni un export VENTURI : choisir un autre dossier")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    # Écrit en premier : il marque le dossier comme un export, même interrompu.
    _write(out, "api/meta.json", to_json({"mode": "static", "generated_at": datetime.now(UTC)}))

    shutil.copy(STATIC_DIR / "index.html", out / "index.html")
    shutil.copytree(STATIC_DIR, out / "static", ignore=shutil.ignore_patterns("index.html"))
    # Les fichiers commençant par « _ » restent servis tels quels par GitHub Pages.
    (out / ".nojekyll").touch()

    routes, monitoring = build_routes(runner, refresh_seconds=0)
    for route, dataset in routes.items():
        _write(out, route.removeprefix("/"), gzip.decompress(dataset.get()))
    runs = export_monitoring(out, monitoring)
    logger.info("Site exporté dans %s : %d jeux de données, %d runs détaillés", out, len(routes), runs)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="venturi-export", description="Exporte la carte et la supervision en site statique.")
    parser.add_argument("out", type=Path, help="dossier de sortie (vidé puis réécrit)")
    add_env_argument(parser)
    args = parser.parse_args(argv)
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    runner = RUNNERS[args.env]("venturi-export")
    # Lecture seule : la supervision est récupérée, jamais renvoyée.
    with runner.monitoring_session(push=False):
        export(args.out.resolve(), runner)


if __name__ == "__main__":
    main()
