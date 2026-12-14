"""Interface de la landing : dépôt des fichiers bruts extraits, avant le bronze."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class LandedFile:
    path: str
    size_bytes: int
    modified_at: datetime


class LandingStore(ABC):
    @abstractmethod
    def save(self, file_path: str, content: bytes, extension: str, landed_at: datetime) -> LandedFile:
        """Dépose `content` dans le dossier `file_path` de `landing.yaml`, sous un nom horodaté."""
        ...

    @abstractmethod
    def put(self, file_path: str, name: str, content: bytes) -> LandedFile:
        """Dépose `content` dans le dossier `file_path` sous le nom `name` (fichiers versionnés)."""
        ...

    @abstractmethod
    def list_files(self, file_path: str) -> list[LandedFile]:
        """Fichiers du dossier, du plus récent au plus ancien."""
        ...

    @abstractmethod
    def purge(self, file_path: str, before: datetime) -> int:
        """Supprime les fichiers déposés avant `before` ; retourne leur nombre."""
        ...

    @abstractmethod
    def read(self, path: str) -> bytes:
        """Contenu d'un fichier listé par `list_files`."""
        ...

    @abstractmethod
    def resolve(self, file_path: str) -> str:
        """Emplacement lisible par Spark ou par l'application."""
        ...
