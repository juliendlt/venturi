# 0018 – Simplification : un module par source et par couche, sans config des tables ni planificateur

- **Statut** : Proposée ; `config/venturi.toml`, `Settings`, `cli.py` et la table désignée
  par son chemin sont remplacés par [0021](0021-contextes-execution-tables-yaml-bronze-historise.md)
- **Date** : 2026-12-14
- **Remplace** : [0001](0001-configuration-des-tables-en-yaml.md) (tables en YAML),
  [0002](0002-nomenclature-des-tables.md) et [0003](0003-identifiant-logique-et-nom-physique.md)
  (nom à trois niveaux, identifiant logique distinct du nom physique),
  [0004](0004-config-independante-du-service.md) et [0008](0008-ecriture-des-tables-par-une-fonction.md)
  (config indépendante du service, `write_table`), [0014](0014-jobs-et-supervision.md)
  (jobs en config, planificateur, supervision SQLite), [0017](0017-runners-par-plateforme.md)
  (runners et interfaces) ; en partie [0011](0011-application-carte.md) (serveur de la
  carte), [0015](0015-sources-temps-reel.md) (points météo et dépôt des fichiers
  versionnés) et [0016](0016-hebergement-github-actions-s3.md) (planificateur en CI).

## Contexte

Le projet comptait trois YAML et leurs modèles pydantic, un registre de pipelines,
une classe par pipeline, quatre interfaces abstraites et leurs implémentations, deux
runners, un planificateur (service systemd ou `--once` en CI), une base SQLite de
supervision synchronisée avec S3, un serveur HTTP en plus de l'export statique, et
des branches Databricks jamais utilisées. Pour trois sources et seize étapes, cette
mécanique pesait plus que le métier, qui tient dans des fonctions `transform` pures.

Côté fonctionnel, l'extraction météo lisait le gold d'OREOL pour connaître les points
à interroger : une landing dépendait des données d'une autre source.

## Décision

- **Un module par source et par couche** : `sources/<source>/<couche>.py`
  (`landing`, `bronze`, `silver`, `gold`). Les métadonnées de la source (libellé,
  licence, seuil de fraîcheur) sont une dataclass `Source` dans
  `sources/<source>/__init__.py`.
- **Une étape est une fonction** `étape(ctx) -> lignes écrites`, nommée comme sa
  table ; son nom de supervision est `<source>.<couche>.<table>`, déduit du module.
  Les transformations restent des fonctions pures `transform(df…) -> df`, testées
  sans lac (ADR 0009, 0010 inchangés).
- **Une table est un chemin dans le lac** : `<couche>/<table>`
  (`silver/regional_energy`), lu et écrit par `ctx.read` / `ctx.write`. Plus de
  `tables.yaml`, de catalogue ni de nom physique distinct.
- **Un socle technique à part**, `core/` : réglages, contexte, landing, lac, Spark,
  HTTP et supervision, sans règle métier. À la racine du paquet restent `cli.py`,
  `jobs.py`, `sources/` et `site/`.
- **Un seul fichier de réglages**, `config/venturi.toml`, pour ce qu'on ajuste sans
  toucher au code : environnements S3, délais et reprises HTTP, fenêtre d'extraction,
  rétention de la landing, seuils de fraîcheur. Il est lu une fois par
  `core/settings.py` (`tomllib`, sans dépendance ni modèle) ; une clé absente fait
  échouer le démarrage. Les tables, les schémas et les jobs restent dans le code.
- **Deux environnements** déclarés dans ce fichier : `local` (dossier `data/`) et `github`
  (Backblaze B2). Le choix se fait par `--env`. `Settings.uri` donne l'emplacement
  d'un chemin ; c'est le seul endroit qui connaît le stockage.
- **Chaque table silver et gold déclare sa clé** à l'écriture
  (`ctx.write(df, table, key=[...])`) : une table vide, une clé absente ou en double
  fait échouer l'étape avant l'écriture. L'en-tête des CSV est comparé au schéma
  bronze.
- **Un seul écrivain sur S3** : les tables n'ont pas de verrou. Seul le workflow
  GitHub Actions, limité à une exécution à la fois, y écrit ; depuis un poste,
  `venturi run` sur S3 demande `--force`.
- **Les jobs sont des listes de fonctions** dans `jobs.py`. Une étape en échec arrête
  son job ; les suivantes sont enregistrées « non lancées ».
- **Plus de planificateur** : GitHub Actions planifie. Toutes les heures,
  `venturi run eco2mix weather` ; à chaque poussée sur `master` et à la demande,
  `venturi run` (tous les jobs, dont `oreol`, dont le registre ne change que par un
  commit). Puis `venturi export _site`, publié sur GitHub Pages.
- **Supervision** (stockage revu par l'[ADR 0019](0019-supervision-en-fichiers-mensuels.md) :
  fichiers JSON Lines mensuels, B2 refusant les écritures de `deltalake`) : une table Delta `monitoring/runs`, une ligne par étape (statut,
  début, fin, lignes, erreur résumée, lien vers les logs de GitHub Actions), écrite et
  lue avec `deltalake` sans Spark. Les logs détaillés restent dans GitHub Actions.
  L'onglet Supervision lit `api/monitoring.json`, produit par l'export.
- **Plus de serveur** : la carte n'existe qu'en site statique. En local :
  `venturi export _site` puis `python -m http.server -d _site`.
- **Les fichiers versionnés** (registre OREOL, contours) sont lus directement dans le
  dépôt : plus d'étape qui les recopie dans la landing.
- **La landing ne dépend d'aucune autre source** : la météo est demandée au centre
  géographique des 96 départements métropolitains, liste fixe versionnée
  (`sources/weather/department_centers.csv`). Les croisements entre sources se font
  en gold seulement.

## Conséquences

- Ajouter une source : un dossier sous `sources/`, ses étapes dans `jobs.py`, sa
  `Source` dans `SOURCES`. Rien à déclarer ailleurs.
- La météo ne couvre plus les départements d'outre-mer, et elle est mesurée au
  centre du département, plus au barycentre de ses aérogénérateurs. Les départements
  sans aérogénérateur ont une ligne météo, avec une puissance à zéro ; leur région
  vient de la liste des points, pas d'OREOL.
- La supervision ne connaît plus la fréquence ni la prochaine exécution des jobs, ni
  les runs interrompus : un run tué par GitHub n'écrit rien, ce que montre le
  retard de fraîcheur de la source.
- Les anciennes tables du lac (`bronze/odre_eco2mix_regional_tr`…) et la base SQLite
  de supervision sur S3 ne sont plus lues ; elles peuvent être supprimées.
- L'onglet Supervision n'est plus en direct : il montre l'état au dernier export.

## Alternatives écartées

- **Garder les YAML** : ils déclaraient des noms jamais renommés et demandaient un
  modèle pydantic par fichier ; un chemin écrit dans l'étape qui l'utilise se lit
  plus vite.
- **Garder le planificateur** : GitHub Actions planifie déjà ; le planificateur ne
  servait qu'à choisir les jobs dus à chaque heure.
- **Supervision en SQLite** : il fallait la télécharger puis la renvoyer sur S3 à
  chaque exécution, et gérer deux exécutions concurrentes. Une table Delta en ajout
  vit directement dans le lac.
- **Points météo tirés d'OREOL** (barycentre des aérogénérateurs) : plus précis pour
  le productible, mais rend l'extraction dépendante d'une autre source.
