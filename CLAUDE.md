# VENTURI – data prep

Préparation des données du projet VENTURI : analyse des pertes de production éolienne
et de leurs causes racines. Le besoin fonctionnel est décrit dans
`docs/projet_VENTURI_cadrage.md`.

Le projet est une carte interactive multi-sources avec un onglet Historique (KPI
journaliers) et un onglet Supervision. Les
jobs tournent dans GitHub Actions, sur des tables Delta stockées sur Backblaze B2
(S3), et la carte est publiée en site statique sur GitHub Pages (ADR 0016, 0018).
Sources intégrées : registre OREOL, RTE eco2mix régional (ODRÉ), Open-Meteo, contours
des régions et des départements. Le backlog produit est dans `docs/backlog.md`, tenu
par l'agent `po` (recettes dans `docs/recette/`). Les données SCADA, ERA5 et prix du
cadrage restent à intégrer.

## Agents et skills

- `po` : Product Owner, garant du besoin métier. Le consulter avant un
  développement (story, critères d'acceptation) et après (recette).
- `data-engineer`, `architecte`, `frontend-carte` : agents spécialisés
  (`.claude/agents/`).
- Skills : `nouvelle-source`, `nouveau-pipeline`, `pull-request` (`.claude/skills/`).

## Commandes

Le projet est géré avec `uv` (Python >= 3.12).

```bash
uv sync                                         # installer l'environnement
uv add --package venturi-data-prep <paquet>     # ajouter une dépendance
uv run venturi run                              # lancer tous les jobs (oreol, eco2mix, weather)
uv run venturi run eco2mix weather              # lancer certains jobs
uv run venturi export                           # carte et supervision en site statique (_site/)
python -m http.server -d _site                  # voir le site sur http://localhost:8000
uv run pytest                                   # tests (sans réseau)
uv run ruff check                               # lint (règles dans pyproject.toml)
```

Chaque commande accepte `--env local|github` (`local` par défaut : dossier `data/` ;
`github` : Backblaze B2, clés dans `AWS_ACCESS_KEY_ID` et `AWS_SECRET_ACCESS_KEY`).
Sur S3, seul le workflow GitHub Actions écrit (un écrivain à la fois) : depuis un
poste, `venturi run --env github` demande `--force`.
Spark 4 demande Java 17 ou 21 ; les tests des transformations Spark sont ignorés sans
Java 17 en local ; la CI les exécute.

## Code

- Un module par source et par couche : `src/venturi/sources/<source>/<couche>.py`
  (`landing`, `bronze`, `silver`, `gold`). Les métadonnées de la source (libellé,
  licence, seuil de fraîcheur) sont une `Source` dans `sources/<source>/__init__.py`,
  listée dans `sources/__init__.py`.
- Une étape est une fonction `étape(ctx) -> lignes écrites`, nommée comme sa table.
  Pour l'exécuter, l'ajouter à son job dans `src/venturi/jobs.py` (landing → bronze →
  silver → gold). Son nom de supervision, `<source>.<couche>.<table>`, est déduit.
- Une table est un chemin dans le lac, `<couche>/<table>` (`silver/regional_energy`),
  lu par `ctx.read(table)` et écrit par `ctx.write(df, table, key=[...])`. La même table garde le
  même nom d'une couche à l'autre.
- La landing extrait une source avec `http_get` (`core/http_client.py`) et dépose un
  fichier horodaté avec `ctx.landing.save` ; elle ne lit rien du lac, ni d'une autre
  source. Les fichiers versionnés dans `data/raw/` (OREOL, contours) se lisent
  directement, sans landing.
- Historique : les silver temporels (`regional_energy`, `department_weather`) sont
  écrits par `ctx.merge(df, table, key=[...])`, une fusion Delta qui garde les mesures
  passées (ADR 0020) ; les autres tables sont réécrites par `ctx.write`. Les agrégats
  gold journaliers (`*_daily`) alimentent l'onglet Historique (`site/history.py`).
- Qualité : chaque table silver et gold déclare sa clé dans `ctx.write(..., key=[...])`.
  Avant l'écriture, `lake.check_key` fait échouer l'étape si la table est vide ou si
  la clé est absente ou en double ; la table en place n'est alors pas remplacée.
- Bronze : relit les fichiers bruts avec un schéma déclaré, tout en `StringType`
  (ADR 0007), plus `_source_file` (`lake.read_csv`, `lake.read_json_lines`). L'en-tête d'un CSV
  est comparé au schéma : une colonne ajoutée ou déplacée fait échouer la lecture.
- Silver : une fonction `transform(bronze)` pure : un seul `select`, une ligne par
  colonne cible, colonnes en anglais, `cast` strict (ADR 0009).
- Gold : une fonction `transform` pure : jointure à gauche, puis un seul `select`
  (ADR 0010). Les croisements entre sources se font ici seulement ; les gold
  d'eco2mix et de la météo lisent les agrégats gold d'OREOL (lancer `oreol` d'abord).
- La session Spark est créée uniquement dans `src/venturi/core/spark.py`, à la première
  utilisation de `ctx.spark`. L'emplacement des données (local ou S3) n'est connu que
  de `core/settings.py`.
- Réglages : ce qu'on ajuste sans toucher au code est dans `config/venturi.toml`
  (environnements S3, délais et reprises HTTP, fenêtre d'extraction, rétention de la
  landing, seuils de fraîcheur), lu une fois dans `core/settings.py` (`CONFIG`). Les
  tables, les schémas et les jobs restent dans le code.
- Supervision : `cli.run` enregistre chaque étape dans un fichier JSON Lines par mois,
  `monitoring/runs/<année>-<mois>.jsonl` (`core/monitoring.py`, sans Spark, ADR 0019). L'export en fait
  `api/monitoring.json` pour l'onglet Supervision.

## Structure

```
.github/workflows/          lint et tests ; jobs et publication GitHub Pages (crons, ADR 0018)
config/venturi.toml         réglages modifiables sans toucher au code
config/log4j2-spark.properties  niveau des logs Spark
data/raw/                   fichiers bruts versionnés (OREOL, contours)
data/{raw,bronze,silver,gold,monitoring}/  sorties locales, non versionnées
docs/                       note de cadrage, backlog, recettes, ADR (docs/adr/)
src/venturi/cli.py          commande `venturi` : run et export
src/venturi/jobs.py         jobs (listes d'étapes) et leur exécution
src/venturi/core/           socle technique, sans règle métier :
  settings.py               lecture de config/venturi.toml, emplacement des données
  context.py                Context transmis aux étapes : spark, landing, read, write
  landing.py                dépôt des fichiers bruts : local ou S3
  http_client.py            requêtes HTTP vers les sources, avec reprises
  lake.py                   lecture des fichiers bruts et des tables Delta, écriture
  spark.py                  création de la session Spark
  monitoring.py             supervision : fichiers mensuels monitoring/runs/
src/venturi/sources/        une source par dossier, un module par couche
src/venturi/site/           export statique : jeux de données, supervision, page Leaflet
tests/                      tests pytest, sans réseau (Spark seulement pour les transformations)
```

## Conventions

- Rester simple : des fonctions, pas de classe ni de couche d'abstraction par
  anticipation, en config (`config/venturi.toml`) seulement les valeurs qu'on ajuste réellement, jamais
  les tables ni les jobs.
- Schémas Spark : un `StructField` écrit par colonne, jamais généré par une boucle ;
  tout en `StringType` en bronze (ADR 0007).
- Code, commentaires, docstrings et messages de commit en français ; identifiants
  (tables, variables, fonctions) en anglais, `snake_case`, singulier.
- Git : chaque évolution se fait sur une branche `feat/<sujet>`, fusionnée dans
  `master` par une pull request GitHub (commit de fusion). Jamais de commit direct
  sur `master`. Les pull requests se créent et se fusionnent avec la CLI `gh`
  (`gh pr create --base master`, puis `gh pr merge <n> --merge`), branche distante
  supprimée ensuite (ADR 0006).

## Décisions d'architecture

Les décisions structurantes sont consignées dans `docs/adr/` (index dans
`docs/adr/README.md`). Toute nouvelle décision de ce type y ajoute un fichier
numéroté ; une décision remplacée est marquée comme telle, pas supprimée.
