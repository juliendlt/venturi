# 0021 – Contextes d'exécution par environnement, tables en YAML, bronze historisé

- **Statut** : Proposée
- **Date** : 2026-12-17 (stockage unique : 2026-12-18)
- **Remplace en partie** : [0018](0018-simplification.md) (`config/venturi.toml`,
  `Settings`, table désignée par son chemin, `cli.py`) et
  [0020](0020-historisation-et-agregats-journaliers.md) (bronze réécrit).

## Contexte

L'ADR 0018 avait réuni les réglages dans `config/venturi.toml` et l'emplacement des
données dans une classe `Settings`, que chaque client interrogeait à sa façon : la
landing par une fabrique (`make_landing`), Spark par `settings.s3`, la supervision et
l'export par des `if settings.s3 is None`. Seule la landing avait une interface et une
implémentation par stockage.

Le TOML mêlait deux choses : des emplacements (environnements S3) et des constantes
métier ou techniques (fenêtre d'extraction, seuils, délais HTTP) qui n'ont jamais été
ajustées sans toucher au code. À l'inverse, le chemin des tables était écrit en dur
dans chaque étape.

L'ADR 0020 avait historisé les silver temporels, mais laissé le bronze réécrit à
partir d'une landing purgée à trois jours : le lac ne gardait donc pas les données
brutes, et un silver ne pouvait pas être reconstruit après une correction de sa
transformation.

## Décision

- **Un `ExecutionContext` par environnement** (`core/context/`) : la classe abstraite
  `ExecutionContext` déclare deux clients, et chaque environnement les fournit :
  `LocalExecutionContext` (dossier `data/`) et `GithubExecutionContext` (Backblaze
  B2). `--env` choisit la classe dans `EXECUTION_CONTEXTS`. C'est le seul endroit qui
  sait où vivent les données.
  - `get_spark` : session Spark, avec ou sans accès `s3a://` (`core/spark/session.py`) ;
  - `get_storage` : `Storage` → `LocalStorage`, `S3Storage` (`core/storage/`).
- **Un seul client de stockage** : entre deux environnements, seul change l'endroit
  où sont les données. `Storage` donne l'emplacement d'un chemin à Spark
  (`spark_uri`) et à `deltalake` (`uri`, `storage_options`), qui lisent et écrivent
  les tables eux-mêmes. Il lit, écrit, liste et supprime aussi les fichiers écrits
  sans Spark (`read_file`, `write_file`, `list_files`, `delete_file`) : ceux de la
  landing, déposés tels que la source les envoie, et ceux de la supervision (ADR
  0019). La landing (`core/landing/files.py`), le lac (`core/spark/lake.py`) et la supervision
  (`core/monitoring/runs.py`) sont des fonctions qui reçoivent ce `Storage` et ne
  connaissent pas l'environnement. Les réglages S3 et le client boto3 sont dans
  `core/storage/s3.py`.
- **Le `Context` est une dataclass** (`spark`, `appName`, `storage`) construite par
  `ExecutionContext.configure()`. Il garde `read`, `write`, `merge` et gagne
  `append`. L'export ne demande que le stockage : il ne démarre pas Spark.
- **`core/` est rangé en sous-paquets** : `config`, `context`, `storage`, `landing`,
  `spark`, `monitoring`. Un client à plusieurs implémentations a un fichier `base.py`
  pour sa classe abstraite et un fichier par implémentation : `storage/base.py`,
  `storage/local.py`, `storage/s3.py`.
- **L'autorisation d'écrire dépend de l'environnement** :
  `ExecutionContext.may_write(force)`, toujours vrai en local, réservé à GitHub
  Actions ou à `--force` sur S3.
- **`config/venturi.toml` disparaît**. Les réglages S3 sont dans
  `GithubExecutionContext` ; les autres valeurs redeviennent des constantes, à côté du
  code qui les utilise (`http_client.py`, `sources/<source>/`, `site/`).
- **Les tables sont déclarées dans `config/tables.yaml`**, par couche, avec `path`
  (chemin dans le lac) et `version` (version du schéma). Le code désigne une table par
  son identifiant `<couche>.<table>` (`silver.regional_energy`), résolu par
  `core/config/tables.py` ; un identifiant absent du YAML fait échouer l'étape. Le fichier
  est lu avec `pyyaml` dans une dataclass `Table`, sans modèle pydantic ; une couche
  inconnue, un champ absent ou en trop fait échouer le chargement.
- **Le point d'entrée est `main.py`** (`venturi = "venturi.main:main"`).
- **Les bronze temporels sont historisés par ajout** (`ctx.append(df, table,
  key=["_source_file"])`) : `bronze.regional_energy` et `bronze.department_weather`
  reçoivent à chaque exécution les fichiers de la landing qu'ils ne contiennent pas
  encore. Les lignes en place ne sont jamais modifiées ; rejouer une exécution
  n'ajoute rien. Les bronze OREOL, lus dans des fichiers versionnés par git, restent
  réécrits.

## Conséquences

- Ajouter un environnement (Databricks, autre stockage) : une sous-classe
  d'`ExecutionContext` et, si besoin, une implémentation de `Storage`. Aucune étape ne
  change.
- La purge de la landing et les fichiers mensuels de supervision ne sont écrits
  qu'une fois, pour tous les stockages. L'interface de `Storage` est générique (des
  chemins et des octets) : le sens métier est dans les fonctions qui l'utilisent.
- Ajouter une table : une entrée dans `config/tables.yaml`, en plus de l'étape. Un
  test vérifie que chaque étape bronze, silver ou gold a sa table.
- Déplacer une table se fait dans le YAML. `version` est déclaratif : rien ne le lit
  encore pour migrer une table.
- Changer un bucket, un délai ou un seuil est une modification de code, relue comme
  telle.
- La session Spark démarre dès `configure()`, avant la première étape : un échec de
  démarrage arrête la commande sans ligne de supervision. Les tests des étapes sans
  Spark utilisent un `ExecutionContext` dont `get_spark` rend `None`.
- Le bronze garde les extractions qui se recouvrent : environ 55 000 lignes par jour
  pour eco2mix (fenêtre de 48 h rejouée chaque heure) et 2 300 pour la météo. Le
  silver relit tout le bronze avant sa fusion : à revoir si ce temps devient sensible
  (ne relire que les fichiers récents, ou réduire la fenêtre d'extraction).
- Un silver peut être reconstruit à partir du bronze. L'historique du bronze commence
  à la mise en service de l'ajout : les extractions purgées avant ne sont que dans le
  silver.
- Une colonne ajoutée à un bronze historisé est ajoutée à la table (`mergeSchema`).

## Alternatives écartées

- **Un client par usage et par stockage** (`Landing`, `Lake`, `RunStore`, chacun en
  version locale et S3) : première version de cette décision, abandonnée parce que
  neuf classes répétaient trois fois la même différence entre disque et S3.
- **Passer par `fsspec`** pour n'avoir aucune classe de stockage : une dépendance de
  plus, et Spark et `deltalake` demandent de toute façon des URI différentes
  (`s3a://`, `s3://`).
- **Garder le TOML pour les constantes** : deux fichiers de config, pour des valeurs
  qui ne changent qu'avec le code.
- **Session Spark créée à la première utilisation** : garde les étapes de landing
  sans Spark, mais le `Context` ne peut plus être une simple dataclass de clients.
- **Bronze historisé par fusion sur la clé métier** : volume borné, mais il faudrait
  dédoublonner en bronze, qui ne serait plus une copie fidèle des fichiers reçus.
- **Ne plus purger la landing** : le bronze relirait des milliers de fichiers à chaque
  heure (déjà écarté par l'ADR 0020).
