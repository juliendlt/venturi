---
name: nouveau-pipeline
description: Écrire un pipeline silver ou gold VENTURI sur des tables existantes (squelette, règles de transformation, enregistrement, job). À utiliser pour toute nouvelle table silver, dimension, fait ou agrégat gold.
---

# Écrire un pipeline silver ou gold

## Squelette

```python
from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.commons.reader import read_table
from ...core.commons.writer import write_table
from ...core.context import Context
from ..base import Pipeline

if TYPE_CHECKING:
    from pyspark.sql import DataFrame


def transform(source: DataFrame) -> DataFrame:
    """Une phrase sur le grain : une ligne par <...>.

    Règles métier et choix non évidents, en français.
    """
    return source.select(
        F.col("...").cast("double").alias("..."),
    )


class SilverXxx(Pipeline):
    name = "silver.xxx"
    description = "..."

    table_key = "xxx"

    def run(self, context: Context) -> None:
        source = context.tables.bronze[self.table_key]
        table = context.tables.silver[self.table_key]

        context.logger.info("Lecture de %s", source.full_table_name)
        df = transform(read_table(context.spark, source))

        context.logger.info("Écriture de %s", table.full_table_name)
        context.run.output(table.full_table_name, write_table(df, table, mode="overwrite"))
```

## Règles

- **Silver** (ADR 0009) : lit la table bronze de même clé ; un seul `select`, une
  ligne par colonne cible ; `cast` strict (jamais `try_cast`) ; noms anglais avec
  l'unité en suffixe (`_mw`, `_ms`, `_pct`, `_at`). Un dédoublonnage par fenêtre
  est permis après le `select` s'il est documenté dans la docstring.
- **Gold** (ADR 0010, 0012) : jointure à gauche puis un seul `select` ; un agrégat
  par `groupBy(...).agg(...)` lisible. Les seuils métier sont des constantes
  nommées en tête de fichier, avec leur source.
- La fonction `transform` est pure (DataFrame → DataFrame) : c'est elle qu'on teste.
- `write_table` renvoie le nombre de lignes écrites : le passer à
  `context.run.output(...)` pour la supervision.

## Enregistrer

1. Table dans `config/tables.yaml` (ADR 0002).
2. Classe dans `src/venturi/pipeline/registry.py`.
3. Nom du pipeline dans `config/jobs.yaml`, après ses dépendances.
4. `uv run pytest`, puis donner la commande `uv run venturi <pipeline>` à
   l'utilisateur.
