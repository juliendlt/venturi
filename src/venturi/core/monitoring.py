"""Supervision : une ligne par étape exécutée, dans un fichier JSON Lines par mois
(`monitoring/runs/2026-12.jsonl`), en local ou sur S3 (ADR 0019).

Écrite et lue sans Spark : une étape qui fait échouer Spark est tout de même
enregistrée. Chaque exécution relit le fichier du mois, y ajoute ses lignes et le
réécrit ; c'est sûr parce qu'un seul écrivain tourne à la fois. Les logs détaillés
restent dans la sortie de la commande (les logs de GitHub Actions en CI) ; chaque
exécution garde le lien vers la sienne.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .landing import s3_client

if TYPE_CHECKING:
    from ..jobs import StepRun
    from .settings import Settings

RUNS_FOLDER = "monitoring/runs"
# Mois relus pour la supervision, mois en cours compris.
MONTHS_READ = 3


def month_path(year: int, month: int) -> str:
    return f"{RUNS_FOLDER}/{year:04d}-{month:02d}.jsonl"


def recent_month_paths(now: datetime) -> list[str]:
    """Fichiers du mois en cours et des mois précédents, du plus récent au plus ancien."""
    paths = []
    year, month = now.year, now.month
    for _ in range(MONTHS_READ):
        paths.append(month_path(year, month))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return paths


def log_url() -> str | None:
    """Lien vers les logs de l'exécution GitHub Actions en cours ; None hors CI."""
    server, repository, run_id = (os.environ.get(name) for name in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    if not (server and repository and run_id):
        return None
    return f"{server}/{repository}/actions/runs/{run_id}"


def _s3_key(settings: Settings, path: str) -> str:
    return f"{settings.s3.prefix}/data/{path}"


def read_file(settings: Settings, path: str, client: Any = None) -> bytes:
    """Contenu d'un fichier de supervision ; vide s'il n'existe pas encore."""
    if settings.s3 is None:
        file = Path(settings.uri(path))
        return file.read_bytes() if file.exists() else b""
    client = client or s3_client(settings.s3)
    key = _s3_key(settings, path)
    pages = client.get_paginator("list_objects_v2").paginate(Bucket=settings.s3.bucket, Prefix=key)
    if not any(item["Key"] == key for page in pages for item in page.get("Contents", [])):
        return b""
    return client.get_object(Bucket=settings.s3.bucket, Key=key)["Body"].read()


def write_file(settings: Settings, path: str, content: bytes, client: Any = None) -> None:
    if settings.s3 is None:
        file = Path(settings.uri(path))
        file.parent.mkdir(parents=True, exist_ok=True)
        # Fichier temporaire puis renommage : un arrêt en cours d'écriture ne tronque pas l'historique.
        partial = file.with_name(f".{file.name}.partial")
        partial.write_bytes(content)
        partial.replace(file)
        return
    client = client or s3_client(settings.s3)
    client.put_object(Bucket=settings.s3.bucket, Key=_s3_key(settings, path), Body=content)


def to_line(run: StepRun, url: str | None) -> str:
    row = asdict(run) | {"log_url": url}
    row["started_at"] = run.started_at.astimezone(UTC).isoformat()
    row["ended_at"] = run.ended_at.astimezone(UTC).isoformat()
    return json.dumps(row, ensure_ascii=False)


def from_line(line: str) -> dict[str, Any]:
    row = json.loads(line)
    row["started_at"] = datetime.fromisoformat(row["started_at"])
    row["ended_at"] = datetime.fromisoformat(row["ended_at"])
    return row


def save_runs(runs: list[StepRun], settings: Settings, client: Any = None) -> None:
    """Ajoute les étapes d'une exécution au fichier de leur mois (celui de la première étape)."""
    if not runs:
        return
    started = runs[0].started_at.astimezone(UTC)
    path = month_path(started.year, started.month)
    url = log_url()
    lines = "".join(to_line(run, url) + "\n" for run in runs)
    write_file(settings, path, read_file(settings, path, client) + lines.encode("utf-8"), client)


def load_runs(settings: Settings, now: datetime | None = None, client: Any = None) -> list[dict[str, Any]]:
    """Étapes enregistrées sur les derniers mois, de la plus récente à la plus ancienne ;
    [] si rien n'a encore été enregistré."""
    runs = []
    for path in recent_month_paths(now or datetime.now(UTC)):
        content = read_file(settings, path, client).decode("utf-8")
        runs += [from_line(line) for line in content.splitlines() if line.strip()]
    return sorted(runs, key=lambda run: run["started_at"], reverse=True)
