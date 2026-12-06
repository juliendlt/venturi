# Backlog produit VENTURI

> Maintenu par le Product Owner. Le besoin métier de fond reste celui de la
> [note de cadrage](projet_VENTURI_cadrage.md) : ce backlog n'en est qu'une première
> itération, centrée sur l'open data accessible sans inscription.

## Vision produit

Une carte interactive des parcs éoliens français qui croise, au même endroit, ce qui
est installé (registre OREOL), ce qui est produit (RTE eco2mix) et le vent qui souffle
(Open-Meteo), avec la source et la fraîcheur de chaque chiffre. À côté, un onglet
« Supervision » montre comment ces données arrivent : chaque traitement, son état, sa
durée, ses logs. Le projet tourne seul sur une VM et sert de démonstration d'ingénierie
de données (médaillon, traçabilité, supervision) avant d'attaquer les pertes de
production du cadrage.

## Personas

| Persona | Origine | Ce qu'il attend de cette itération |
|---|---|---|
| **Recruteur / relecteur technique** | Portfolio | Comprendre en 2 minutes ce que fait le produit, voir des données réelles et récentes, constater que la chaîne est supervisée et traçable |
| **Ingénieur performance** | Cadrage | Situer la production éolienne réelle par rapport au parc installé et au vent, par région |
| **Asset manager** | Cadrage | Une vue consolidée de la puissance installée et du taux de charge par région |
| **Exploitant de la plateforme** (data engineer) | Portfolio | Savoir si les traitements ont tourné, combien de temps, avec quel résultat, et pourquoi un traitement a échoué |

## Stories

| ID | Titre | Persona | Priorité | Statut | Cadrage |
|---|---|---|---|---|---|
| US-01 | Carte des parcs et aérogénérateurs OREOL (bulles région → département → parcs → aérogénérateurs) | Recruteur, asset manager | Must | Livrée | – |
| US-02 | Couche production éolienne par région (choroplèthe RTE eco2mix) | Ingénieur performance | Must | Livrée | BF-07 (préfigure) |
| US-03 | Fiche région croisant puissance installée OREOL et production RTE | Asset manager | Must | Livrée | BF-07 (préfigure) |
| US-04 | Source et date de fraîcheur affichées pour chaque donnée | Recruteur, ingénieur performance | Must | Livrée | §11 Traçabilité |
| US-05 | Attribution des licences des sources | Recruteur | Must | Livrée | – |
| US-06 | Onglet Supervision : état des derniers runs par pipeline | Exploitant | Must | Livrée | §11 Traçabilité |
| US-07 | Logs consultables d'un run | Exploitant | Must | Livrée | – |
| US-08 | Exécution planifiée sur VM : un job enchaîne tous les pipelines | Exploitant, recruteur | Must | Livrée | §1 Type de traitement |
| US-09 | Couche vent par département (Open-Meteo) | Ingénieur performance | Should | Livrée | RG-05 (préfigure) |
| US-10 | Fraîcheur de chaque source dans la Supervision | Exploitant | Should | Livrée | BF-08 (préfigure) |
| US-11 | Erreurs visibles et données précédentes conservées en cas d'échec | Exploitant, recruteur | Should | Livrée | BF-08 (préfigure) |
| US-12 | Courbe des dernières 24 h de production d'une région | Ingénieur performance | Could | Livrée | BF-07 |
| US-13 | Intégrer le SCADA La Haute Borne et calculer la production attendue | Ingénieur performance | Could (plus tard) | À faire | BF-01, BF-02, BF-03, BF-08 |
| US-14 | Intégrer la réanalyse ERA5 comme vent de référence | Ingénieur performance | Could (plus tard) | À faire | BF-01, BF-09, RG-05 |
| US-15 | Valoriser les pertes au prix spot ENTSO-E | Asset manager | Could (plus tard) | À faire | BF-02, BF-06, RG-04 |

| US-16 | Navigation par niveaux au clic : régions → départements → parcs → éoliennes | Recruteur, asset manager, ingénieur performance | Must | Recettée | – (prolonge US-01, US-02, US-03, US-09) |

US-13 à US-15 sont la cible du cadrage ; elles sont repoussées parce qu'elles exigent
une inscription (ERA5, ENTSO-E) ou un volume lourd (SCADA), pas parce qu'elles valent
moins.

