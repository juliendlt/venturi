"""Carte interactive et supervision : `venturi-map` (ADR 0011, complété par 0013 et 0014).

Le serveur lit les tables gold par un `TableReader` (sans Spark) et la supervision
par un `RunStore`, fournis par le runner de la plateforme (`--env`, ADR 0017). Un jeu de
données est recalculé seulement quand la version d'une de ses tables change : la
carte suit les jobs du planificateur sans redémarrage.
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import threading
import time
import webbrowser
from collections.abc import Callable
from datetime import UTC, date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ..config import load_jobs, load_landing, load_tables
from ..core.model.table_model import TableModel
from ..runners import RUNNERS, Runner, add_env_argument
from . import datasets
from .monitoring import MonitoringService

STATIC_DIR = Path(__file__).parent / "static"
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}

logger = logging.getLogger("venturi.app")

# Runs affichés dans l'historique d'un pipeline (onglet Supervision).
PIPELINE_HISTORY = 10


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"type non sérialisable : {type(value).__name__}")


def to_json(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=_json_default).encode("utf-8")


class DatasetCache:
    """JSON compressé d'un jeu de données, recalculé quand ses tables changent de version."""

    def __init__(self, reader, tables: list[TableModel], build: Callable[[], Any], refresh_seconds: int):
        self.reader = reader
        self.tables = tables
        self.build = build
        self.refresh_seconds = refresh_seconds
        self._lock = threading.Lock()
        self._checked_at = 0.0
        self._versions: tuple | None = None
        self._body = b""

    def get(self) -> bytes:
        """Corps gzip à servir. Si le recalcul échoue, sert le précédent ; sans précédent, lève."""
        with self._lock:
            if time.monotonic() - self._checked_at >= self.refresh_seconds:
                try:
                    versions = tuple(getattr(self.reader.info(table), "version", None) for table in self.tables)
                    if versions != self._versions:
                        started = time.monotonic()
                        self._body = gzip.compress(to_json(self.build()))
                        self._versions = versions
                        logger.info("Jeu de données recalculé (versions %s) en %.2f s", versions, time.monotonic() - started)
                    # Mis à jour seulement après un succès : un échec est retenté à la requête suivante.
                    self._checked_at = time.monotonic()
                except Exception:
                    if not self._body:
                        raise
                    logger.exception("Recalcul en échec : les données précédentes restent servies")
            return self._body


class LandedFileDataset:
    """Dernier fichier d'un jeu de la landing servi tel quel (contours des régions).

    Relu seulement quand un fichier plus récent apparaît ; sans fichier, `empty`.
    """

    def __init__(self, landing_store, file_path: str, empty: Any):
        self.landing_store = landing_store
        self.file_path = file_path
        self._empty = gzip.compress(to_json(empty))
        self._path: str | None = None
        self._body = self._empty

    def get(self) -> bytes:
        files = self.landing_store.list_files(self.file_path)
        if not files:
            return self._empty
        if files[0].path != self._path:
            self._body = gzip.compress(self.landing_store.read(files[0].path))
            self._path = files[0].path
        return self._body


class StaticDataset:
    """Contenu calculé une fois au démarrage (métadonnées de la config)."""

    def __init__(self, payload: Any):
        self._body = gzip.compress(to_json(payload))

    def get(self) -> bytes:
        return self._body


def build_routes(runner: Runner, refresh_seconds: int) -> tuple[dict[str, DatasetCache], MonitoringService]:
    # Tables brutes de `tables.yaml` : le lecteur les résout sous sa propre racine.
    tables = load_tables()
    landing = load_landing()
    reader = runner.table_reader
    landing_store = runner.landing_store
    monitoring = MonitoringService(
        store=runner.run_store,
        reader=reader,
        landing_store=landing_store,
        tables=tables,
        landing=landing,
        jobs_loader=load_jobs,
    )

    def cache(keys: list[str], build: Callable[[], Any]) -> DatasetCache:
        return DatasetCache(reader, [tables.gold[key] for key in keys], build, refresh_seconds)

    gold = tables.gold
    routes = {
        "/api/regions.json": cache(["wind_turbine_region"], lambda: datasets.regions(reader, gold["wind_turbine_region"])),
        "/api/departments.json": cache(["wind_turbine_department"], lambda: datasets.departments(reader, gold["wind_turbine_department"])),
        "/api/farms.json": cache(["wind_farm"], lambda: datasets.farms(reader, gold["wind_farm"])),
        "/api/turbines.json": cache(["wind_turbine"], lambda: datasets.turbines(reader, gold["wind_turbine"])),
        "/api/energy.json": cache(["regional_energy"], lambda: datasets.regional_energy(reader, gold["regional_energy"])),
        "/api/weather.json": cache(["department_weather"], lambda: datasets.department_weather(reader, gold["department_weather"])),
        "/api/geo/regions.json": LandedFileDataset(
            landing_store, landing.geo["region_boundary"].file_path, {"type": "FeatureCollection", "features": []}
        ),
        "/api/geo/departments.json": LandedFileDataset(
            landing_store, landing.geo["department_boundary"].file_path, {"type": "FeatureCollection", "features": []}
        ),
        # Source, licence et lien de chaque jeu, pour l'attribution affichée (US-05).
        "/api/sources.json": StaticDataset({
            f"{source}.{key}": {"label": item.label, "attribution": item.attribution, "license": item.license, "url": item.source_url}
            for source, key, item in landing.items()
        }),
    }
    return routes, monitoring


