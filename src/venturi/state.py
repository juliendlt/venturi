"""Copie de la base de supervision sur le stockage objet : `venturi-state pull|push`.

En CI (ADR 0016), chaque exécution démarre sur une machine vierge : la base SQLite
est récupérée avant les jobs (`pull`) et renvoyée après (`push`), pour garder
l'historique des runs, les logs et la date du dernier lancement de chaque job.
Sans `monitoring.backup: s3`, les deux commandes ne font rien.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import tempfile
from pathlib import Path

from .bootstrap import build_s3_client
from .config import PROJECT_ROOT, load_platform

logger = logging.getLogger("venturi.state")


def _key(prefix: str, path: str) -> str:
    return f"{prefix.strip('/')}/{path.strip('/')}"


def pull(client, bucket: str, key: str, target: Path) -> bool:
    """Télécharge la base ; retourne False si elle n'existe pas encore (premier run)."""
    from botocore.exceptions import ClientError

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        client.download_file(bucket, key, str(target))
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey"):
            return False
        raise
    return True


def push(client, bucket: str, key: str, source: Path) -> bool:
    """Envoie une copie cohérente de la base (API de sauvegarde SQLite, journal WAL compris)."""
    if not source.exists():
        return False
    with tempfile.TemporaryDirectory() as folder:
        snapshot = Path(folder) / source.name
        live, copy = sqlite3.connect(source), sqlite3.connect(snapshot)
        try:
            live.backup(copy)
        finally:
            live.close()
            copy.close()
        client.upload_file(str(snapshot), bucket, key)
    return True


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="venturi-state", description="Copie la base de supervision sur le stockage objet.")
    parser.add_argument("action", choices=["pull", "push"])
    args = parser.parse_args(argv)
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(name)s - %(message)s")

    platform = load_platform()
    if platform.monitoring.backup != "s3":
        logger.info("monitoring.backup vaut %s : rien à copier", platform.monitoring.backup)
        return
    s3 = platform.storage.s3
    key = _key(s3.prefix, platform.monitoring.path)
    database = PROJECT_ROOT / platform.monitoring.path
    client = build_s3_client(platform)
    if args.action == "pull":
        found = pull(client, s3.bucket, key, database)
        logger.info("Supervision %s", "récupérée" if found else "absente du stockage : nouvelle base")
    else:
        sent = push(client, s3.bucket, key, database)
        logger.info("Supervision %s", "envoyée" if sent else "absente : rien à envoyer")


if __name__ == "__main__":
    main()
