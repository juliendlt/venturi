"""Contenu de l'onglet Supervision, calculé à partir de la table des runs.

Fonctions pures : elles reçoivent les lignes déjà lues et l'heure de référence.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ..sources.source import Source

# Runs affichés dans l'historique de chaque étape.
HISTORY = 10


def _duration(run: dict[str, Any]) -> float | None:
    if run["started_at"] is None or run["ended_at"] is None:
        return None
    return round((run["ended_at"] - run["started_at"]).total_seconds(), 1)


def _with_duration(run: dict[str, Any]) -> dict[str, Any]:
    return {**run, "duration_s": _duration(run)}


def summary(runs: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Indicateurs des dernières 24 heures. `runs` : du plus récent au plus ancien."""
    recent = [run for run in runs if run["started_at"] >= now - timedelta(hours=24)]
    finished = [run for run in recent if run["status"] in ("success", "failed")]
    failed = [run for run in recent if run["status"] == "failed"]
    successes = [run["ended_at"] for run in runs if run["status"] == "success"]
    return {
        "runs_24h": len(recent),
        "failed_24h": len(failed),
        "success_rate_24h": round(100 * (len(finished) - len(failed)) / len(finished), 1) if finished else None,
        "rows_24h": sum(run["rows"] or 0 for run in recent),
        "last_success_at": max(successes) if successes else None,
    }


def steps(runs: list[dict[str, Any]], step_names: list[str]) -> list[dict[str, Any]]:
    """Chaque étape, dans l'ordre des jobs, avec ses derniers runs."""
    by_step: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        by_step.setdefault(run["step"], []).append(run)
    result = []
    for name in step_names:
        source, layer, table = name.split(".")
        history = [_with_duration(run) for run in by_step.get(name, [])[:HISTORY]]
        result.append({"name": name, "source": source, "layer": layer, "table": table, "history": history})
    return result


def freshness(source: Source, data_at: datetime | None, now: datetime) -> dict[str, Any]:
    """État d'une source : en retard si sa donnée la plus récente dépasse le seuil."""
    automatic = source.freshness_minutes is not None
    late = automatic and (data_at is None or now - data_at > timedelta(minutes=source.freshness_minutes))
    return {
        "key": source.key,
        "label": source.label,
        "license": source.license,
        "url": source.url,
        "automatic": automatic,
        "freshness_minutes": source.freshness_minutes,
        "data_at": data_at,
        "late": late,
    }


def build(
    runs: list[dict[str, Any]],
    step_names: list[str],
    sources: list[dict[str, Any]],
    tables: list[dict[str, Any]],
    now: datetime,
) -> dict[str, Any]:
    last_execution = runs[0]["execution_id"] if runs else None
    return {
        "generated_at": now,
        "last_log_url": runs[0]["log_url"] if runs else None,
        "summary": summary(runs, now),
        "steps": steps(runs, step_names),
        "errors_24h": [
            _with_duration(run) for run in runs
            if run["status"] == "failed" and run["started_at"] >= now - timedelta(hours=24)
        ],
        "last_execution": [_with_duration(run) for run in runs if run["execution_id"] == last_execution],
        "sources": sources,
        "tables": tables,
    }
