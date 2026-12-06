# VENTURI – data prep

Préparation des données du projet VENTURI : analyse des pertes de production éolienne
et de leurs causes racines. Le besoin fonctionnel est décrit dans
`docs/projet_VENTURI_cadrage.md`.

Le projet est une carte interactive multi-sources avec un onglet Supervision. Les
jobs tournent toutes les heures dans GitHub Actions, sur des tables Delta stockées
sur Backblaze B2 (S3), et la carte est publiée en site statique sur GitHub Pages
(ADR 0016) ; le déploiement sur une VM reste possible (pas de Databricks pour
l'instant). Sources intégrées :
registre OREOL, RTE eco2mix régional (ODRÉ), Open-Meteo, contours des régions. Le
backlog produit est dans `docs/backlog.md`, tenu par l'agent `po` (recettes dans
`docs/recette/`). Les données SCADA, ERA5 et prix du cadrage restent à intégrer.

## Agents et skills

- `po` : Product Owner, garant du besoin métier. Le consulter avant un
  développement (story, critères d'acceptation) et après (recette).
- `data-engineer`, `architecte`, `frontend-carte` : agents spécialisés
  (`.claude/agents/`).
- Skills : `nouvelle-source`, `nouveau-pipeline`, `pull-request` (`.claude/skills/`).

## Commandes

Le projet est géré avec `uv` (Python >= 3.12).

```bash
uv sync                                        # installer l'environnement
uv add --package venturi-data-prep <paquet>    # ajouter une dépendance
uv run venturi --list                          # pipelines et jobs disponibles
uv run venturi bronze.wind_farm                # lancer un pipeline
uv run venturi --job oreol                     # lancer un job de config/jobs.yaml
uv run venturi --all                           # lancer tous les jobs
uv run venturi-scheduler                       # planificateur (service sur la VM)
uv run venturi-map                             # carte et supervision
uv run venturi-export _site                    # carte et supervision en site statique
uv run venturi-state pull|push                 # supervision <-> stockage objet (CI)
uv run pytest                                  # tests (sans Spark)
```

`uv sync` installe le package `venturi` en mode éditable, avec les commandes
`venturi` (`main.py`), `venturi-scheduler` (`scheduler.py`), `venturi-map`
(`app/server.py`), `venturi-export` (`app/export.py`) et `venturi-state`
(`state.py`). `VENTURI_PLATFORM` choisit un autre fichier que `config/platform.yaml`
(`config/platform.ci.yaml` en CI). Spark 4 demande Java 17 ou 21. Les tests n'utilisent ni Spark
ni le réseau ; ceux des transformations Spark sont ignorés sans Java 17.

## Pipelines

- Un pipeline hérite de `Pipeline` (`src/venturi/pipeline/base.py`) : un `name`
  (`<zone>.<identifiant logique>`), une `description`, une méthode `run(context)`.
- Pour le rendre exécutable, l'ajouter à la liste de
  `src/venturi/pipeline/registry.py`. Pas de chargement par réflexion.
- Un pipeline ne crée ni session Spark, ni logger, ni client : il reçoit un
  `Context` (`spark`, `tables`, `landing`, `logger`, `project_root`, `run`,
  `source_client`, `landing_store`) construit par le lanceur (`core/runner.py`).
- Chaque écriture se déclare à la supervision :
  `context.run.output(table.full_table_name, write_table(df, table, mode))`.
- Ports et adaptateurs (ADR 0013) : les interfaces dans `ports/`, les
  implémentations dans `adapters/`, choisies par `config/platform.yaml` et
  assemblées dans `bootstrap.py`. Un pipeline n'importe jamais `adapters/`.
- Les lectures et écritures passent par `core/commons/reader.py` et `writer.py`,
  avec les options typées de `core/commons/options.py`. Une table de `tables.yaml`
  s'écrit avec `write_table(df, table, mode)` (ADR 0008).
- Un CSV ou un JSON bronze se lit avec son schéma déclaré dans
  `src/venturi/schema/bronze/` (ADR 0007), plus la colonne `_source_file`.
- Un pipeline `landing.<clé>` extrait une source déclarée dans `config/landing.yaml`
  (bloc `extract`) avec `context.source_client` et la dépose avec
  `context.landing_store` (ADR 0015).
- Un pipeline silver lit la table bronze de même clé avec `read_table(spark, table)`
  et la transforme par une fonction `transform(bronze)` : un seul `select`, une
  ligne par colonne cible, colonnes en anglais, `cast` strict (ADR 0009).
- Un pipeline gold lit les tables silver avec `read_table` et les transforme par une
  fonction `transform` : jointure à gauche, puis un seul `select` (ADR 0010).
- Les agrégats gold par département et par région lisent `gold.wind_turbine`
  (ADR 0012).
- L'ordre de lancement est celui des jobs de `config/jobs.yaml` (ADR 0014) : un
  job par source, landing → bronze → silver → gold. Les jobs `eco2mix` et
  `weather` lisent le gold du job `oreol` : le lancer en premier.
- La session Spark est créée uniquement dans `src/venturi/core/spark.py`.

## Structure

```
config/tables.yaml          déclaration des tables, par zone
config/landing.yaml         fichiers bruts et extraction des sources, par source
config/jobs.yaml            jobs : enchaînements de pipelines et fréquence
config/platform.yaml        adaptateurs choisis, supervision, serveur, planificateur
config/platform.ci.yaml     plateforme de la CI : tables, landing et supervision sur S3
.github/workflows/          tests, et jobs horaires + publication GitHub Pages (ADR 0016)
data/raw/                   fichiers bruts, versionnés
data/{bronze,silver,gold}/  sorties des pipelines, non versionnées
docs/                       note de cadrage et ADR (docs/adr/)
src/venturi/main.py         point d'entrée : pipeline, job ou tous les jobs
src/venturi/scheduler.py    planificateur des jobs (venturi-scheduler)
src/venturi/bootstrap.py    composition : adaptateurs choisis par la config
src/venturi/ports/          interfaces vers les systèmes externes (ADR 0013)
src/venturi/adapters/       implémentations : HTTP, landing locale ou S3, SQLite, deltalake
src/venturi/core/runner.py  exécution des pipelines et des jobs, trace en supervision
src/venturi/config.py       load_tables() : charge et valide tables.yaml
src/venturi/core/context.py Context transmis aux pipelines
src/venturi/core/spark.py   création de la session Spark (s3a si storage.lake vaut s3)
src/venturi/core/storage.py emplacement des tables : disque local ou s3a://
src/venturi/state.py        copie de la base de supervision sur S3 (venturi-state)
src/venturi/core/commons/   readers, writers et options Spark
src/venturi/core/model/     modèles pydantic (TableModel, TablesModel)
src/venturi/schema/         schémas StructType par zone, sous la clé de tables.yaml
src/venturi/app/            carte et supervision : serveur HTTP, page Leaflet, export statique
src/venturi/pipeline/       Pipeline, registre, pipelines par zone
src/venturi/utils/          utilitaires (conversion Lambert-93 -> WGS84)
tests/                      tests pytest, sans Spark ni réseau
```

## Configuration des tables

Toute table lue ou écrite par un pipeline est déclarée dans `config/tables.yaml` et
obtenue via `load_tables()` ; aucun nom de table n'est écrit en dur dans le code.

```python
tables = load_tables()
table = tables.bronze["wind_turbine"]
table.full_table_name   # venturi.bronze.oreol_aerogenerateur
table.schema_name       # bronze
```

- La clé du YAML (`wind_turbine`) est l'identifiant utilisé par le code : elle est
  stable. Le nom réel est dans `full_table_name` et se renomme dans le YAML seul.
- `full_table_name` suit `<catalogue>.<schéma>.<table>` (validé par pydantic).
- La même clé désigne la même entité d'une zone à l'autre.

## Conventions

- Nommage des tables : voir `docs/adr/0002-nomenclature-des-tables.md` avant d'en créer une.
- Rester simple : un modèle et un fichier de config tant qu'un second n'est pas
  nécessaire. Ne pas introduire de couche d'abstraction par anticipation.
- La config ne connaît ni l'environnement ni le service d'exécution (Databricks,
  Hive local) : cette adaptation se limite à `write_table` (ADR 0008).
- Schémas Spark : un `StructField` écrit par colonne, jamais généré par une boucle ;
  tout en `StringType` en bronze (ADR 0007).
- Code, commentaires, docstrings et messages de commit en français ; identifiants
  (tables, variables, fonctions) en anglais.
- Git : chaque évolution se fait sur une branche `feat/<sujet>`, fusionnée dans
  `master` par une pull request GitHub (commit de fusion). Jamais de commit direct
  sur `master`. Les pull requests se créent et se fusionnent avec la CLI `gh`
  (`gh pr create --base master`, puis `gh pr merge <n> --merge`), branche distante
  supprimée ensuite (ADR 0006).

## Décisions d'architecture

Les décisions structurantes sont consignées dans `docs/adr/` (index dans
`docs/adr/README.md`). Toute nouvelle décision de ce type y ajoute un fichier
numéroté ; une décision remplacée est marquée comme telle, pas supprimée.
