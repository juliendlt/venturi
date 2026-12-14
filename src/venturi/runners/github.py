"""Runner GitHub Actions (ADR 0016) : tables Delta, landing et supervision sur un
stockage objet compatible S3 (Backblaze B2).

Chaque exécution démarre sur une machine vierge : la base SQLite de la supervision
est récupérée au début du processus le plus externe (`pull`) et renvoyée à la fin
(`push`), pour garder l'historique des runs, les logs et la date du dernier
lancement de chaque job. Les clés d'accès viennent des variables d'environnement
AWS_ACCESS_KEY_ID et AWS_SECRET_ACCESS_KEY.
"""

from __future__ import annotations

import logging
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from ..config import PROJECT_ROOT
from ..s3 import S3Settings
from .base import Runner

if TYPE_CHECKING:
    from ..landing.base import LandingStore
    from ..tables.base import TableReader

logger = logging.getLogger("venturi.runners.github")


def _key(prefix: str, path: str) -> str:
    return f"{prefix.strip('/')}/{path.strip('/')}"


def pull_database(client, bucket: str, key: str, target: Path) -> bool:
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


def push_database(client, bucket: str, key: str, source: Path) -> bool:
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


class GithubRunner(Runner):
    name = "github"

    # La carte est exportée en site statique : pas de délai entre deux lectures.
    refresh_seconds = 0
    job_timeout_minutes = 45
    # Le cron de GitHub Actions part souvent avec plusieurs minutes de retard : un job
    # horaire est relancé dès 45 min après le précédent, sinon il sauterait un tour.
    grace_minutes = 15
    s3 = S3Settings(
        bucket="venturi-lake",         # nom du bucket B2 (unique chez Backblaze)
        region="eu-central-003",
        endpoint="https://s3.eu-central-003.backblazeb2.com",
    )

    @cached_property
    def s3_client(self):
        from ..s3 import s3_client

        return s3_client(self.s3)

    @cached_property
    def landing_store(self) -> LandingStore:
        from ..landing.s3 import S3LandingStore

        # Fichiers bruts sous <prefix>/data/raw/.
        return S3LandingStore(self.s3_client, self.s3.bucket, self.s3.prefix)

    @cached_property
    def table_reader(self) -> TableReader:
        from ..s3 import deltalake_options
        from ..tables.deltalake import DeltaLakeTableReader

        return DeltaLakeTableReader(f"s3://{self.s3.bucket}/{self.s3.prefix}", deltalake_options(self.s3))

    def table_location(self, table_path: str) -> str:
        return f"s3a://{self.s3.bucket}/{self.s3.prefix}/{table_path}"

    @contextmanager
    def monitoring_session(self, push: bool = True) -> Iterator[None]:
        """Récupère la base de supervision, puis la renvoie même après un échec.
        `push=False` pour un processus qui ne fait que lire (export, carte)."""
        key = _key(self.s3.prefix, self.monitoring_path)
        database = PROJECT_ROOT / self.monitoring_path
        found = pull_database(self.s3_client, self.s3.bucket, key, database)
        logger.info("Supervision %s", "récupérée" if found else "absente du stockage : nouvelle base")
        try:
            yield
        finally:
            if push:
                sent = push_database(self.s3_client, self.s3.bucket, key, database)
                logger.info("Supervision %s", "envoyée" if sent else "absente : rien à envoyer")
