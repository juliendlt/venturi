---
name: nouveau-pipeline
description: Écrire une étape silver ou gold VENTURI sur des tables existantes (squelette, règles de transformation, ajout au job). À utiliser pour toute nouvelle table silver, dimension, fait ou agrégat gold.
---

# Écrire une étape silver ou gold

L'étape va dans le module de sa source et de sa couche :
`src/venturi/sources/<source>/silver.py` ou `gold.py` (ADR 0018).

## Squelette

```python
from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.context import Context

if TYPE_CHECKING:
    from pyspark.sql import DataFrame


def transform(bronze: DataFrame) -> DataFrame:
    """Une phrase sur le grain : une ligne par <...>.

    Règles métier et choix non évidents, en français.
    """
    return bronze.select(
        F.col("...").cast("double").alias("..."),
    )


def <table>(ctx: Context) -> int | None:
    df = transform(ctx.read("bronze/<table>"))
    return ctx.write(df, "silver/<table>", key=["<colonne de clé>"])
```

Quand un module porte plusieurs tables, nommer les transformations
`transform_<table>` (modèle : `sources/oreol/gold.py`).

## Règles

- **Silver** (ADR 0009) : lit la table bronze de même nom ; un seul `select`, une
  ligne par colonne cible ; `cast` strict (jamais `try_cast`) ; noms anglais avec
  l'unité en suffixe (`_mw`, `_ms`, `_pct`, `_at`). Un dédoublonnage par fenêtre
  est permis après le `select` s'il est documenté dans la docstring.
- **Gold** (ADR 0010, 0012) : jointure à gauche puis un seul `select` ; un agrégat
  par `groupBy(...).agg(...)` lisible. Les seuils métier sont des constantes
  nommées en tête de fichier, avec leur source. Seule couche qui lit une autre
  source (ex. `ctx.read("gold/wind_turbine_region")`).
- La fonction `transform` est pure (DataFrame → DataFrame) : c'est elle qu'on teste.
- `key` est la clé de la table : `ctx.write` fait échouer l'étape si elle est absente
  ou en double, ou si la table est vide.
- L'étape rend le résultat de `ctx.write` (lignes écrites) : la supervision
  l'enregistre.

## Enchaîner

1. Ajouter l'étape au job de sa source dans `src/venturi/jobs.py`, après ses
   dépendances.
2. Tester `transform` dans `tests/test_transforms_spark.py`.
3. `uv run pytest`, puis donner la commande `uv run venturi run <job>` à
   l'utilisateur.
