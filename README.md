# VENTURI – data prep

Préparation des données du projet **VENTURI** : analyse des pertes de production
éolienne et de leurs causes racines. Le besoin fonctionnel est décrit dans la
[note de cadrage](docs/projet_VENTURI_cadrage.md).

Les données suivent une architecture en médaillon :

| Zone | Rôle | Tables |
|---|---|---|
| `landing` | Fichiers bruts extraits des API, horodatés | `data/raw/<source>/` |
| `bronze` | Copie fidèle des sources, toutes colonnes en chaîne | OREOL (parcs, aérogénérateurs), `odre_eco2mix_regional_tr`, `open_meteo_current` |
| `silver` | Données typées et nettoyées, par entité métier | `wind_farm`, `wind_turbine`, `regional_energy`, `department_weather` |
| `gold` | Tables d'analyse (dimensions, faits, agrégats) | `dim_wind_farm`, `dim_wind_turbine`, `agg_wind_turbine_department`, `agg_wind_turbine_region`, `fact_regional_energy_15min`, `fact_department_weather_15min` |

## Sources

| Source | Contenu | Licence | Job |
|---|---|---|---|
| Registre OREOL | Parcs et aérogénérateurs : puissance, position, état | Licence Ouverte Etalab 2.0 | `oreol`, chaque jour |
| [RTE eco2mix régional](https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-tr/) (ODRÉ) | Production par filière, consommation, taux de charge et de couverture éolien, par région et par quart d'heure | Licence Ouverte Etalab 2.0 | `eco2mix`, toutes les heures |
| [Open-Meteo](https://open-meteo.com/) | Vent à 10 m et 100 m, rafales, direction, température, au centre des départements éoliens | CC BY 4.0 | `weather`, toutes les heures |
| [france-geojson](https://github.com/gregoiredavid/france-geojson) | Contours simplifiés des régions | Licence Ouverte Etalab 2.0 | fichier versionné |

Les sources du cadrage (SCADA La Haute Borne, réanalyse ERA5, prix ENTSO-E) sont la
prochaine étape ([backlog](docs/backlog.md)).

## Prérequis

- [uv](https://docs.astral.sh/uv/) et Python 3.12 ou plus
- Java 17 ou 21 (Spark 4)

## Démarrage

```bash
uv sync                          # installe l'environnement et les commandes
uv run venturi --list            # pipelines et jobs disponibles
uv run venturi --job oreol       # lance un job : tous ses pipelines, dans l'ordre
uv run venturi --job eco2mix     # production RTE (après oreol)
uv run venturi --job weather     # vent Open-Meteo (après oreol)
uv run venturi --all             # lance tous les jobs de config/jobs.yaml
uv run venturi-map               # carte et supervision : http://127.0.0.1:8050/
uv run pytest                    # tests (sans Spark ni réseau)
```

Un **job** (`config/jobs.yaml`) enchaîne les pipelines d'une source dans une seule
session Spark. Si un pipeline échoue, les suivants du job sont marqués « non
lancés » ; les autres jobs continuent. Un pipeline seul se lance aussi par son nom
(`uv run venturi bronze.wind_farm`).

L'application a deux onglets :

- **Carte** : navigation au clic, de la France aux régions, aux départements, aux
  parcs puis aux éoliennes ; chaque clic cadre la zone choisie, et le fil d'Ariane,
  « Retour », Échap ou un dézoom remontent. Chaque région porte au centre sa
  puissance et son nombre d'éoliennes en exploitation (OREOL), et son taux de charge
  éolien (RTE), qui la colore. Chaque département porte sa puissance, ses éoliennes
  et le vent à 100 m (Open-Meteo), qui le colore. Le panneau détaille le niveau
  affiché : production RTE et courbe des 24 dernières heures pour une région, vent
  pour un département, fiche d'un parc. Chaque chiffre porte sa source et sa date.
- **Supervision** : runs des dernières 24 heures, erreurs, dernier état de chaque
  pipeline, historique et logs d'un run, fraîcheur des sources et des tables.

L'application lit les tables Delta sans Spark (`deltalake`) et les relit dès que
leur version change : pas besoin de la redémarrer après un job.

En local, Spark tourne sur le poste avec Delta et les tables sont écrites sous
`data/<zone>/`. Sur un runtime Databricks, elles sont écrites dans Unity Catalog
sous leur nom complet (`venturi.bronze.wind_farm`, …).

## Architecture

Vue détaillée, avec diagrammes de l'architecture, du lignage des données et de leur
utilisation : [docs/architecture.md](docs/architecture.md).

Runners et interfaces ([ADR 0017](docs/adr/0017-runners-par-plateforme.md)) : chaque
frontière technique a une classe abstraite rangée avec ses implémentations
(`landing/`, `monitoring/`, `source/`, `tables/`). Un runner par plateforme
(`src/venturi/runners/`), choisi par l'argument `--env local|github` de chaque
commande, les assemble et exécute les pipelines.

| Interface | Rôle | Implémentation sur la VM |
|---|---|---|
| `SourceClient` | Extraire une source externe | HTTP (urllib, nouvelles tentatives) |
| `LandingStore` | Déposer les fichiers bruts | Disque local, `data/raw/` |
| `RunStore` | Supervision : runs, lignes, logs | SQLite, `data/monitoring/venturi.db` |
| `TableReader` | Lecture des tables par l'application | `deltalake` (delta-rs) |

Toute la configuration est dans `config/` : tables (`tables.yaml`), fichiers et
sources (`landing.yaml`), jobs et fréquences (`jobs.yaml`). Les implémentations, le
serveur et le planificateur sont réglés par le runner de chaque plateforme
(`src/venturi/runners/`).

## Publier avec GitHub Actions

La carte publiée (https://juliendlt.github.io/venturi/) est produite par le workflow
`.github/workflows/pipelines.yml`, toutes les heures (ADR 0016) :

1. `venturi-scheduler --once --env github` récupère la base de supervision sur le
   stockage objet, lance les jobs dus, puis renvoie la base ;
2. `venturi-export _site --env github` écrit la carte et la supervision en site statique, publié
   sur GitHub Pages.

Les tables Delta, la landing et la supervision sont sur Backblaze B2, par son API
compatible S3 (`GithubRunner`, choisi par `--env github`).

Mise en place, une fois :

1. Créer un compte [Backblaze B2](https://www.backblaze.com/cloud-storage), puis un
   bucket privé. Reporter son nom, sa région et son endpoint S3 (affichés sur la
   page du bucket, par exemple `s3.eu-central-003.backblazeb2.com`) dans le
   `S3Settings` de `GithubRunner` (`src/venturi/runners/github.py`).
2. Créer une *Application Key* limitée à ce bucket, en lecture et écriture.
3. Dans le dépôt GitHub, *Settings → Secrets and variables → Actions*, ajouter
   `B2_KEY_ID` (keyID) et `B2_APPLICATION_KEY` (applicationKey).
4. *Settings → Pages* : source « GitHub Actions ».
5. Lancer le workflow « Pipelines et carte » à la main (*Actions → Run workflow*).

Pour tester la même plateforme depuis un poste :

```bash
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...
uv run venturi --job oreol --env github
uv run venturi-export _site --env github && python -m http.server -d _site 8000
```

GitHub désactive les workflows planifiés après 60 jours sans activité sur le
dépôt : les réactiver depuis l'onglet *Actions*.

## Déployer sur une VM

Sur une VM Linux (Debian, Ubuntu) avec Java 21 et [uv](https://docs.astral.sh/uv/) :

```bash
sudo useradd --system --create-home --home-dir /opt/venturi venturi
sudo -u venturi git clone https://github.com/juliendlt/venturi.git /opt/venturi
cd /opt/venturi && sudo -u venturi uv sync --frozen
sudo cp deploy/venturi-scheduler.service deploy/venturi-map.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now venturi-scheduler venturi-map
journalctl -u venturi-scheduler -f      # suivre le planificateur
```

- `venturi-scheduler` lance chaque job de `config/jobs.yaml` à sa fréquence
  (`every_minutes`), l'un après l'autre. Il relit la config à chaque tour : un job
  ajouté est pris en compte sans redémarrage. Après un redémarrage de la VM, il
  reprend à partir des dates de la supervision.
- `venturi-map` écoute sur `127.0.0.1:8050`. Pour l'ouvrir sur Internet, placer un
  proxy (nginx, Caddy) qui porte HTTPS et l'authentification : l'application n'en a
  pas.
- Adapter `User`, `WorkingDirectory` et `JAVA_HOME` dans les fichiers de
  `deploy/` si besoin.

## Organisation

```
config/tables.yaml     tables du projet, par zone
config/landing.yaml    fichiers bruts et extraction des sources, par source
config/jobs.yaml       jobs : enchaînements de pipelines et fréquence
deploy/                services systemd pour la VM
data/raw/              fichiers bruts (versionnés)
docs/adr/              décisions d'architecture
src/venturi/
  main.py              point d'entrée de la commande venturi
  scheduler.py         planificateur (commande venturi-scheduler)
  runners/             un runner par plateforme (local, github)
  landing/ monitoring/ source/ tables/
                       interfaces (base.py) et leurs implémentations
  s3.py                stockage objet S3
  app/                 carte et supervision (commande venturi-map)
  core/                session Spark, contexte, lanceur, readers et writers, modèles
  schema/              schémas Spark déclarés, par zone
  pipeline/            pipelines, par zone, et leur registre
```

## Ajouter un pipeline

1. Déclarer la table dans `config/tables.yaml`, en suivant la
   [nomenclature](docs/adr/0002-nomenclature-des-tables.md).
2. Pour une source brute, déclarer le fichier dans `config/landing.yaml` et son
   schéma dans `src/venturi/schema/`.
3. Écrire une classe héritant de `Pipeline` dans `src/venturi/pipeline/<zone>/`,
   qui écrit avec `write_table`.
4. L'ajouter au registre `src/venturi/pipeline/registry.py`, puis à un job de
   `config/jobs.yaml`.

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
