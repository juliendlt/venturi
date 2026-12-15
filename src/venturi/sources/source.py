"""Description d'une source : attribution affichée sur la carte et seuil de fraîcheur."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    key: str
    # Libellé affiché dans la supervision et les fiches de la carte.
    label: str
    # Nom court du bandeau d'attribution de la carte (US-05).
    attribution: str
    license: str
    url: str
    # Table gold et colonne datée qui portent la donnée la plus récente de la source :
    # au-delà de `freshness_minutes`, la source est signalée en retard. None : fichier
    # versionné dans le dépôt, mis à jour à la main.
    freshness_table: str | None = None
    freshness_column: str | None = None
    freshness_minutes: int | None = None