## Détail des stories Must et Should

### US-02 Couche production éolienne par région

En tant qu'ingénieur performance, je veux voir sur la carte la production éolienne
actuelle de chaque région, colorée selon son taux de charge, afin de repérer d'un coup
d'œil les régions où le parc produit beaucoup ou peu par rapport à sa capacité.

- [ ] Une couche « Production éolienne (RTE) » s'active et se désactive depuis la carte, sans masquer la couche OREOL.
- [ ] Chaque région métropolitaine couverte par eco2mix est colorée selon son taux de charge éolien (%), avec une légende graduée en %.
- [ ] Au survol ou au clic d'une région : production éolienne (MW), taux de charge (%), taux de couverture (%), et l'horodatage du quart d'heure affiché (heure de Paris).
- [ ] Une région sans donnée RTE (par exemple la Corse) est affichée en gris avec la mention « donnée non disponible », jamais à 0.
- [ ] Le taux de charge affiché est celui publié par RTE (`tch_eolien` = production / capacité installée RTE) et le libellé le précise.

### US-03 Fiche région croisant les sources

En tant qu'asset manager, je veux une fiche par région qui met côte à côte la puissance
installée du registre OREOL et la production mesurée par RTE, afin d'estimer le
facteur de charge réel et de voir où les deux sources divergent.

- [ ] Le clic sur une région ouvre une fiche avec : puissance installée OREOL (MW), nombre de parcs et d'aérogénérateurs, production éolienne RTE (MW), consommation (MW).
- [ ] La fiche affiche deux facteurs de charge, clairement libellés : celui de RTE (`tch_eolien`) et celui recalculé « production RTE / puissance installée OREOL » (%).
- [ ] Chaque chiffre porte sa source (OREOL ou RTE eco2mix) et sa date.
- [ ] Un écart de plus de 20 % entre les deux facteurs de charge est signalé par une mention explicative (périmètres de recensement différents), sans bloquer l'affichage.
- [ ] Les 12 régions métropolitaines d'eco2mix trouvent leur correspondance OREOL : aucune fiche « région inconnue ».

### US-04 Source et date de fraîcheur affichées

En tant que recruteur, je veux voir d'où vient chaque chiffre et de quand il date,
afin de faire confiance aux données présentées.

- [ ] Toute fiche ou info-bulle cite la source de chaque valeur (OREOL, RTE eco2mix, Open-Meteo).
- [ ] Toute valeur temps réel affiche l'horodatage de la mesure, pas celui du chargement de la page.
- [ ] Une donnée dont la mesure date de plus de 2 heures (RTE, Open-Meteo) est signalée « donnée ancienne ».
- [ ] La date de la dernière extraction du registre OREOL est visible.

### US-05 Attribution des licences

En tant que recruteur, je veux voir les licences des sources, afin de constater que le
projet respecte les conditions de réutilisation de l'open data.

- [ ] Le bandeau d'attribution de la carte cite OpenStreetMap, OREOL, RTE eco2mix via ODRÉ (Licence Ouverte Etalab 2.0), Open-Meteo (CC BY 4.0) et france-geojson.
- [ ] Chaque mention renvoie vers la page de la source ou de la licence.
- [ ] L'attribution reste visible quelle que soit la couche affichée et sur l'onglet Supervision.

### US-06 Onglet Supervision : état des derniers runs

En tant qu'exploitant de la plateforme, je veux un onglet « Supervision » à côté de la
carte qui liste les traitements et leur dernier passage, afin de savoir en un coup
d'œil si la chaîne de données est saine.

- [ ] Un onglet « Supervision » est accessible depuis la carte, et inversement, sans recharger l'application.
- [ ] Il liste chaque pipeline du registre, groupé par zone (bronze, silver, gold), avec pour son dernier run : statut (succès, échec, en cours), début, durée, lignes écrites.
- [ ] Un statut en échec est visuellement distinct (couleur et libellé) d'un succès.
- [ ] Un pipeline jamais lancé apparaît avec le statut « jamais exécuté ».
- [ ] L'historique des 10 derniers runs d'un pipeline est consultable.

### US-07 Logs consultables d'un run

