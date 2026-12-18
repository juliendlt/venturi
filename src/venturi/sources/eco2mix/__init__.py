"""RTE eco2mix régional temps réel, publié par ODRÉ : production par filière et par
région, au quart d'heure."""

from ..source import Source

SOURCE = Source(
    key="eco2mix",
    label="RTE eco2mix régional temps réel (ODRÉ)",
    attribution="RTE eco2mix via ODRÉ",
    license="Licence Ouverte Etalab 2.0",
    url="https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-tr/",
    freshness_table="gold.regional_energy",
    freshness_column="measured_at",
    # eco2mix temps réel est publié avec environ 1 h de retard.
    freshness_minutes=180,
)

# Dossier des fichiers extraits, sous la landing.
LANDING_FOLDER = "odre/eco2mix_regional"
