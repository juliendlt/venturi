from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ...core.context import Context
from ..base import Pipeline


def count_csv_rows(content: bytes) -> int:
    """Lignes de données d'un CSV (en-tête et lignes vides exclues)."""
    lines = [line for line in content.decode("utf-8-sig").splitlines() if line.strip()]
    return max(len(lines) - 1, 0)


class LandingEco2mixRegional(Pipeline):
    name = "landing.eco2mix_regional"
    description = "Extraction RTE eco2mix régional temps réel (ODRÉ) vers la landing"

    landing_key = "eco2mix_regional"

    def run(self, context: Context) -> None:
        landing = context.landing.odre[self.landing_key]
        extract = landing.extract
        now = datetime.now(UTC)

        context.logger.info("Extraction de %s", landing.label)
        content = context.source_client.fetch(extract.url, extract.params, landing.label)
        rows = count_csv_rows(content)

        if rows == 0:
            # Une réponse vide ne remplace pas les données précédentes (US-11) :
            # aucun fichier n'est déposé, le bronze relira les fichiers existants.
            context.logger.warning("%s : réponse vide, aucun fichier déposé ; les données précédentes restent en place", landing.label)
            context.run.output(landing.file_path, 0)
        else:
            landed = context.landing_store.save(landing.file_path, content, extract.file_extension, now)
            context.logger.info("%d lignes déposées dans %s", rows, landed.path)
            context.run.output(landed.path, rows)

        if extract.retention_days is not None:
            purged = context.landing_store.purge(landing.file_path, now - timedelta(days=extract.retention_days))
            context.logger.info("%d fichier(s) de plus de %d jours supprimé(s)", purged, extract.retention_days)
