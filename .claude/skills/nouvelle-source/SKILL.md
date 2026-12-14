---
name: nouvelle-source
description: Brancher une nouvelle source de données dans VENTURI, de l'extraction à la carte (landing, bronze, silver, gold, job, route /api, couche de carte). À utiliser dès qu'on ajoute une API, un fichier open data ou un jeu de données externe.
---

# Brancher une nouvelle source

Chaque étape s'appuie sur la config ; aucune URL, aucun chemin ni nom de table en dur.

## 0. Cadrer

- Story et critères d'acceptation dans `docs/backlog.md` (agent `po`).
- Vérifier la licence et l'accès (sans clé si possible). Tester l'URL avec `curl`
  et noter les champs utiles, leurs unités, le fuseau des dates.
- Choisir les noms selon l'ADR 0002 :
  - bronze `venturi.bronze.<source>_<jeu de données>` (fidèle à la source) ;
  - silver `venturi.silver.<entité métier>` (anglais) ;
  - gold `venturi.gold.dim_|fact_|agg_<entité>_<grain>`.
- Une seule clé logique (ex. `regional_energy`) pour l'entité dans toutes les zones.

## 1. Landing : `config/landing.yaml`

```yaml
<source>:
  <cle>:
    file_path: data/raw/<source>/<cle>/
    extract:                 # absent pour un fichier versionné dans data/raw
      adapter: http          # implémentation de src/venturi/source/ (ADR 0017)
      url: https://...
      params: {...}          # paramètres fixes de la requête
      file_extension: csv
      retention_days: 7      # fichiers plus anciens purgés par le pipeline landing
```

Si la source est nouvelle, ajouter son champ dans `LandingsModel`
(`src/venturi/core/model/landing_model.py`).

Pipeline `src/venturi/pipeline/landing/<cle>.py` : `context.source_client.fetch(...)`
puis `context.landing_store.save(...)`, et `context.run.output(<fichier>, <lignes>)`.
Modèle : `pipeline/landing/eco2mix_regional.py`.

## 2. Bronze

- Schéma `src/venturi/schema/bronze/<cle>.py` : un `StructField(..., StringType())`
  écrit par colonne (ADR 0007), plus `_source_file` ajouté par le pipeline.
- Pipeline `pipeline/bronze/<cle>.py` : `CsvReader` / `JsonReader` avec le schéma,
  `write_table(..., mode="overwrite")`.

## 3. Silver puis gold

Suivre la skill `nouveau-pipeline` (un `select`, `cast` strict ; gold : jointure à
gauche puis un `select`).

## 4. Déclarer et enchaîner

- Tables dans `config/tables.yaml` (trois zones).
- Pipelines dans `src/venturi/pipeline/registry.py`.
- Pipelines dans le bon job de `config/jobs.yaml`, dans l'ordre landing → bronze →
  silver → gold, et le délai `every_minutes` adapté à la fraîcheur de la source.

## 5. Exposer

- Route `/api/<cle>` dans `src/venturi/app/server.py`, lue par le `TableReader`
  (colonnes renommées par un dictionnaire explicite).
- Affichage dans `static/map.js` (niveau de navigation concerné) et mise en forme
  dans `static/realtime.js`, avec source, licence et date de fraîcheur
  (agent `frontend-carte`).
- Source ajoutée au tableau des sources du `README.md`.

## 6. Documenter et vérifier

- ADR si une décision structurante est prise (nouveau format, nouvelle implémentation).
- `uv run pytest` : les tests de config vérifient que chaque job ne cite que des
  pipelines enregistrés et que chaque table citée existe.
- Donner à l'utilisateur la commande `uv run venturi --job <job>` puis
  `uv run venturi-map`, et demander la recette au PO.
