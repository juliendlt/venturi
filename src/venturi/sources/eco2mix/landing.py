"""Extraction d'eco2mix régional : les dernières heures, en CSV, vers la landing."""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta

from ...core.context import Context
from ...core.http_client import http_get
from ...core.settings import CONFIG
from . import LANDING_FOLDER, SOURCE

logger = logging.getLogger(__name__)

# Réglés dans config/venturi.toml.
# ECO2MIX_LOOKBACK_HOURS élargit la fenêtre le temps d'une exécution, pour recharger
# l'historique (lancement manuel du workflow).
LOOKBACK_HOURS = int(os.environ.get("ECO2MIX_LOOKBACK_HOURS") or CONFIG["sources"]["eco2mix"]["lookback_hours"])
# Fichiers plus anciens supprimés à chaque extraction.
RETENTION_DAYS = CONFIG["sources"]["eco2mix"]["retention_days"]

URL = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-regional-tr/exports/csv"
PARAMS = {
    # L'ordre des colonnes est celui du schéma bronze (`bronze.SCHEMA`).
    "select": "code_insee_region,libelle_region,nature,date_heure,consommation,eolien,solaire,"
    "nucleaire,hydraulique,thermique,bioenergies,tco_eolien,tch_eolien",
    "where": f"date_heure >= now(hours=-{LOOKBACK_HOURS}) and eolien is not null",
    "order_by": "date_heure",
    "delimiter": ";",
}


def count_csv_rows(content: bytes) -> int:
    """Lignes de données d'un CSV (en-tête et lignes vides exclues)."""
    lines = [line for line in content.decode("utf-8-sig").splitlines() if line.strip()]
    return max(len(lines) - 1, 0)


def regional_energy(ctx: Context) -> int:
    """Dépose l'extraction du jour ; une réponse vide ne dépose rien (US-11) : le bronze
    relit alors les fichiers précédents."""
    now = datetime.now(UTC)
    content = http_get(URL, PARAMS, SOURCE.label)
    rows = count_csv_rows(content)
    if rows == 0:
        logger.warning("%s : réponse vide, aucun fichier déposé ; les données précédentes restent en place", SOURCE.label)
    else:
        path = ctx.landing.save(LANDING_FOLDER, content, "csv", now)
        logger.info("%d lignes déposées dans %s", rows, path)
    purged = ctx.landing.purge(LANDING_FOLDER, now - timedelta(days=RETENTION_DAYS))
    logger.info("%d fichier(s) de plus de %d jours supprimé(s)", purged, RETENTION_DAYS)
    return rows
