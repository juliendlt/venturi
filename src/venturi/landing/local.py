"""Landing sur le disque local de la VM, sous la racine du projet."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from .base import LandedFile, LandingStore


class LocalLandingStore(LandingStore):
    def __init__(self, project_root: Path):
        self.project_root = project_root

    def resolve(self, file_path: str) -> str:
        # Un chemin absolu (montage, volume) reste tel quel.
        return str(self.project_root / file_path)

    def save(self, file_path: str, content: bytes, extension: str, landed_at: datetime) -> LandedFile:
        return self.put(file_path, f"{landed_at.astimezone(UTC):%Y%m%dT%H%M%SZ}.{extension}", content)

    def put(self, file_path: str, name: str, content: bytes) -> LandedFile:
        folder = Path(self.resolve(file_path))
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        # Écriture dans un fichier temporaire puis renommage : Spark ne lit jamais
        # un fichier à moitié écrit.
        partial = target.with_name(f".{target.name}.partial")
        partial.write_bytes(content)
        partial.replace(target)
        return self._landed(target)

    def read(self, path: str) -> bytes:
        return Path(path).read_bytes()

    def list_files(self, file_path: str) -> list[LandedFile]:
        folder = Path(self.resolve(file_path))
        if not folder.is_dir():
            return []
        files = [self._landed(path) for path in folder.iterdir() if path.is_file() and not path.name.startswith(".")]
        return sorted(files, key=lambda file: file.modified_at, reverse=True)

    def purge(self, file_path: str, before: datetime) -> int:
        removed = 0
        for file in self.list_files(file_path):
            if file.modified_at < before:
                Path(file.path).unlink()
                removed += 1
        return removed

    @staticmethod
    def _landed(path: Path) -> LandedFile:
        stat = path.stat()
        return LandedFile(str(path), stat.st_size, datetime.fromtimestamp(stat.st_mtime, UTC))
