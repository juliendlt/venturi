---
name: nouvelle-source
description: Brancher une nouvelle source de données dans VENTURI, de l'extraction à la carte (landing, bronze, silver, gold, job, jeu de données exporté, couche de carte). À utiliser dès qu'on ajoute une API, un fichier open data ou un jeu de données externe.
---

# Brancher une nouvelle source

Une source = un dossier `src/venturi/sources/<source>/`, un module par couche
(ADR 0018). Modèle complet : `sources/eco2mix/`.

## 0. Cadrer

- Story et critères d'acceptation dans `docs/backlog.md` (agent `po`).
- Vérifier la licence et l'accès (sans clé si possible). Tester l'URL avec `curl`
  et noter les champs utiles, leurs unités, le fuseau des dates.
- Choisir le nom de la table, en anglais, `snake_case`, singulier
  (ex. `regional_energy`) : le même dans toutes les couches.
- L'extraction ne doit dépendre d'aucune autre source : si elle a besoin de points
  ou de codes, les versionner dans le dossier de la source (ex.
  `sources/weather/department_centers.csv`).

## 1. Métadonnées : `sources/<source>/__init__.py`

```python
from ..source import Source

SOURCE = Source(
    key="<source>",
    label="...",
    attribution="...",
    license="...",
    url="https://...",
    freshness_table="gold.<table>",     # absents pour un fichier versionné
    freshness_column="<colonne date>",
    freshness_minutes=180,
)

LANDING_FOLDER = "<fournisseur>/<jeu>"
```

Ajouter `SOURCE` à `SOURCES` dans `sources/__init__.py`.

## 2. Landing : `landing.py`

Constantes `URL`, `PARAMS` et `RETENTION_DAYS`, puis l'étape :

```python
def <table>(ctx: Context) -> int:
    content = http_get(URL, PARAMS, label="...")
    ...                                   # compter les lignes ; vide : ne rien déposer
    save(ctx.storage, LANDING_FOLDER, content, "csv", datetime.now(UTC))
    purge(ctx.storage, LANDING_FOLDER, datetime.now(UTC) - timedelta(days=RETENTION_DAYS))
    return rows
```

Un fichier versionné dans `data/raw/` n'a pas de landing : le bronze le lit
directement (modèle : `sources/oreol/bronze.py`).

## 3. Bronze : `bronze.py`

- `SCHEMA` : un `StructField(..., StringType())` écrit par colonne (ADR 0007).
- Déclarer la table dans `config/tables.yaml` (`path`, `version`), comme chaque table
  silver et gold de la source.
- Étape : `ctx.append(read_csv(ctx.spark, landing_uri(ctx.storage, LANDING_FOLDER), SCHEMA, sep=";"), "bronze.<table>", key=["_source_file"])`
  (`read_json_lines` pour du JSON Lines) ; `_source_file` est ajouté par le lecteur. L'ajout
  garde l'historique des extractions (ADR 0021) ; un fichier versionné se réécrit par `ctx.write`.

## 4. Silver puis gold

Suivre la skill `nouveau-pipeline` (silver : un `select`, `cast` strict ; gold :
jointure à gauche puis un `select`). Les croisements avec une autre source se font
en gold.

## 5. Enchaîner

Ajouter les étapes à un nouveau job de `src/venturi/jobs.py`, dans l'ordre landing →
bronze → silver → gold. Pour une source temps réel, l'ajouter à la commande planifiée
de `.github/workflows/pipelines.yml` (`venturi run eco2mix weather <source>`).

## 6. Exposer

- Jeu de données dans `site/export.py` (`map_datasets`), colonnes renommées par un
  dictionnaire explicite dans `site/datasets.py`.
- Affichage dans `site/static/map.js` (niveau de navigation concerné) et mise en
  forme dans `site/static/realtime.js`, avec source, licence et date de fraîcheur
  (agent `frontend-carte`).
- Source ajoutée au tableau des sources du `README.md`.

## 7. Documenter et vérifier

- ADR si une décision structurante est prise (nouveau format, nouveau stockage).
- Tests : la landing avec `http_get` remplacé par `monkeypatch` (modèle :
  `tests/test_landing.py`), les `transform` dans `tests/test_transforms_spark.py`.
- `uv run pytest`, puis donner à l'utilisateur `uv run venturi run <job>` et
  `uv run venturi export _site`, et demander la recette au PO.
