from __future__ import annotations

from pathlib import Path

from ...core.context import Context
from ..base import Pipeline


class LandingVersionedFiles(Pipeline):
    """Dépose dans la landing les fichiers versionnés dans le dépôt (data/raw).

    Les jeux sans bloc `extract` de `landing.yaml` (registre OREOL, contours) sont
    versionnés avec le code. Sur une landing distante (S3, ADR 0016), ce pipeline les
    y copie : le bronze et l'application les lisent ensuite comme les autres. Sur la
    landing locale, ils y sont déjà : rien à faire.
    """

    name = "landing.versioned_files"
    description = "Dépôt des fichiers versionnés (OREOL, contours) dans la landing"

    def run(self, context: Context) -> None:
        for source, key, landing in context.landing.items():
            if landing.extract is not None:
                continue
            folder = context.project_root / landing.file_path
            if Path(context.landing_store.resolve(landing.file_path)) == folder:
                context.logger.info("%s : déjà dans la landing locale", landing.label)
                continue

            landed = {Path(file.path.replace("\\", "/")).name: file.size_bytes for file in context.landing_store.list_files(landing.file_path)}
            for file in sorted(folder.iterdir()):
                if not file.is_file() or file.name.startswith("."):
                    continue
                content = file.read_bytes()
                # Un fichier déjà déposé à l'identique n'est pas recopié.
                if landed.get(file.name) == len(content):
                    continue
                target = context.landing_store.put(landing.file_path, file.name, content)
                context.logger.info("%s.%s : %s déposé (%d octets)", source, key, file.name, len(content))
                context.run.output(target.path, None)
