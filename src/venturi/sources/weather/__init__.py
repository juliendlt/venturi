"""Open-Meteo : vent et température au centre de chaque département métropolitain."""

from ..source import Source

SOURCE = Source(
    key="weather",
    label="Open-Meteo – vent au centre des départements",
    attribution="Open-Meteo",
    license="CC BY 4.0",
    url="https://open-meteo.com/",
    freshness_table="gold.department_weather",
    freshness_column="observed_at",
    freshness_minutes=180,
)

# Dossier des fichiers extraits, sous la landing.
LANDING_FOLDER = "open_meteo/department_weather"
