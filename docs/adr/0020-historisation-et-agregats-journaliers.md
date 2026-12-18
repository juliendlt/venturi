# 0020 – Historisation des silver temporels par fusion, agrégats gold journaliers

- **Statut** : Proposée ; le bronze réécrit et les seuils en TOML sont remplacés par
  [0021](0021-contextes-execution-tables-yaml-bronze-historise.md)
- **Date** : 2026-12-15
- **Complète** : [0018](0018-simplification.md) (écriture des tables), [0012](0012-agregats-gold-par-territoire.md)
  (agrégats gold).

## Contexte

Chaque table était réécrite en entier à partir de la landing, purgée au bout de trois
jours : le lac ne gardait que quelques jours d'eco2mix et de météo. L'onglet
Historique (US-17) suit des KPI dans le temps, et l'analyse des pertes du cadrage
demande de comparer des périodes.

## Décision

- **Les silver temporels sont historisés par fusion** (`ctx.merge(df, table, key)`,
  un `MERGE` Delta) : `silver/regional_energy` par `(region_code, measured_at)` et
  `silver/department_weather` par `(department_code, observed_at)`. Une mesure connue
  est mise à jour, une nouvelle ajoutée, les autres gardées. Rejouer une exécution
  ne change rien. `transform` reste une fonction pure ; seule l'écriture change.
- **La landing et le bronze ne changent pas** : fichiers purgés à trois jours, bronze
  réécrit. L'historique vit dans le silver.
- **Les faits gold restent réécrits en entier** à partir du silver : quelques
  milliers de lignes par jour, sans logique incrémentale à maintenir.
- **Quatre agrégats gold journaliers**, réécrits à chaque exécution :
  `gold/regional_energy_daily` et `gold/national_energy_daily` (eco2mix),
  `gold/regional_weather_daily` et `gold/national_weather_daily` (météo). Un jour est
  un jour calendaire à Paris. Chaque ligne porte `is_complete` : le jour compte assez
  de mesures (seuils dans `config/venturi.toml`) pour être comparé aux autres.
- **Les valeurs nationales sont recalculées à partir des sommes**, pas des moyennes de
  pourcentages régionaux. Le vent moyen pondère chaque département par sa puissance
  en exploitation OREOL.
- **Le site ne relit pas l'historique pour la carte** : l'export filtre les faits sur
  les sept derniers jours, et l'onglet Historique lit les agrégats journaliers
  (`api/history.json`, construit par `site/history.py`).
- **Rattrapage de l'historique eco2mix** : la variable `ECO2MIX_LOOKBACK_HOURS`
  élargit la fenêtre d'extraction le temps d'une exécution (champ du lancement manuel
  du workflow). La fusion intègre ces mesures sans doublon.

## Conséquences

- Le silver grandit d'environ 1 150 lignes par jour pour eco2mix et 2 300 pour la
  météo. Les faits gold et les agrégats sont recalculés sur tout l'historique à
  chaque heure : à revoir si ce temps devient sensible.
- Une colonne ajoutée à un silver historisé est ajoutée à la table
  (`withSchemaEvolution`) ; les lignes anciennes la gardent à null. Renommer ou
  retyper une colonne demande de réécrire la table.
- La puissance OREOL d'aujourd'hui est appliquée à tout le passé : la puissance
  installée d'une date passée n'est pas connue. Les facteurs de charge OREOL anciens
  sont donc approchés.
- L'historique météo commence à la mise en service de la fusion ; rien n'est
  reconstitué.
- Les fichiers Delta remplacés par les fusions s'accumulent : il n'y a pas encore de
  `VACUUM`.

## Alternatives écartées

- **Ne plus purger la landing et tout relire** : simple, mais le bronze relirait des
  milliers de fichiers à chaque heure.
- **Fusion aussi en gold** : il faudrait recalculer seulement les jours touchés ; le
  volume ne le justifie pas.
- **Agrégats calculés par l'export, en Python** : les chiffres affichés ne seraient
  plus des tables du lac, ni testés avec les transformations.
