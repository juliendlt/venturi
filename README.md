# VENTURI – data prep

Préparation des données du projet **VENTURI** : analyse des pertes de production
éolienne et de leurs causes racines. Le besoin fonctionnel est décrit dans la
[note de cadrage](docs/projet_VENTURI_cadrage.md).

Les données suivent une architecture en médaillon. Une table est un chemin dans le
lac, `<couche>/<table>`, déclaré dans `config/tables.yaml` :

| Couche | Rôle | Tables |
|---|---|---|
| `raw` (landing) | Fichiers bruts extraits des API, horodatés | `raw/odre/eco2mix_regional/`, `raw/open_meteo/department_weather/` |
| `bronze` | Copie fidèle des sources, toutes colonnes en chaîne | `wind_farm`, `wind_turbine`, `regional_energy`, `department_weather` |
| `silver` | Données typées et nettoyées, colonnes en anglais | les mêmes |
| `gold` | Tables d'analyse : dimensions, agrégats, faits croisés, agrégats journaliers | `wind_farm`, `wind_turbine`, `wind_turbine_department`, `wind_turbine_region`, `regional_energy`, `department_weather`, `regional_energy_daily`, `national_energy_daily`, `regional_weather_daily`, `national_weather_daily` |
| `monitoring` | Supervision : une ligne par étape exécutée, un fichier JSON Lines par mois | `runs/<année>-<mois>.jsonl` |

## Sources

