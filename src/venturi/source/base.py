"""Interface d'extraction : récupérer le contenu brut d'une source externe."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping


class SourceUnavailableError(Exception):
    """La source n'a pas répondu correctement. Le message est lisible tel quel."""


class SourceClient(ABC):
    @abstractmethod
    def fetch(self, url: str, params: Mapping[str, str], label: str) -> bytes:
        """Retourne le contenu brut. `label` nomme la source dans les erreurs.

        Lève `SourceUnavailableError` si la source est injoignable ou répond en erreur.
        """
        ...
