"""Emplacements fixes du projet : sa racine, ses fichiers de config, ses fichiers bruts
versionnés. Ce qui dépend de l'environnement (local ou S3) est dans `core/context/`."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
CONFIG_DIR = PROJECT_ROOT / "config"
# Fichiers bruts versionnés avec le code (registre OREOL, contours) : toujours lus
# dans le dépôt, quel que soit l'environnement.
REPO_RAW = PROJECT_ROOT / "data" / "raw"
