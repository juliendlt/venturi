# Décisions d'architecture (ADR)

Chaque fichier consigne une décision structurante : son contexte, ce qui a été
décidé, ses conséquences et les alternatives écartées.

| N° | Décision | Statut | Date |
|---|---|---|---|
| [0001](0001-configuration-des-tables-en-yaml.md) | Déclarer les tables dans un YAML validé par pydantic | Remplacée par 0018 | 2026-11-14 |
| [0002](0002-nomenclature-des-tables.md) | Nomenclature catalogue / schéma / table | Remplacée par 0018 | 2026-11-14 |
| [0003](0003-identifiant-logique-et-nom-physique.md) | Séparer l'identifiant logique du nom physique d'une table | Remplacée par 0018 | 2026-11-14 |
| [0004](0004-config-independante-du-service.md) | Garder la config indépendante de l'environnement et du service | Remplacée par 0018 | 2026-11-14 |
| [0005](0005-versionnement-des-donnees.md) | Versionner les données brutes et l'arborescence des zones | Acceptée | 2026-11-14 |
| [0006](0006-strategie-de-branches.md) | Structure sur `master`, évolutions sur des branches dédiées | Acceptée | 2026-11-14 |
| [0007](0007-schemas-bronze-en-chaine.md) | Schémas bronze déclarés en Python, toutes colonnes en chaîne | Acceptée | 2026-11-16 |
| [0008](0008-ecriture-des-tables-par-une-fonction.md) | Adapter l'écriture au service par une simple fonction | Remplacée par 0018 | 2026-11-16 |
| [0009](0009-transformations-silver.md) | Règles des transformations silver | Proposée | 2026-11-18 |
| [0010](0010-dimensions-gold.md) | Dimensions gold des parcs et des aérogénérateurs | Proposée | 2026-11-21 |
| [0011](0011-application-carte.md) | Application de carte : serveur standard et page Leaflet | Proposée, serveur remplacé par 0018 | 2026-11-21 |
| [0012](0012-agregats-gold-par-territoire.md) | Agrégats gold par région et par département | Proposée | 2026-11-21 |
| [0013](0013-ports-et-adaptateurs.md) | Ports et adaptateurs pour les systèmes externes | Remplacée par 0017 | 2026-12-05 |
| [0014](0014-jobs-et-supervision.md) | Jobs déclarés en config et supervision des runs | Remplacée par 0018 | 2026-12-05 |
| [0015](0015-sources-temps-reel.md) | Sources temps réel : RTE eco2mix, Open-Meteo et contours des régions | Proposée, points météo remplacés par 0018 | 2026-12-05 |
| [0016](0016-hebergement-github-actions-s3.md) | Hébergement : GitHub Actions, stockage objet S3 (Backblaze B2) et GitHub Pages | Proposée, planificateur remplacé par 0018 | 2026-12-06 |
| [0017](0017-runners-par-plateforme.md) | Un runner par plateforme d'exécution, interfaces rangées par thème | Remplacée par 0018 | 2026-12-14 |
| [0018](0018-simplification.md) | Un module par source et par couche, sans config des tables ni planificateur | Proposée, config TOML et `Settings` remplacés par 0021 | 2026-12-14 |
| [0019](0019-supervision-en-fichiers-mensuels.md) | Supervision en fichiers JSON Lines mensuels | Proposée | 2026-12-15 |
| [0020](0020-historisation-et-agregats-journaliers.md) | Historisation des silver temporels par fusion, agrégats gold journaliers | Proposée, bronze réécrit remplacé par 0021 | 2026-12-15 |
| [0021](0021-contextes-execution-tables-yaml-bronze-historise.md) | Contextes d'exécution par environnement, tables en YAML, bronze historisé | Proposée | 2026-12-17 |

## Ajouter une décision

1. Créer `NNNN-titre-court.md` avec le numéro suivant, sur le modèle des fichiers existants.
2. Ajouter la ligne correspondante dans le tableau ci-dessus.
3. Si elle remplace une décision existante, passer l'ancienne au statut
   « Remplacée par NNNN » sans la supprimer.
