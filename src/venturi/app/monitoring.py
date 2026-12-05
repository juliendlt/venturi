"""Données de l'onglet Supervision : runs, logs, fraîcheur des sources et des tables."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from ..pipeline.registry import PIPELINES
from ..ports.monitoring import Run, RunStatus

if TYPE_CHECKING:
    from ..core.model.job_model import JobsModel
    from ..core.model.landing_model import LandingsModel
    from ..core.model.table_model import TablesModel
    from ..ports.landing import LandingStore
    from ..ports.monitoring import RunStore
    from ..ports.tables import TableReader

# Nombre de runs lus pour calculer les indicateurs des dernières 24 heures.
_RECENT_WINDOW = 1000
ZONES = ["landing", "bronze", "silver", "gold"]


def _count_lines(content: bytes) -> int:
    return sum(1 for line in content.decode("utf-8-sig").splitlines() if line.strip())


def run_to_dict(run: Run | None) -> dict[str, Any] | None:
    if run is None:
        return None
    payload = asdict(run)
    payload["status"] = run.status.value
    payload["duration_s"] = run.duration_s
    return payload


class MonitoringService:
    def __init__(
        self,
        store: RunStore,
        reader: TableReader,
        landing_store: LandingStore,
        tables: TablesModel,
        landing: LandingsModel,
        jobs_loader: Callable[[], JobsModel],
    ):
        self.store = store
        self.reader = reader
        self.landing_store = landing_store
        self.tables = tables
        self.landing = landing
        # Les jobs sont relus à chaque appel, comme le fait le planificateur.
        self.jobs_loader = jobs_loader

    def overview(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        jobs = self.jobs_loader()
        latest = self.store.latest_by_pipeline()
        recent = [run for run in self.store.recent_runs(_RECENT_WINDOW) if run.started_at >= now - timedelta(hours=24)]
        finished = [run for run in recent if run.status in (RunStatus.SUCCESS, RunStatus.FAILED)]
        failed = [run for run in recent if run.status == RunStatus.FAILED]
        successes = [run.ended_at for run in latest.values() if run.status == RunStatus.SUCCESS and run.ended_at]

        job_of: dict[str, list[str]] = {}
        job_list = []
        for name, job in jobs.items():
            for pipeline in job.pipelines:
                job_of.setdefault(pipeline, []).append(name)
            last_start = self.store.last_job_start(name)
            job_list.append({
                "name": name,
                "description": job.description,
                "every_minutes": job.every_minutes,
                "pipelines": job.pipelines,
                "last_start": last_start,
                "next_start": last_start + timedelta(minutes=job.every_minutes) if last_start and job.every_minutes else None,
            })

        pipelines = [
            {
                "name": name,
                "zone": name.split(".", 1)[0],
                "description": pipeline.description,
                "jobs": job_of.get(name, []),
                "last_run": run_to_dict(latest.get(name)),
            }
            for name, pipeline in sorted(PIPELINES.items(), key=lambda item: (ZONES.index(item[0].split(".", 1)[0]), item[0]))
        ]
        return {
            "generated_at": now,
            "summary": {
                "runs_24h": len(recent),
                "failed_24h": len(failed),
                "success_rate_24h": round(100 * (len(finished) - len(failed)) / len(finished), 1) if finished else None,
                "running": sum(1 for run in latest.values() if run.status == RunStatus.RUNNING),
                "last_success_at": max(successes) if successes else None,
                "rows_24h": sum(run.rows_written or 0 for run in recent),
            },
            "jobs": job_list,
            "pipelines": pipelines,
            "errors_24h": [run_to_dict(run) for run in failed],
        }

    def runs(self, limit: int, pipeline: str | None) -> list[dict[str, Any]]:
        return [run_to_dict(run) for run in self.store.recent_runs(limit, pipeline)]

    def run_detail(self, run_id: str) -> dict[str, Any] | None:
        run = self.store.run(run_id)
        if run is None:
            return None
        return {
            "run": run_to_dict(run),
            "outputs": [asdict(output) for output in self.store.outputs(run_id)],
            "logs": [asdict(entry) for entry in self.store.logs(run_id)],
        }

    def _latest_data_at(self, freshness_column: str | None) -> datetime | None:
        """Date de la donnée la plus récente, lue dans la colonne gold déclarée."""
        if freshness_column is None:
            return None
        key, column = freshness_column.split(".", 1)
        values = [row[column] for row in self.reader.read(self.tables.gold[key], [column]) if row[column] is not None]
        if not values:
            return None
        latest = max(values)
        return latest if latest.tzinfo else latest.replace(tzinfo=UTC)

    def _file_rows(self, path: str) -> int | None:
        """Lignes de données d'un fichier CSV (en-tête exclu) ou JSON Lines."""
        if path.endswith(".csv"):
            return max(_count_lines(self.landing_store.read(path)) - 1, 0)
        if path.endswith(".jsonl"):
            return _count_lines(self.landing_store.read(path))
        return None

    def freshness(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        sources = []
        for source, key, landing in self.landing.items():
            files = self.landing_store.list_files(landing.file_path)
            latest = files[0] if files else None
            data_at = self._latest_data_at(landing.freshness_column)
            # Une source est en retard si sa donnée la plus récente est trop ancienne :
            # une extraction qui réussit sur une source qui ne publie plus reste « en retard ».
            reference = data_at if landing.freshness_column else (latest.modified_at if latest else None)
            late = landing.freshness_minutes is not None and (
                reference is None or now - reference > timedelta(minutes=landing.freshness_minutes)
            )
            sources.append({
                "source": source,
                "key": key,
                "label": landing.label,
                "license": landing.license,
                "source_url": landing.source_url,
                "automatic": landing.extract is not None,
                "freshness_minutes": landing.freshness_minutes,
                "file_count": len(files),
                "latest_file": latest.path.replace("\\", "/").rsplit("/", 1)[-1] if latest else None,
                "latest_at": latest.modified_at if latest else None,
                "latest_size_bytes": latest.size_bytes if latest else None,
                "latest_rows": self._file_rows(latest.path) if latest else None,
                "data_at": data_at,
                "late": late,
            })

        tables = []
        for zone in ("bronze", "silver", "gold"):
            for key, table in getattr(self.tables, zone).items():
                info = self.reader.info(table)
                tables.append({
                    "zone": zone,
                    "key": key,
                    "name": table.full_table_name,
                    "exists": info is not None,
                    "version": info.version if info else None,
                    "updated_at": info.updated_at if info else None,
                    "rows": info.last_rows if info else None,
                })
        return {"generated_at": now, "sources": sources, "tables": tables}
