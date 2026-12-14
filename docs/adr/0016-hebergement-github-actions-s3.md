# 0016 – Hébergement : GitHub Actions, stockage objet S3 (Backblaze B2) et GitHub Pages

- **Statut** : Proposée ; plateforme (`platform.ci.yaml`, `VENTURI_PLATFORM`, `venturi-state`) remplacée par `GithubRunner` ([0017](0017-runners-par-plateforme.md))
- **Date** : 2026-12-06

## Contexte

La carte doit être visible publiquement, depuis un portfolio qui présentera
d'autres projets, sans coût d'hébergement. La VM prévue (`deploy/`) demande un
serveur allumé en permanence, son proxy HTTPS et son entretien. Les outils visés
sont ceux d'un data engineer : CI GitHub, stockage objet compatible S3, Delta Lake.

Les jobs ne tournent que quelques minutes par heure, et la carte ne fait que lire
des tables gold. Une machine permanente n'est donc pas nécessaire : il suffit de
lancer les jobs périodiquement et de publier le résultat.

## Décision

- **Exécution** : GitHub Actions (`.github/workflows/pipelines.yml`), toutes les
  heures, sur poussée vers `master` et à la demande. Le workflow lance
  `venturi-scheduler --once`, qui exécute les jobs dus selon `config/jobs.yaml`
  (ADR 0014). Une seule exécution tourne à la fois (`concurrency`). Le dépôt est
  public : les minutes d'Actions sont illimitées.
- **Plateforme** : `config/platform.ci.yaml`, choisi par la variable
  `VENTURI_PLATFORM`. Les pipelines ne changent pas ; seuls les adaptateurs changent
  (ADR 0013) :
  - `storage.lake: s3` : les tables Delta sont sous `s3a://<bucket>/<prefix>/`.
    Spark y accède par `hadoop-aws`, à la version de Hadoop embarquée par PySpark ;
    `write_table` et `read_table` résolvent l'emplacement par
    `core/storage.py`. La config des tables est inchangée (ADR 0008) ;
  - `storage.landing: s3` : `S3LandingStore` dépose les fichiers bruts sous
    `<prefix>/data/raw/`. Le pipeline `landing.versioned_files` y copie les
    fichiers versionnés (OREOL, contours) ; il ne fait rien sur la landing locale ;
  - l'application lit les tables avec `deltalake` (delta-rs) et les mêmes options S3.
- **Supervision** : la base SQLite est récupérée avant les jobs et renvoyée après
  (`venturi-state pull|push`, `monitoring.backup: s3`). Elle garde l'historique,
  les logs et la date du dernier lancement de chaque job. Le cron de GitHub
  Actions part en retard : `scheduler.grace_minutes` tolère une avance de 15 min
  sur `every_minutes`.
- **Stockage objet** : Backblaze B2, par son API compatible S3 (10 Go gratuits,
  sans carte bancaire). Les clés d'accès sont des secrets du dépôt
  (`B2_KEY_ID`, `B2_APPLICATION_KEY`), exposés en `AWS_ACCESS_KEY_ID` et
  `AWS_SECRET_ACCESS_KEY` ; aucune clé n'est dans la config. Passer à AWS S3 ou à
  un autre stockage compatible ne change que le bloc `storage.s3`.
- **Publication** : `venturi-export _site` écrit la page, ses fichiers et chaque
  réponse de l'API en fichiers JSON, aux mêmes chemins relatifs que le serveur
  (`api/regions.json`…). La supervision y est un instantané : derniers runs de
  chaque pipeline et détail des runs cités. Le dossier est publié sur GitHub Pages
  (`https://juliendlt.github.io/venturi/`) et intégré au portfolio
  (`juliendlt.github.io`). La page détecte le mode statique par `api/meta.json`.
- `venturi-map` et le déploiement sur VM restent possibles, sans changement, avec
  `config/platform.yaml`.

## Conséquences

- La carte publiée a jusqu'à une heure de retard sur les jobs, plus le retard du
  cron de GitHub : la supervision affiche la date de l'instantané.
- Les jobs de la CI partent d'une machine vierge : le premier lancement télécharge
  les jars Delta et `hadoop-aws` (mis en cache ensuite).
- GitHub désactive les workflows planifiés d'un dépôt public après 60 jours sans
  activité : un commit ou une relance manuelle les réactive.
- La rétention de la landing (`retention_days`) limite le volume sur B2 ; les
  anciennes versions des tables Delta ne sont pas nettoyées (pas de `VACUUM`) :
  à surveiller face au quota de 10 Go.
- Les tests restent sans réseau : les adaptateurs S3 sont testés avec un faux client.

## Alternatives écartées

- **VM gratuite (Oracle Cloud) et MinIO** : une machine à entretenir, et l'édition
  communautaire de MinIO est archivée depuis février 2026.
- **Cloudflare R2** : écarté par choix.
- **AWS S3** : offre gratuite limitée dans le temps (crédits sur six mois) ; reste
  la cible naturelle, à un changement de config près.
- **Commit des données dans le dépôt** : historique Git gonflé à chaque heure, et
  les tables Delta ne sont pas faites pour être versionnées.
- **Serveur Python hébergé (Render, Fly.io)** : mise en veille ou carte bancaire
  exigée ; un site statique suffit à une carte en lecture seule.
