# 0019 – Supervision en fichiers JSON Lines mensuels

- **Statut** : Proposée
- **Date** : 2026-12-15
- **Remplace en partie** : [0018](0018-simplification.md) (supervision en table Delta
  écrite avec `deltalake`).

## Contexte

L'ADR 0018 enregistrait les étapes exécutées dans une table Delta `monitoring/runs`,
écrite sans Spark par la bibliothèque `deltalake`. Au premier run sur Backblaze B2,
l'écriture a échoué : `deltalake` valide chaque version de table par une écriture
conditionnelle (en-tête HTTP `If-None-Match`), que B2 refuse par une erreur 501. La
bibliothèque ne sait pas s'en passer : avec l'écriture conditionnelle désactivée,
elle répond que l'opération n'est pas implémentée. Les tables de données ne sont pas
touchées : elles sont écrites par Spark, qui n'utilise pas cet en-tête.

## Décision

- Les étapes exécutées sont enregistrées dans **un fichier JSON Lines par mois**,
  `monitoring/runs/<année>-<mois>.jsonl`, une ligne par étape, avec les mêmes champs
  qu'avant (`execution_id`, `job`, `step`, `status`, `started_at`, `ended_at`, `rows`,
  `error`, `log_url`).
- Chaque exécution relit le fichier du mois, y ajoute ses lignes et le réécrit, avec
  `boto3` sur S3 (déjà utilisé par la landing) ou sur disque en local. C'est sûr
  parce qu'un seul écrivain tourne à la fois (ADR 0018).
- L'export lit les trois derniers mois, soit trois lectures au plus.
- La supervision reste écrite et lue sans Spark.

## Conséquences

- La supervision ne dépend plus du protocole de validation Delta ni de ce que le
  stockage sait faire au-delà de lire et d'écrire un objet.
- Une étape plus ancienne que trois mois n'apparaît plus dans l'onglet Supervision ;
  son fichier reste dans le lac.
- Le fichier du mois est réécrit en entier à chaque exécution : quelques mégaoctets
  en fin de mois pour un run par heure.
- Deux exécutions simultanées pourraient perdre les lignes de l'une : c'est déjà
  interdit pour les tables de données.

## Alternatives écartées

- **Écrire la table Delta avec Spark** : fonctionne sur B2, mais une étape qui fait
  tomber Spark ne serait plus enregistrée, et les tests de la supervision
  demanderaient Spark et les jars Delta.
- **Un fichier par exécution** : aucune réécriture, mais l'export devrait lire
  plusieurs centaines d'objets pour afficher quelques jours.
- **Un verrou externe pour `deltalake`** (DynamoDB) : un service de plus pour une
  table de quelques milliers de lignes.