En tant qu'exploitant, je veux ouvrir les logs d'un run depuis la Supervision, afin de
comprendre ce qui s'est passé sans me connecter à la VM.

- [ ] Un clic sur un run affiche ses logs horodatés, du lancement à la fin.
- [ ] Pour un run en échec, le message d'erreur est visible sans faire défiler tout le log.
- [ ] Les logs d'un run sont toujours consultables après le run suivant (au moins les 10 derniers par pipeline).
- [ ] Aucun secret (jeton, mot de passe) n'apparaît dans les logs affichés.

### US-08 Exécution planifiée sur VM

En tant qu'exploitant, je veux qu'un job planifié enchaîne tous les pipelines dans le
bon ordre sur la VM, afin que la carte reste à jour sans intervention manuelle.

- [ ] Une seule commande, documentée dans le README, lance l'enchaînement complet bronze → silver → gold pour toutes les sources.
- [ ] La liste et l'ordre des pipelines du job sont décrits dans un fichier de configuration, pas dans le code.
- [ ] Le job tourne automatiquement à une fréquence adaptée à la source (par exemple RTE et Open-Meteo toutes les heures, OREOL une fois par jour), visible dans la configuration.
- [ ] Si un pipeline échoue, ceux qui en dépendent ne sont pas lancés et apparaissent comme « non lancé » dans la Supervision ; les autres sources continuent.
- [ ] Après un redémarrage de la VM, le job reprend sans action manuelle.

### US-09 Couche vent par département

En tant qu'ingénieur performance, je veux voir le vent actuel dans chaque département
qui a des éoliennes, afin de relier la production régionale aux conditions de vent.

- [ ] Une couche « Vent (Open-Meteo) » s'active depuis la carte et affiche, pour chaque département ayant au moins un aérogénérateur, une flèche orientée selon la direction du vent.
- [ ] Au clic : vent à 10 m et à 100 m (m/s), rafales (m/s), direction (degrés et point cardinal), température (°C), heure de la mesure.
- [ ] La fiche précise que la mesure est un modèle météo au centre du département, pas une mesure au mât des parcs.
- [ ] La couleur de la flèche suit la vitesse à 100 m, avec une légende en m/s.

### US-10 Fraîcheur de chaque source dans la Supervision

En tant qu'exploitant, je veux voir la date des données les plus récentes de chaque
source, afin de distinguer un traitement qui tourne d'une source qui ne publie plus.

- [ ] La Supervision affiche, par source (OREOL, RTE eco2mix, Open-Meteo, contours des régions), la date de la donnée la plus récente chargée et la date du dernier chargement réussi.
- [ ] Un seuil de fraîcheur par source est défini en configuration ; une source au-delà de son seuil est signalée « en retard ».
- [ ] Le nombre de lignes de la dernière extraction de chaque source est affiché.

### US-11 Erreurs visibles et données conservées

En tant que recruteur, je veux que la carte reste utilisable quand une source est
indisponible, afin que la démonstration ne casse pas à cause d'un tiers.

- [ ] Quand une API source est injoignable, le run est marqué en échec avec un message lisible (« RTE eco2mix injoignable », pas une trace brute seule).
- [ ] La carte continue d'afficher les dernières données valides, avec leur date réelle et la mention « donnée ancienne ».
- [ ] Une réponse vide ou incomplète d'une source ne remplace pas les données précédentes ; le run le signale en avertissement.
- [ ] La Supervision affiche un résumé des erreurs des dernières 24 heures.

### US-16 Navigation par niveaux au clic

En tant que visiteur de la carte (recruteur, asset manager, ingénieur performance), je
veux descendre d'un niveau à chaque clic (région, département, parc, éolienne) avec un
zoom automatique, afin de comprendre la carte sans mode d'emploi et de situer la
puissance installée, la production et le vent à l'échelle voulue.

Niveau 1, régions
- [ ] Les régions sont dessinées par leur contour, sans artefact (pas de trait parasite, de trou ni de région tronquée, y compris Corse et régions à îles) ; le défaut de contour actuel est corrigé et vérifié sur les 13 régions métropolitaines.
- [ ] Au centre de chaque région, 3 infos : puissance installée (MW, OREOL), nombre d'éoliennes (OREOL), taux de charge éolien actuel (%, RTE `tch_eolien`). Sans donnée RTE (Corse) : « n.d. », jamais 0.
- [ ] La région reste colorée selon le taux de charge RTE (choroplèthe US-02), avec sa légende, horodatage et source.

