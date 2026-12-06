"""Client du stockage objet compatible S3 (AWS S3, Backblaze B2…), partagé par les
adaptateurs S3 (ADR 0016).

Les clés d'accès viennent des variables d'environnement AWS_ACCESS_KEY_ID et
AWS_SECRET_ACCESS_KEY, jamais de la config.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..core.model.platform_model import S3Model


def s3_client(settings: S3Model) -> Any:
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=settings.endpoint,
        region_name=settings.region,
        # Les sommes de contrôle ajoutées par défaut depuis boto3 1.36 ne sont pas
        # acceptées par tous les stockages compatibles S3 : seulement quand l'API l'exige.
        config=Config(request_checksum_calculation="when_required", response_checksum_validation="when_required"),
    )


def deltalake_options(settings: S3Model) -> dict[str, str]:
    """Options de stockage de la bibliothèque `deltalake` (delta-rs) pour ce bucket."""
    options = {"AWS_REGION": settings.region}
    if settings.endpoint:
        options["AWS_ENDPOINT_URL"] = settings.endpoint
        options["AWS_VIRTUAL_HOSTED_STYLE_REQUEST"] = "false"
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        if os.environ.get(name):
            options[name] = os.environ[name]
    return options


def split_uri(uri: str) -> tuple[str, str]:
    """`s3a://bucket/clé` ou `s3://bucket/clé` → (bucket, clé)."""
    bucket, _, key = uri.split("://", 1)[1].partition("/")
    return bucket, key
