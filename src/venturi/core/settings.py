"""Réglages d'exécution : le fichier `config/venturi.toml`, et où vivent les données,
en local ou sur S3 (ADR 0018).

`CONFIG` est le contenu de `config/venturi.toml`, lu une fois : ce qu'on ajuste sans
toucher au code (environnements, HTTP, fenêtres d'extraction, rétention, fraîcheur).
Une clé absente fait échouer le démarrage.

Les environnements y sont déclarés et choisis par l'argument `--env` de la commande `venturi` :

- `local` : tout sous `data/` dans le projet ;
- `github` : GitHub Actions, données sur Backblaze B2 par son API compatible S3.

Les clés d'accès S3 ne sont jamais ici : variables d'environnement AWS_ACCESS_KEY_ID
et AWS_SECRET_ACCESS_KEY.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = PROJECT_ROOT / "config"
with open(CONFIG_DIR / "venturi.toml", "rb") as _file:
    CONFIG = tomllib.load(_file)
# Fichiers bruts versionnés avec le code (registre OREOL, contours) : toujours lus
# dans le dépôt, quel que soit l'environnement.
REPO_RAW = PROJECT_ROOT / "data" / "raw"


@dataclass(frozen=True)
class S3:
    bucket: str
    region: str
    # Absent pour AWS S3 ; adresse du service pour un stockage compatible.
    endpoint: str | None = None
    # Dossier du projet dans le bucket.
    prefix: str = "venturi"


@dataclass(frozen=True)
class Settings:
    name: str
    s3: S3 | None = None
    # Dossier des données quand `s3` est absent.
    data_dir: Path = PROJECT_ROOT / "data"

    def uri(self, path: str) -> str:
        """Emplacement d'un chemin de données (`silver/regional_energy`, `raw/odre/…`),
        pour `deltalake` et les fichiers : chemin local ou `s3://`."""
        if self.s3 is None:
            return str(self.data_dir / path)
        return f"s3://{self.s3.bucket}/{self.s3.prefix}/data/{path}"

    def spark_uri(self, path: str) -> str:
        """Le même emplacement pour Spark, qui lit S3 par le connecteur `s3a://`."""
        uri = self.uri(path)
        return "s3a://" + uri.removeprefix("s3://") if uri.startswith("s3://") else uri

    def storage_options(self) -> dict[str, str] | None:
        """Options de la bibliothèque `deltalake` pour le stockage S3 ; None en local."""
        if self.s3 is None:
            return None
        options = {
            "AWS_REGION": self.s3.region,
            # Un seul écrivain à la fois (workflow sans exécution concurrente) : pas de
            # verrou externe nécessaire pour écrire une table Delta sur S3.
            "AWS_S3_ALLOW_UNSAFE_RENAME": "true",
        }
        if self.s3.endpoint:
            options["AWS_ENDPOINT_URL"] = self.s3.endpoint
            options["AWS_VIRTUAL_HOSTED_STYLE_REQUEST"] = "false"
        for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
            if os.environ.get(name):
                options[name] = os.environ[name]
        return options


def make_settings(name: str, values: dict[str, str]) -> Settings:
    """Un environnement de `config/venturi.toml` : sur S3 s'il déclare un bucket, sinon local."""
    return Settings(name=name, s3=S3(**values) if "bucket" in values else None)


ENVIRONMENTS = {name: make_settings(name, values) for name, values in CONFIG["environments"].items()}
LOCAL = ENVIRONMENTS["local"]
GITHUB = ENVIRONMENTS["github"]