Niveau 2, départements
- [ ] Un clic sur une région zoome sur son emprise et affiche les contours de ses seuls départements (contours france-geojson, Licence Ouverte Etalab, attribution ajoutée).
- [ ] Au centre de chaque département, 3 infos : puissance installée (MW), nombre d'éoliennes, vent à 100 m (m/s, Open-Meteo, heure de la mesure). Pas de taux de charge : RTE ne le publie pas par département.
- [ ] Le vent (US-09) n'apparaît qu'à ce niveau : couleur des départements selon le vent à 100 m, flèche orientée dans l'étiquette ; le détail (10 m, rafales, température, régime) est dans le panneau au niveau département.

Niveau 3 et 4, parcs puis éoliennes
- [ ] Un clic sur un département zoome sur ses parcs : un marqueur par parc, avec nom, puissance (MW) et nombre d'éoliennes au clic.
- [ ] Un clic sur un parc zoome sur ses éoliennes : un marqueur par aérogénérateur, avec constructeur, modèle et puissance unitaire (MW) quand OREOL les renseigne.

Retour et repères
- [ ] Un fil d'Ariane cliquable (France › région › département › parc) est visible en permanence ; chaque segment ramène à ce niveau avec le zoom correspondant.
- [ ] Un bouton « Retour » remonte d'un niveau ; un clic sur le fond de carte hors région fait de même.
- [ ] Le zoom manuel (molette, boutons +/−) reste libre et le niveau affiché suit le zoom (dézoomer sous le seuil remonte d'un niveau et met le fil d'Ariane à jour).
- [ ] Le niveau affiché ne mélange jamais deux niveaux de bulles.

Couches existantes
- [ ] La fiche région (US-03) n'ouvre plus au clic : elle est affichée directement dans le panneau au niveau région ; contenu inchangé.
- [ ] Les puissances affichées comme « en exploitation » ne comptent que les parcs en exploitation (`operating_capacity_mw`) ; un total tous états est libellé « recensé ».
- [ ] Le vent n'est visible qu'au niveau départements ; la choroplèthe RTE qu'au niveau régions ; plus d'interrupteur de couches à manipuler pour la navigation.
- [ ] Chaque niveau affiche la source et la date de fraîcheur de ses chiffres (US-04) et l'attribution reste visible (US-05).
- [ ] Les chiffres du centre proviennent de gold.agg_wind_turbine_region et agg_wind_turbine_department (pas de recalcul côté navigateur) ; la somme des départements d'une région égale le total région.

Recette du 2026-12-05 : seconde recette sans non-conformité, 4 points à vérifier en navigateur, voir `docs/recette/US-16.md`.
Vérification en navigateur par le propriétaire du produit le 2026-12-06 : conforme, story « Recettée ».

## Décision PO

**Accepté** : US-02 à US-11 pour cette itération, sur les sources OREOL, RTE eco2mix,
Open-Meteo et france-geojson, toutes sans clé d'API et sous licence ouverte.

**Reporté** : US-12 (confort) ; US-13 à US-15 (SCADA, ERA5, ENTSO-E), cible du cadrage,
à reprendre une fois la plateforme supervisée en place.

**Refusé** : toute source sans lien avec l'éolien, et toute donnée simulée non signalée
comme telle.

**Ordre de réalisation recommandé** :

1. **US-06 + US-07** (Supervision, runs et logs) sur les pipelines OREOL existants : le
   socle de traçabilité doit exister avant d'ajouter des sources.
2. **US-08** (job planifié) : la chaîne OREOL tourne seule sur la VM.
3. **US-02** (production RTE par région) avec **US-04** et **US-05** livrées dans la
   même story : aucune nouvelle couche sans source, date et licence.
4. **US-03** (fiche région croisée) : la valeur visible du croisement des sources.
5. **US-09** (vent par département).
6. **US-10** puis **US-11** (fraîcheur et robustesse).

**Prochaine story à traiter** : US-06.
