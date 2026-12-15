# 0015 – Sources temps réel : RTE eco2mix, Open-Meteo et contours des régions

- **Statut** : Proposée ; points météo et dépôt des fichiers versionnés remplacés par [0018](0018-simplification.md)
- **Date** : 2026-12-05

## Contexte

La carte ne montrait que le registre OREOL : ce qui est installé. Le backlog
(US-02, US-03, US-09) demande ce qui est produit et le vent qui souffle, par région
et par département, avec source, date et licence. Les sources du cadrage (SCADA,
ERA5, ENTSO-E) exigent une inscription ou des volumes lourds ; elles restent la
cible suivante.

## Décision

- **Sources retenues**, sans clé d'API et sous licence ouverte :
  - RTE eco2mix régional temps réel, via l'API d'ODRÉ (Licence Ouverte Etalab 2.0) :
    production par filière, consommation, taux de couverture et de charge éolien,
    par région et par quart d'heure ;
  - Open-Meteo (CC BY 4.0) : vent à 10 m et 100 m, rafales, direction et
    température, au centre des aérogénérateurs de chaque département ;
  - contours simplifiés des régions (france-geojson), fichier statique versionné
    dans `data/raw/geo/`, servi tel quel à la carte.
- **Landing** : l'extraction est déclarée dans `config/landing.yaml` (bloc
  `extract` : adaptateur, URL, paramètres, rétention) et faite par un pipeline
  `landing.<clé>` via les ports `SourceClient` et `LandingStore` (ADR 0013). Chaque
  extraction dépose un fichier horodaté ; les fichiers de plus de `retention_days`
  sont purgés. Une réponse vide ne dépose rien (les données précédentes restent).
- **Open-Meteo** : une requête pour tous les départements. Le fichier déposé est en
  JSON Lines : chaque ligne associe le point interrogé à la réponse brute, seule
  façon de savoir à quel département correspond une réponse. Les dates sont
  demandées en secondes Unix pour éviter toute ambiguïté de fuseau.
- **Bronze** : relit tous les fichiers de la landing en annule et remplace, toutes
  valeurs en chaîne (ADR 0007), plus la colonne technique `_source_file`
  (`_metadata.file_path`).
- **Silver** : un `select` typé (ADR 0009), puis un dédoublonnage par fenêtre qui
  garde, pour une même clé (région ou département, horodatage), l'extraction la
  plus récente. Les quarts d'heure à venir, publiés vides par RTE, sont écartés.
- **Gold** :
  - `fact_regional_energy_15min` croise la production RTE et la puissance en
    exploitation OREOL : deux taux de charge (celui de RTE, et production RTE /
    puissance OREOL) et leur écart relatif, qui mesure la différence de périmètre
    entre les sources ;
  - `fact_department_weather_15min` ajoute au vent la puissance en exploitation du
    département et un régime de production attendu (seuils typiques de démarrage,
    de puissance nominale et de coupure, RG-01 du cadrage).
- **Jobs** : un job par source, toutes les heures (`eco2mix`, `weather`), en plus du
  job quotidien `oreol`. Le job `weather` dépend des centres de départements du job
  `oreol`.

## Conséquences

- L'historique conservé est la fenêtre de rétention de la landing (3 jours) : assez
  pour la carte et une courbe de 24 h, pas pour une analyse longue. Passer le bronze
  en ajout incrémental sera nécessaire pour un historique.
- Les seuils de régime sont génériques ; une analyse par modèle d'éolienne demandera
  la courbe de puissance constructeur (cadrage, §8.1).
- Le vent Open-Meteo est un modèle au centre du département, pas une mesure au mât :
  l'application le dit.
- La Corse n'est pas couverte par eco2mix régional : elle apparaît sans donnée.
- La production éolienne régionale de RTE inclut probablement les parcs en mer
  (Pays de la Loire, Bretagne, Normandie), absents du registre terrestre OREOL :
  l'écart entre les deux taux de charge y est en partie structurel, et la fiche
  région le dit.
- La fraîcheur d'une source se juge sur sa donnée la plus récente
  (`freshness_column` de `landing.yaml`), pas sur la date d'extraction : une source
  qui ne publie plus est signalée en retard même si l'extraction réussit.

## Alternatives écartées

- **Une requête Open-Meteo par parc** (environ 2 500 points, chaque heure) :
  au-delà du quota gratuit, et le vent varie peu à l'échelle d'un parc pour une
  carte nationale.
- **Bronze en ajout incrémental** : demande une gestion des fichiers déjà lus
  (checkpoint, Auto Loader) disproportionnée pour 3 jours d'historique.
- **Contours des régions par un pipeline et une table** : la géométrie n'a pas
  d'usage analytique ici ; un fichier statique versionné suffit.