| Source | Contenu | Licence | Job |
|---|---|---|---|
| Registre OREOL | Parcs et aérogénérateurs : puissance, position, état | Licence Ouverte Etalab 2.0 | `oreol`, à chaque commit (fichiers versionnés) |
| [RTE eco2mix régional](https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-tr/) (ODRÉ) | Production par filière, consommation, taux de charge et de couverture éolien, par région et par quart d'heure | Licence Ouverte Etalab 2.0 | `eco2mix`, toutes les heures |
| [Open-Meteo](https://open-meteo.com/) | Vent à 10 m et 100 m, rafales, direction, température, au centre des 96 départements métropolitains | CC BY 4.0 | `weather`, toutes les heures |
| [france-geojson](https://github.com/gregoiredavid/france-geojson) | Contours simplifiés des régions et des départements | Licence Ouverte Etalab 2.0 | fichier versionné |

Les sources du cadrage (SCADA La Haute Borne, réanalyse ERA5, prix ENTSO-E) sont la
prochaine étape ([backlog](docs/backlog.md)).

## Prérequis

- [uv](https://docs.astral.sh/uv/) et Python 3.12 ou plus
- Java 17 ou 21 (Spark 4)

## Démarrage

```bash
uv sync                               # installe l'environnement et la commande venturi
uv run venturi run                    # lance tous les jobs : oreol, eco2mix, weather
uv run venturi run eco2mix weather    # ou certains jobs (après un premier oreol)
uv run venturi export                 # écrit la carte et la supervision dans _site/
python -m http.server -d _site        # http://localhost:8000
uv run pytest                         # tests (sans réseau)
uv run ruff check                     # lint
```

Un **job** enchaîne les étapes d'une source (landing → bronze → silver → gold) dans
une seule session Spark. Si une étape échoue, les suivantes du job sont enregistrées
« non lancées » ; les autres jobs continuent, et la commande se termine en erreur.

Le site a trois onglets :

- **Carte** : navigation au clic, de la France aux régions, aux départements, aux
  parcs puis aux éoliennes ; chaque clic cadre la zone choisie, et le fil d'Ariane,
  « Retour », Échap ou un dézoom remontent. Chaque région porte sa puissance et son
  nombre d'éoliennes en exploitation (OREOL), et son taux de charge éolien (RTE), qui
  la colore. Chaque département porte sa puissance, ses éoliennes et le vent à 100 m
  (Open-Meteo), qui le colore. Le panneau détaille le niveau affiché : production RTE
  et courbe des 24 dernières heures pour une région, vent pour un département, fiche
  d'un parc. Chaque chiffre porte sa source et sa date.
- **Historique** : six KPI journaliers (production éolienne, facteurs de charge OREOL
  et RTE et leur écart, taux de couverture, vent moyen à 100 m), pour la France ou
  une région, sur 14 jours, 30 jours ou tout l'historique. Chaque KPI donne la valeur
  du dernier jour complet, son écart aux moyennes des 7 et 30 jours précédents, sa
  tendance, son minimum et son maximum, et sa courbe.
- **Supervision** : étapes des dernières 24 heures, erreurs, dernier état et
  historique de chaque étape, fraîcheur des sources et des tables, lien vers les logs
  de l'exécution GitHub Actions.

## Historique

Les sources ne livrent que les derniers jours, et la landing est purgée au bout de
trois jours. L'historique est gardé en silver : `regional_energy` et
`department_weather` sont écrits par fusion sur leur clé (`MERGE` Delta), ce qui
ajoute les nouvelles mesures sans perdre les anciennes ni créer de doublon. Des
agrégats gold journaliers en sont tirés pour l'onglet Historique ; un jour incomplet
y est signalé et reste un trou dans les courbes
([ADR 0020](docs/adr/0020-historisation-et-agregats-journaliers.md)).

Pour recharger l'historique eco2mix encore disponible chez ODRÉ, lancer le workflow
« Pipelines et carte » à la main en renseignant la fenêtre d'extraction en heures
(par exemple `720` pour 30 jours). En local :

```bash
ECO2MIX_LOOKBACK_HOURS=720 uv run venturi run eco2mix
```

## Qualité des données

- **Schémas déclarés** : le bronze lit chaque fichier avec un schéma écrit colonne par
  colonne. L'en-tête d'un CSV est comparé à ce schéma, et une ligne malformée fait
  échouer la lecture (`FAILFAST`).
- **Conversions strictes** : en silver, une valeur qui ne se convertit pas fait
  échouer l'étape (mode ANSI) au lieu de devenir null.
- **Clé contrôlée** : chaque table silver et gold déclare sa clé. Une table vide, une
  clé absente ou en double fait échouer l'étape avant l'écriture ; la table
  précédente reste en place et l'échec apparaît dans la supervision.
- **Fraîcheur** : la supervision signale une source dont la donnée la plus récente
  dépasse son seuil.

## Réglages

Les tables du lac sont déclarées dans [`config/tables.yaml`](config/tables.yaml), par
couche : `path` (chemin dans le lac) et `version` (version du schéma). Le code les
désigne par leur identifiant, `<couche>.<table>` (`silver.regional_energy`).

Il n'y a pas d'autre fichier de réglages : les délais HTTP, la fenêtre d'extraction,
la rétention de la landing et les seuils sont des constantes à côté du code qui les
utilise. Le stockage de chaque environnement est décrit par son `ExecutionContext`
(`src/venturi/core/context/`). Le niveau des logs Spark est dans
`config/log4j2-spark.properties` ; les clés S3 restent des variables d'environnement.

## Architecture

Vue détaillée, avec diagrammes : [docs/architecture.md](docs/architecture.md).
Décisions de structure : [ADR 0018](docs/adr/0018-simplification.md) et
[ADR 0021](docs/adr/0021-contextes-execution-tables-yaml-bronze-historise.md).

```
src/venturi/
  main.py             commande venturi : run et export
  jobs.py             jobs : liste ordonnée des étapes de chaque source
  core/               socle technique, sans règle métier
    config/           settings.py (emplacements fixes), tables.py (config/tables.yaml)
    context/          Context des étapes, et un ExecutionContext par environnement
                      (local, github) qui fournit Spark et le stockage
    storage/          Storage : base.py, local.py, s3.py
    landing/          http_client.py (requêtes HTTP), files.py (dépôt et purge)
    spark/            session.py (session Spark), lake.py (fichiers bruts, tables Delta)
    monitoring/       runs.py : fichiers mensuels monitoring/runs/
  sources/<source>/   __init__.py (métadonnées), landing.py, bronze.py, silver.py, gold.py
  site/               export statique : jeux de données, supervision, page Leaflet
```

Chaque étape est une fonction `étape(ctx) -> lignes écrites`. Les transformations
sont des fonctions pures `transform(df) -> df`. Une landing ne lit rien d'une autre
source : les croisements entre sources se font en gold.

## Publier avec GitHub Actions

La carte publiée (https://juliendlt.github.io/venturi/) est produite par le workflow
`.github/workflows/pipelines.yml` :

- toutes les heures : `venturi run eco2mix weather --env github` ;
- à chaque poussée sur `master` et à la demande : les tests, puis `venturi run --env github` ;
- puis `venturi export --env github`, publié sur GitHub Pages.

Les tables Delta, la landing et la supervision sont sur Backblaze B2, par son API
compatible S3.

Mise en place, une fois :

1. Créer un compte [Backblaze B2](https://www.backblaze.com/cloud-storage), puis un
   bucket privé. Reporter son nom, sa région et son endpoint S3 (affichés sur la
   page du bucket, par exemple `s3.eu-central-003.backblazeb2.com`) dans
   `src/venturi/core/context/githubExecutionContext.py`.
2. Créer une *Application Key* limitée à ce bucket, en lecture et écriture.
3. Dans le dépôt GitHub, *Settings → Secrets and variables → Actions*, ajouter
   `B2_KEY_ID` (keyID) et `B2_APPLICATION_KEY` (applicationKey).
4. *Settings → Pages* : source « GitHub Actions ».
5. Lancer le workflow « Pipelines et carte » à la main (*Actions → Run workflow*).

Pour voir les mêmes données depuis un poste (lecture seule) :

```bash
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...
uv run venturi export --env github && python -m http.server -d _site
```

Les tables sur S3 n'ont pas de verrou : seul le workflow, qui ne tourne qu'une fois à
la fois, y écrit. Depuis un poste, `venturi run --env github` est refusé sans
`--force`, à n'utiliser qu'après avoir vérifié qu'aucun workflow ne tourne.

GitHub désactive les workflows planifiés après 60 jours sans activité sur le
dépôt : les réactiver depuis l'onglet *Actions*.

## Ajouter une source

1. Créer `src/venturi/sources/<source>/` : `__init__.py` avec sa `Source`, puis un
   module par couche.
2. Ajouter la `Source` à `SOURCES` (`sources/__init__.py`) et ses étapes à un job de
   `src/venturi/jobs.py`.
3. Pour l'afficher, ajouter son jeu de données à `site/export.py` et sa couche à la
   page.

Les skills Claude Code `nouvelle-source` et `nouveau-pipeline` (`.claude/skills/`)
détaillent ces étapes.

## Contribuer

Chaque évolution se fait sur une branche `feat/<sujet>` et est fusionnée dans
`master` par une pull request, avec un commit de fusion. Les pull requests passent
par la [CLI GitHub](https://cli.github.com/) :

```bash
git push -u origin feat/<sujet>
gh pr create --base master --title "<titre>" --body "<description>"
gh pr merge <numéro> --merge
git push origin --delete feat/<sujet>
```

Les décisions structurantes sont consignées dans [docs/adr](docs/adr/README.md).
