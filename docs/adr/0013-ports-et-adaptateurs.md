# 0013 – Ports et adaptateurs pour les systèmes externes

- **Statut** : Remplacée par [0017](0017-runners-par-plateforme.md)
- **Date** : 2026-12-05

## Contexte

Le projet passe d'un jeu de pipelines lancés à la main à une plateforme qui tourne
seule sur une VM : extraction d'API open data, supervision des runs, application
qui suit les tables sans redémarrer. Chacun de ces besoins touche un système
externe (réseau, disque, base de supervision, format Delta) qui changera le jour où
le projet ira sur Databricks (Volumes, tables système, Lakeflow Jobs).

L'[ADR 0008](0008-ecriture-des-tables-par-une-fonction.md) avait écarté une couche
« service » jugée disproportionnée pour un seul point de variation. Il y en a
désormais quatre, chacun à une frontière externe.

## Décision

- **Ports** (`src/venturi/ports/`) : des `typing.Protocol` sans dépendance technique.
  - `SourceClient` : récupérer le contenu brut d'une source (`fetch`).
  - `LandingStore` : déposer, lister et purger les fichiers bruts.
  - `RunStore` : historique des runs, sorties écrites et logs (ADR 0014).
  - `TableReader` : lire une table et sa version, pour l'application, sans Spark.
- **Adaptateurs** (`src/venturi/adapters/`) : une implémentation par technologie.
  - `HttpSourceClient` (urllib, délai, nouvelles tentatives, erreurs lisibles) ;
  - `LocalLandingStore` (disque de la VM, écriture atomique) ;
  - `SqliteRunStore` (fichier SQLite en mode WAL) ;
  - `DeltaLakeTableReader` (bibliothèque `deltalake`, delta-rs).
- **Choix par la config** : `config/platform.yaml` désigne l'adaptateur de chaque
  port. `src/venturi/bootstrap.py` est le seul module, avec les points d'entrée,
  qui importe `venturi.adapters`.
- **Injection par le `Context`** : un pipeline reçoit `source_client`,
  `landing_store` et `run` ; il ne connaît que les ports. La session Spark est
  créée à la demande (`SparkProvider`) et partagée par les pipelines d'un job.
- **Pas de port pour l'écriture Spark** : `read_table` / `write_table` restent la
  frontière vers Delta côté pipelines (ADR 0008), Spark étant déjà une abstraction
  du stockage. `write_table` renvoie le nombre de lignes écrites, lu dans
  l'historique Delta.

## Conséquences

- Passer sur Databricks revient à écrire un adaptateur par port (Volume pour la
  landing, table Delta ou tables système pour la supervision) et à changer
  `platform.yaml`, sans toucher aux pipelines.
- Les tests remplacent les adaptateurs par des faux sans Spark ni réseau.
- L'application ne démarre plus Spark : elle lit les tables en une seconde et les
  relit quand leur version change. `deltalake` et `pyarrow` deviennent des
  dépendances.
- Deux lecteurs Delta coexistent (Spark pour les pipelines, delta-rs pour
  l'application) : les tables doivent rester lisibles par delta-rs (protocole
  par défaut, sans fonctionnalité Delta exotique).

## Alternatives écartées

- **Une interface pour tout, y compris les transformations** : les `transform` sont
  déjà des fonctions pures DataFrame → DataFrame ; les envelopper n'apporte rien.
- **Fabriques par réflexion (nom de classe dans la config)** : un `match` explicite
  dans `bootstrap.py` reste lisible et vérifiable.
- **Garder Spark dans l'application** : 30 à 60 s de démarrage, et des données
  figées jusqu'au redémarrage, incompatibles avec un rafraîchissement horaire.