def build_handler(routes: dict[str, DatasetCache], monitoring: MonitoringService) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlsplit(self.path)
            path, query = url.path, parse_qs(url.query)
            try:
                if path == "/":
                    self._static("index.html")
                elif path.startswith("/static/"):
                    self._static(path.removeprefix("/static/"))
                elif path in routes:
                    self._send(routes[path].get(), "application/json; charset=utf-8", compressed=True)
                elif path == "/api/health":
                    self._json({"status": "ok", "time": datetime.now(UTC)})
                elif path == "/api/meta.json":
                    self._json({"mode": "live", "generated_at": datetime.now(UTC)})
                elif path == "/api/monitoring/overview.json":
                    self._json(monitoring.overview())
                elif path == "/api/monitoring/runs.json":
                    try:
                        limit = max(1, min(int(query.get("limit", ["50"])[0]), 500))
                    except ValueError:
                        self.send_error(HTTPStatus.BAD_REQUEST, "limit doit être un entier")
                        return
                    self._json(monitoring.runs(limit, query.get("pipeline", [None])[0]))
                elif path.startswith("/api/monitoring/pipelines/") and path.endswith(".json"):
                    self._json(monitoring.runs(PIPELINE_HISTORY, path.removeprefix("/api/monitoring/pipelines/").removesuffix(".json")))
                elif path.startswith("/api/monitoring/runs/") and path.endswith(".json"):
                    detail = monitoring.run_detail(path.removeprefix("/api/monitoring/runs/").removesuffix(".json"))
                    self._json(detail) if detail else self.send_error(HTTPStatus.NOT_FOUND)
                elif path == "/api/monitoring/freshness.json":
                    self._json(monitoring.freshness())
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
            except Exception:
                logger.exception("Erreur sur %s", path)
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)

        def _static(self, name: str) -> None:
            file = (STATIC_DIR / name).resolve()
            # Seuls les fichiers du dossier static, aux extensions connues, sont servis.
            if file.parent != STATIC_DIR.resolve() or file.suffix not in CONTENT_TYPES or not file.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._send(gzip.compress(file.read_bytes()), CONTENT_TYPES[file.suffix], compressed=True)

        def _json(self, payload: Any) -> None:
            self._send(gzip.compress(to_json(payload)), "application/json; charset=utf-8", compressed=True)

        def _send(self, body: bytes, content_type: str, compressed: bool) -> None:
            # Les corps sont gardés compressés ; un client sans gzip (sonde, curl) les reçoit décompressés.
            if compressed and "gzip" not in self.headers.get("Accept-Encoding", ""):
                body, compressed = gzip.decompress(body), False
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            if compressed:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            logger.debug(format, *args)

    return Handler


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="venturi-map", description="Carte interactive et supervision VENTURI.")
    add_env_argument(parser)
    parser.add_argument("--host", help="adresse d'écoute (défaut : celle du runner)")
    parser.add_argument("--port", type=int, help="port (défaut : celui du runner)")
    parser.add_argument("--no-browser", action="store_true", help="n'ouvre pas le navigateur")
    args = parser.parse_args(argv)

    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    runner = RUNNERS[args.env]("venturi-map")
    host, port = args.host or runner.server_host, args.port or runner.server_port
    # Lecture seule : sur une plateforme sans disque durable, la carte part d'une copie
    # de la supervision, jamais renvoyée.
    with runner.monitoring_session(push=False):
        routes, monitoring = build_routes(runner, runner.refresh_seconds)
        server = ThreadingHTTPServer((host, port), build_handler(routes, monitoring))
        url = f"http://{'127.0.0.1' if host == '0.0.0.0' else host}:{port}/"
        logger.info("Carte disponible sur %s (Ctrl+C pour arrêter)", url)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            logger.info("Arrêt")
        finally:
            server.server_close()


if __name__ == "__main__":
    main()
