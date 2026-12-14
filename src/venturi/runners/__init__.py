"""Runners : un par plateforme d'exécution, choisi par l'argument `--env` (ADR 0017).

Les pipelines n'importent jamais ce paquet : ils ne connaissent que le `Context` et
les interfaces (`landing.base`, `source.base`…).
"""

from __future__ import annotations

import argparse

from .base import Runner
from .github import GithubRunner
from .local import LocalRunner

RUNNERS: dict[str, type[Runner]] = {"local": LocalRunner, "github": GithubRunner}


def add_env_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--env", choices=sorted(RUNNERS), default="local", help="plateforme d'exécution (défaut : local)")
