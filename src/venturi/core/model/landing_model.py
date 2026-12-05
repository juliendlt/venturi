from typing import Literal

from pydantic import BaseModel, ConfigDict


class ExtractModel(BaseModel):
    """Extraction d'une source externe vers la landing, par un adaptateur (ADR 0013)."""

    model_config = ConfigDict(extra="forbid")

    adapter: Literal["http"]
    url: str
    # Paramètres fixes de la requête ; un pipeline peut en ajouter (coordonnées…).
    params: dict[str, str] = {}
    file_extension: str
    # Fichiers plus anciens supprimés par le pipeline landing ; None : tout garder.
    retention_days: int | None = None


class LandingModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_path: str
    # Libellé de la source affiché dans l'application et dans les erreurs.
    label: str
    # Nom court du bandeau d'attribution de la carte (US-05).
    attribution: str
    license: str
    source_url: str
    # Au-delà de ce délai sans donnée nouvelle, la source est signalée en retard.
    freshness_minutes: int | None = None
    # Colonne datée de la table gold qui porte la donnée la plus récente de la source
    # (`<clé gold>.<colonne>`) : la fraîcheur se juge sur la donnée, pas sur l'extraction.
    freshness_column: str | None = None
    # Absent : fichier versionné dans data/raw, sans extraction automatique.
    extract: ExtractModel | None = None


class LandingsModel(BaseModel):
    """Jeux de données de la landing, par source. Une source inconnue lève une erreur."""

    model_config = ConfigDict(extra="forbid")

    oreol: dict[str, LandingModel] = {}
    odre: dict[str, LandingModel] = {}
    open_meteo: dict[str, LandingModel] = {}
    geo: dict[str, LandingModel] = {}

    def items(self) -> list[tuple[str, str, LandingModel]]:
        """(source, clé, jeu de données) pour toutes les sources déclarées."""
        return [
            (source, key, landing)
            for source in type(self).model_fields
            for key, landing in getattr(self, source).items()
        ]
