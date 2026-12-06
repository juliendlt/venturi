"""Emplacement des tables Delta, sur le disque local ou sur un stockage objet S3 (ADR 0016).

`tables.yaml` ne donne qu'un chemin relatif (`table_path`) ; la racine vient de
`config/platform.yaml` (`storage.lake`). Seuls `write_table` et `read_table` s'en
servent, conformément à l'ADR 0008 : la config des tables ne connaît pas
l'environnement.
"""

from __future__ import annotations

from functools import cache
from typing import TYPE_CHECKING

from ..config import PROJECT_ROOT, load_platform

if TYPE_CHECKING:
    from .model.platform_model import StorageModel
    from .model.table_model import TableModel


@cache
def storage() -> StorageModel:
    """Réglages de stockage de la plateforme, lus une fois par processus."""
    return load_platform().storage


def spark_table_path(table: TableModel) -> str:
    """Emplacement de la table pour Spark : chemin local, ou URI `s3a://`."""
    settings = storage()
    if settings.lake == "s3":
        return f"s3a://{settings.s3.bucket}/{settings.s3.prefix}/{table.table_path}"
    return str(PROJECT_ROOT / table.table_path)
