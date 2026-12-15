# 0017 – Un runner par plateforme d'exécution, interfaces rangées par thème

- **Statut** : Remplacée par [0018](0018-simplification.md)
- **Date** : 2026-12-14
- **Remplace** : [ADR 0013](0013-ports-et-adaptateurs.md) (ports et adaptateurs choisis
  par `config/platform.yaml`), et la plateforme de l'[ADR 0016](0016-hebergement-github-actions-s3.md)
  (`config/platform.ci.yaml`, `VENTURI_PLATFORM`, `venturi-state`).

## Contexte

L'ADR 0013 avait organisé le code en ports et adaptateurs. Ce vocabulaire suppose un
domaine métier riche à protéger ; ici, le métier tient dans des fonctions `transform`
pures (DataFrame → DataFrame), et les quatre frontières sont techniques (HTTP,
landing, supervision, lecture des tables). Séparer `ports/` et `adapters/` éloignait
chaque interface de ses implémentations.

Le choix de la plateforme passait par un YAML (`platform.yaml`, `platform.ci.yaml`)
désigné par une variable d'environnement. Les deux fichiers recopiaient les mêmes
réglages, un modèle pydantic vérifiait leurs combinaisons, et ce qui distingue
vraiment GitHub Actions d'une VM (récupérer la supervision avant les jobs, la
renvoyer après) vivait à part, dans `venturi-state` et le workflow.

## Décision

- **Interfaces rangées par thème** : chaque dossier contient sa classe abstraite
  (`abc.ABC`) et ses implémentations.
  - `landing/` : `base.LandingStore`, `local.LocalLandingStore`, `s3.S3LandingStore` ;
  - `monitoring/` : `base.RunStore`, `sqlite.SqliteRunStore` ;
  - `source/` : `base.SourceClient`, `http.HttpSourceClient` ;
  - `tables/` : `base.TableReader`, `deltalake.DeltaLakeTableReader` ;
  - `s3.py` : réglages (`S3Settings`) et client du stockage objet, partagés par la
    landing, les tables, Spark et le runner GitHub.
- **Un runner par plateforme d'exécution** (`runners/`) :
  - `base.Runner` (ABC) exécute les pipelines et les jobs (`run_pipeline`,
    `run_job`), construit le `Context` et porte les réglages communs (HTTP,
    supervision, serveur, planificateur) en attributs de classe. Les composants sont
    créés au premier usage (`cached_property`) ;
  - chaque sous-classe dit où vivent la landing et les tables (`landing_store`,
    `table_reader`, `table_location`) et surcharge ses réglages :
    `local.LocalRunner` (poste, VM) et `github.GithubRunner` (GitHub Actions,
    Backblaze B2) ;
  - un runner par plateforme, pas par combinaison de réglages.
- **Choix par argument** : chaque commande (`venturi`, `venturi-scheduler`,
  `venturi-map`, `venturi-export`) accepte `--env local|github`, `local` par
  défaut, résolu par le dict explicite `runners.RUNNERS`. L'application et le
  planificateur obtiennent eux aussi leurs composants du runner.
- **Emplacement des tables sans état global** : le runner construit `context.tables`
  avec `table_path` résolu pour Spark (chemin local ou `s3a://`). `write_table` et
  `read_table` gardent leur signature (ADR 0008) et utilisent `table_path` tel quel.
  Le lecteur de l'application reçoit les tables brutes de `tables.yaml`, qu'il
  résout sous sa propre racine.
- **Session Spark** : `SparkProvider(app_name, s3)` reçoit les réglages S3 du runner.
- **Supervision sur une plateforme sans disque durable** :
  `Runner.monitoring_session()` encadre le processus ; vide par défaut, il récupère
  la base puis la renvoie dans `GithubRunner` (`push=False` pour la carte et
  l'export, qui ne font que lire). Il n'est ouvert que par le processus le plus
  externe : le planificateur lance ses jobs avec `--no-sync`. `venturi-state`
  disparaît.
- `pipeline/` n'importe que les `*/base.py` et le `Context`, jamais `runners/`.

## Conséquences

- `ports/`, `adapters/`, `bootstrap.py`, `core/runner.py`, `core/storage.py`,
  `state.py`, `config/platform*.yaml` et `PlatformModel` disparaissent. `config/` ne
  garde que les déclarations métier (tables, landing, jobs).
- Le workflow GitHub n'a plus que deux commandes : `venturi-scheduler --once --env
  github` puis `venturi-export _site --env github`.
- Changer un réglage technique (délai HTTP, bucket, port) se fait dans le runner,
  revu comme du code. Une nouvelle plateforme (Databricks) est un nouveau runner, avec
  une implémentation par thème si besoin.
- Dans `context.tables`, `table_path` est absolu (résolu) ; dans `tables.yaml`, il
  reste relatif au lac.
- Les tests remplacent le runner par une sous-classe de test sans Spark.

## Alternatives écartées

- **Garder ports et adaptateurs** : séparation par couche sans domaine à protéger.
- **Un YAML par environnement, ou des variables d'environnement** : duplication,
  validation croisée, choix caché hors de la commande.
- **Un objet environnement global lu par `write_table`** (première version de cette
  décision) : état global par processus, implicite pour les tests.
- **Récupérer la supervision dans chaque job** : un job lancé par le planificateur
  remplacerait la base que le planificateur a ouverte, et ses écritures seraient perdues.
