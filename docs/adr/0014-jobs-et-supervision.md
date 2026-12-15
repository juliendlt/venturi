# 0014 – Jobs déclarés en config et supervision des runs

- **Statut** : Remplacée par [0018](0018-simplification.md)
- **Date** : 2026-12-05

## Contexte

Les pipelines se lançaient un par un, chacun avec sa JVM Spark, sans trace hormis
la console. Sur la VM, la chaîne doit tourner seule (US-08), et l'onglet Supervision
doit montrer l'état de chaque pipeline, ses lignes écrites et ses logs (US-06,
US-07).

## Décision

- **Jobs** : `config/jobs.yaml` déclare des enchaînements nommés, avec leur
  fréquence `every_minutes` et la liste ordonnée de leurs pipelines. Un job par
  source, pour qu'une source en panne n'empêche pas les autres de se mettre à jour.
- **Exécution** : `venturi --job <job>` lance un job dans un seul processus et une
  seule session Spark ; `venturi --all` lance tous les jobs. Après un échec, les
  pipelines suivants du job sont enregistrés « non lancés » ; le code de sortie
  vaut 1. Un job est une chaîne linéaire : tous les pipelines qui suivent l'échec
  sont sautés, même ceux qui n'en dépendent pas (dans le job `oreol`, un échec de
  `bronze.wind_farm` saute aussi `bronze.wind_turbine`). Des branches
  indépendantes se déclarent en jobs séparés.
- **Planificateur** : `venturi-scheduler`, un service unique, relit `jobs.yaml` à
  chaque tour et lance les jobs dus dans un sous-processus, l'un après l'autre. La
  date du dernier lancement est lue dans la supervision : il reprend après un
  redémarrage, et passe en échec les runs restés « en cours ». Un job qui dépasse
  `job_timeout_minutes` est arrêté ; quand le processus d'un job se termine, ses
  runs encore « en cours » passent en échec.
- **Supervision** : chaque run de pipeline est enregistré par le lanceur
  (`Runner.run_pipeline`, `runners/base.py`, ADR 0017) dans le `RunStore` : statut, début, fin, job, machine, lignes
  écrites (`context.run.output`), message d'erreur résumé. Les logs des loggers
  `venturi.*` sont recopiés par un handler, secrets masqués.
- **Rétention** : les runs de plus de `retention_days` (30 jours) sont purgés par le
  planificateur, sauf les 10 derniers de chaque pipeline.
- **Déploiement** : deux services systemd (`deploy/`), le planificateur et
  l'application, redémarrés automatiquement.

## Conséquences

- Ajouter une source planifiée = ajouter un job dans un YAML, sans redémarrer le
  planificateur.
- Les tests vérifient que les jobs ne citent que des pipelines enregistrés, dans
  l'ordre des zones, et que chaque pipeline appartient à un job.
- La supervision ne fait jamais échouer un pipeline : une erreur d'écriture des
  logs est ignorée.
- Rien n'empêche de lancer à la main un job pendant que le planificateur lance le
  même : à éviter, deux JVM écriraient les mêmes tables.
- Les logs de Spark (JVM) ne sont pas dans la supervision, seulement ceux du code
  Python ; la trace Java complète reste dans le journal du service.

## Alternatives écartées

- **Un timer systemd ou une ligne cron par job** : les fréquences seraient hors de
  la config du projet, et il faudrait toucher la VM pour chaque nouveau job.
- **Airflow, Dagster** : un service et une base de plus à exploiter pour une
  dizaine de pipelines linéaires. Les jobs YAML se transposent directement en
  Lakeflow Jobs le jour du passage sur Databricks.
- **Logs dans des fichiers** : lisibles seulement sur la VM, alors que l'onglet
  Supervision doit les afficher par run.
