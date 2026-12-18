# Architecture de VENTURI

Ce document décrit l'architecture du projet et le parcours des données, de la source
jusqu'à la carte. Les choix qui la fondent sont dans les [ADR](adr/README.md),
notamment l'[ADR 0018](adr/0018-simplification.md) pour la structure du code ; le
besoin métier est dans la [note de cadrage](projet_VENTURI_cadrage.md).

1. [Vue d'ensemble](#1-vue-densemble)
2. [Code](#2-code)
3. [Lignage des données](#3-lignage-des-données)
4. [Déroulé d'une exécution](#4-déroulé-dune-exécution)
5. [Utilisation des données](#5-utilisation-des-données)
6. [Catalogue des tables](#6-catalogue-des-tables)

## 1. Vue d'ensemble

Les jobs ne tournent que quelques minutes par heure, et la carte ne fait que lire des
tables gold : aucune machine permanente n'est nécessaire. GitHub Actions lance les
jobs sur une machine vierge ; les données qui doivent survivre d'une exécution à
l'autre (landing, tables Delta, supervision) sont sur Backblaze B2, par son API
compatible S3. Le résultat est publié en site statique sur GitHub Pages
([ADR 0016](adr/0016-hebergement-github-actions-s3.md)).

```mermaid
flowchart LR
    classDef gh fill:#eceff1,stroke:#24292f,color:#24292f
    classDef s3 fill:#fdecea,stroke:#c62828,color:#4a1010
    classDef web fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45

    subgraph EXT["Sources externes"]
        RTE["RTE eco2mix régional<br/><i>API CSV (ODRÉ)</i>"]
        OM["Open-Meteo<br/><i>API JSON</i>"]
    end

    subgraph REPO["Dépôt GitHub"]
        CODE["Code"]
        RAW["data/raw<br/>OREOL et contours<br/><i>versionnés</i>"]
    end

    subgraph GHA["GitHub Actions : pipelines.yml"]
        RUN["venturi run …<br/>Spark local + Delta"]:::gh
        EXP["venturi export _site<br/>deltalake, sans Spark"]:::gh
    end

    subgraph B2["Backblaze B2 : s3://venturi-lake/venturi/data"]
        LAND[("raw/<br/>extractions horodatées")]:::s3
        LAKE[("bronze · silver · gold<br/>tables Delta")]:::s3
        MON[("monitoring/runs/<br/>JSON Lines, un fichier par mois")]:::s3
    end

    PAGES["GitHub Pages<br/>carte et supervision"]:::web

    RTE & OM -- "HTTP" --> RUN
    RAW --> RUN
    RUN -- "dépose" --> LAND
    LAND -- "relit" --> RUN
    RUN -- "écrit" --> LAKE
    RUN -- "une ligne par étape" --> MON
    LAKE & MON --> EXP
    RAW -- "contours" --> EXP
    EXP -- "_site/ : page + api/*.json" --> PAGES
```

| Déclencheur | Commande | Jobs |
|---|---|---|
| Toutes les heures (cron `17 * * * *`) | `venturi run eco2mix weather --env github` | sources temps réel |
| Poussée sur `master`, lancement manuel | tests (`ci.yml`), puis `venturi run --env github` | tous, dont `oreol` (fichiers versionnés, modifiés par un commit) |
| Après les jobs, même en échec | `venturi export _site --env github` | – |

En local, les mêmes commandes sans `--env` écrivent sous `data/` ; le site se
regarde avec `python -m http.server -d _site`.

## 2. Code

```mermaid
flowchart TB
    classDef core fill:#ede7f6,stroke:#5e35b1,color:#24123f
    classDef src fill:#fff3c4,stroke:#c9a227,color:#3d3000
    classDef site fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45

    CLI["main.py<br/>venturi run / export"]:::core
    JOBS["jobs.py<br/>JOBS : listes d'étapes, run_job"]:::core
    CTX["core/context/context.py<br/>Context : spark, storage, read, write, append, merge"]:::core
    CONF["config/tables.yaml<br/>tables : path, version"]:::core
    SET["core/context/<br/>ExecutionContext : local / github<br/>get_spark, get_storage"]:::core
    MONI["core/monitoring/runs.py<br/>monitoring/runs"]:::core
    LIB["core/ : storage/ · landing/<br/>spark/ · config/"]:::core

    subgraph SOURCES["sources/&lt;source&gt;/"]
        L["landing.py"]:::src
        B["bronze.py"]:::src
        S["silver.py"]:::src
        G["gold.py"]:::src
    end

    SITE["site/<br/>export, datasets, supervision, static/"]:::site

    CLI --> JOBS --> SOURCES
    CLI --> MONI
    CLI --> SITE
    CLI --> SET --> CTX
    SOURCES --> CTX --> CONF
    SET --> LIB
    SITE --> SET
    SITE --> CONF
    SITE --> MONI
```

- **Une étape** est une fonction `étape(ctx) -> lignes écrites`, nommée comme sa
  table, dans `sources/<source>/<couche>.py`. Son nom de supervision est
  `<source>.<couche>.<table>`.
- **Une transformation** est une fonction pure `transform(df…) -> df`, à côté de son
  étape, testée sans lac.
- **Le `Context`** donne à l'étape la session Spark, le stockage, et `read(table)` /
  `write(df, table)` / `append` / `merge` pour les tables Delta, désignées par leur
  identifiant `<couche>.<table>` ; leur chemin et leur version sont dans
  `config/tables.yaml`.
- **`core/`** regroupe le socle technique (réglages, contexte, stockage, landing, lac,
  Spark, HTTP, supervision), sans règle métier.
- **`core/context/`** est le seul endroit qui sait où sont les données : un
  `ExecutionContext` par environnement (`data/` pour `local`,
  `s3://venturi-lake/venturi/data/` pour `github`) fournit la session Spark et le
  stockage (`Storage`, `core/storage/`), et construit le `Context`. La landing, le
  lac et la supervision sont des fonctions qui reçoivent ce stockage (ADR 0021).

## 3. Lignage des données

Chaque source suit la même chaîne : landing → bronze → silver → gold. Le gold des
sources temps réel est croisé avec le gold OREOL, ce qui donne les indicateurs propres
au projet. Aucune landing ne lit le lac.

```mermaid
flowchart LR
    classDef raw fill:#eceff1,stroke:#607d8b,color:#263238
    classDef bronze fill:#f3e0d0,stroke:#a0522d,color:#3e2010
    classDef silver fill:#e8eaf0,stroke:#7a869a,color:#20242c
    classDef gold fill:#fff3c4,stroke:#c9a227,color:#3d3000
    classDef app fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45

    subgraph RAW["Fichiers bruts"]
        R1["data/raw/oreol/wind_farm<br/>CSV versionné"]:::raw
        R2["data/raw/oreol/wind_turbine<br/>CSV versionné"]:::raw
        R3["raw/odre/eco2mix_regional<br/>CSV horodaté, 3 j"]:::raw
        R4["raw/open_meteo/department_weather<br/>JSONL horodaté, 3 j"]:::raw
        R5["data/raw/geo<br/>GeoJSON versionnés"]:::raw
        C["department_centers.csv<br/>96 départements"]:::raw
    end

    subgraph BRONZE["Bronze : texte brut + _source_file"]
        B1["bronze/wind_farm"]:::bronze
        B2["bronze/wind_turbine"]:::bronze
        B3["bronze/regional_energy"]:::bronze
        B4["bronze/department_weather"]:::bronze
    end

    subgraph SILVER["Silver : typé, renommé, dédoublonné"]
        S1["silver/wind_farm"]:::silver
        S2["silver/wind_turbine<br/>Lambert-93"]:::silver
        S3["silver/regional_energy<br/>historisé par fusion"]:::silver
        S4["silver/department_weather<br/>historisé par fusion"]:::silver
    end

    subgraph GOLD["Gold : prêt pour la carte"]
        G1["gold/wind_farm"]:::gold
        G2["gold/wind_turbine<br/>WGS84"]:::gold
        G3["gold/wind_turbine_department"]:::gold
        G4["gold/wind_turbine_region"]:::gold
        G5["gold/regional_energy"]:::gold
        G6["gold/department_weather"]:::gold
        G7["gold/regional_energy_daily<br/>gold/national_energy_daily"]:::gold
        G8["gold/regional_weather_daily<br/>gold/national_weather_daily"]:::gold
    end

    R1 --> B1 --> S1
    R2 --> B2 --> S2
    R3 --> B3 --> S3
    C -- "points interrogés" --> R4
    R4 --> B4 --> S4

    S1 & S2 --> G1
    S1 & S2 --> G2
    G2 --> G3
    G2 --> G4

    S3 --> G5
    G4 -- "puissance installée<br/>par région" --> G5
    S4 --> G6
    G3 -- "puissance installée<br/>par département" --> G6

    G5 -- "par jour" --> G7
    G6 -- "par jour" --> G8

    G1 & G2 & G3 & G4 & G5 & G6 & G7 & G8 --> SITE["venturi export"]:::app
    R5 --> SITE
```

| Couche | Contenu | Règles |
|---|---|---|
| Landing | Extractions RTE et Open-Meteo sous `raw/<source>/<jeu>/`, en local ou sur S3 | Fichiers horodatés (`20261205T083000Z.csv`), purgés après 3 jours ; une réponse vide n'écrit rien ([ADR 0015](adr/0015-sources-temps-reel.md)). OREOL et les contours sont lus dans le dépôt, sans landing. |
| Bronze | Copie fidèle des fichiers bruts ; les extractions des sources temps réel y sont ajoutées et gardées (ADR 0021) | Schéma déclaré, une colonne `StringType` par champ, plus `_source_file` ([ADR 0007](adr/0007-schemas-bronze-en-chaine.md)). |
| Silver | Une ligne par entité, typée | Un seul `select`, colonnes en anglais, `cast` strict ; dédoublonnage qui garde le fichier source le plus récent ([ADR 0009](adr/0009-transformations-silver.md)). Les silver temporels sont écrits par fusion sur leur clé et gardent tout l'historique ([ADR 0020](adr/0020-historisation-et-agregats-journaliers.md)). |
| Gold | Dimensions, agrégats et faits | Jointure à gauche, puis un seul `select` ([ADR 0010](adr/0010-dimensions-gold.md)) ; les agrégats par territoire lisent `gold/wind_turbine` ([ADR 0012](adr/0012-agregats-gold-par-territoire.md)) ; les agrégats journaliers lisent les faits gold ([ADR 0020](adr/0020-historisation-et-agregats-journaliers.md)). Chaque table déclare sa clé, contrôlée avant l'écriture. |

Dépendance entre jobs : les gold d'`eco2mix` et de `weather` lisent les agrégats gold
d'`oreol`. Au premier lancement, exécuter `oreol` en premier ; ensuite, chaque job
relit la dernière version disponible.

## 4. Déroulé d'une exécution

```mermaid
sequenceDiagram
    participant CLI as venturi run
    participant Job as run_job
    participant Step as étape(ctx)
    participant Lake as Lac (local ou S3)
    participant Mon as monitoring/runs

    CLI->>CLI: ExecutionContext.configure(), identifiant d'exécution
    loop pour chaque job demandé
        loop pour chaque étape du job
            alt une étape précédente a échoué
                Job->>Job: statut « skipped »
            else
                Job->>Step: étape(ctx)
                Step->>Lake: lit, écrit (session Spark démarrée par configure())
                Step-->>Job: lignes écrites, ou exception
            end
        end
    end
    CLI->>Mon: ajoute une ligne par étape au fichier du mois
    CLI->>CLI: arrêt de Spark
    CLI-->>CLI: code de sortie 1 si une étape a échoué
```

Les étapes déjà terminées sont enregistrées même si l'exécution est interrompue
(Ctrl+C). Une exécution tuée par GitHub (durée maximale dépassée) n'écrit rien : le
retard de fraîcheur de la source le signale.

## 5. Utilisation des données

### Carte

La carte se parcourt au clic, par niveaux ([US-16](backlog.md)) : chaque clic
descend d'un niveau et cadre la zone choisie ; le fil d'Ariane, « Retour », Échap,
un clic hors de la zone ou un dézoom remontent. Chaque zone porte au centre ses
trois chiffres clés.

```mermaid
flowchart TB
    classDef api fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45
    classDef ui fill:#e8f5e9,stroke:#43a047,color:#1b3a1d

    N1["<b>France</b><br/>13 régions, couleur : taux de charge RTE<br/>étiquette : MW et éoliennes en exploitation, taux de charge"]:::ui
    N2["<b>Région</b><br/>ses départements, couleur : vent à 100 m<br/>étiquette : MW, éoliennes, vent et direction<br/>panneau : production RTE, courbe 24 h"]:::ui
    N3["<b>Département</b><br/>ses parcs, taille : puissance, couleur : état<br/>panneau : vent, régime attendu, liste des parcs"]:::ui
    N4["<b>Parc</b><br/>ses éoliennes<br/>fiche : constructeur, modèle, puissance, hauteurs"]:::ui

    N1 -- "clic sur une région" --> N2
    N2 -- "clic sur un département" --> N3
    N3 -- "clic sur un parc" --> N4
    N4 -. "Retour, Échap, dézoom" .-> N3
    N3 -. "Retour, Échap, dézoom" .-> N2
    N2 -. "Retour, Échap, dézoom" .-> N1

    R["api/regions.json<br/>api/energy.json<br/>api/geo/regions.json"]:::api --> N1
    D["api/departments.json<br/>api/weather.json<br/>api/geo/departments.json"]:::api --> N2
    F["api/farms.json"]:::api --> N3
    T["api/turbines.json"]:::api --> N4
```

| Fichier | Table ou fichier | Niveau |
|---|---|---|
| `api/regions.json` | `gold/wind_turbine_region` | France (étiquettes, panneau) |
| `api/energy.json` | `gold/regional_energy`, dernier quart d'heure et courbe 24 h | France (couleur), région (fiche RTE, courbe) |
| `api/geo/regions.json` | `data/raw/geo/region_boundary/regions.geojson` | France, contours |
| `api/departments.json` | `gold/wind_turbine_department` | Région (étiquettes, panneau) |
| `api/weather.json` | `gold/department_weather`, dernier relevé | Région (couleur, étiquette), département (vent) |
| `api/geo/departments.json` | `data/raw/geo/department_boundary/departements.geojson` | Région et département, contours |
| `api/farms.json` | `gold/wind_farm` | Département, parc |
| `api/history.json` | agrégats gold journaliers (`*_daily`), mis en séries par `site/history.py` | Onglet Historique : KPI de la France et de chaque région |
| `api/turbines.json` | `gold/wind_turbine`, aérogénérateurs géolocalisés | Parc |
| `api/sources.json` | `SOURCES` (`sources/*/__init__.py`) | Tous : attribution, licences |

Les chiffres des étiquettes portent sur le parc **en exploitation**
(`operating_capacity_mw`, `operating_turbine_count`) ; le total tous états est
rappelé dans le panneau.

| Question métier | Donnée | Affichage |
|---|---|---|
| Où est installé l'éolien, et quelle puissance ? | `gold/wind_turbine`, `gold/wind_farm`, agrégats par territoire | Étiquettes des régions puis des départements, parcs et éoliennes au clic |
| Combien l'éolien produit-il maintenant, par région ? | `gold/regional_energy` : `wind_mw`, `rte_load_factor_pct` | Couleur de chaque région, panneau de la région |
| Le parc OREOL déclaré correspond-il à ce que voit RTE ? | `oreol_operating_capacity_mw`, `rte_implied_capacity_mw`, `load_factor_gap_pct` | Panneau de la région : les deux taux de charge et leur écart |
| La production suit-elle le vent ? | `gold/department_weather` : `wind_speed_100m_ms`, `production_regime` | Couleur et étiquette des départements, régime attendu (sous le seuil de démarrage, charge partielle, pleine puissance, au-delà de la coupure) |
| La donnée est-elle à jour ? | `measured_at`, `observed_at` | Date dans chaque légende et chaque fiche, badge « donnée ancienne » au-delà de 3 h |

Note : le parc OREOL est majoritairement terrestre, alors que RTE compte aussi
l'éolien en mer. L'écart des taux de charge est donc à lire en tenant compte de cette
différence de périmètre. La météo est relevée au centre géographique de chaque
département, pas au barycentre de ses aérogénérateurs.

### Supervision

```mermaid
flowchart LR
    classDef db fill:#ede7f6,stroke:#5e35b1,color:#24123f
    classDef api fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45
    classDef ui fill:#e8f5e9,stroke:#43a047,color:#1b3a1d

    RUNS[("monitoring/runs<br/>exécution, job, étape, statut,<br/>début, fin, lignes, erreur, lien des logs")]:::db
    GOLD[("Tables gold<br/>date de la donnée la plus récente")]:::db
    HIST[("Historique Delta<br/>de chaque table")]:::db

    RUNS & GOLD & HIST --> J["api/monitoring.json"]:::api

    J --> V1["Indicateurs sur 24 h, erreurs"]:::ui
    J --> V2["Dernier état de chaque étape,<br/>historique (10 runs)"]:::ui
    J --> V3["Fraîcheur des sources,<br/>dernière écriture des tables"]:::ui
    J --> V4["Lien vers les logs<br/>de GitHub Actions"]:::ui
```

La fraîcheur est jugée sur la date de la donnée la plus récente (`freshness_column`
de la `Source`), pas sur l'heure du dernier run : une API qui répond sans données
récentes est donc signalée. L'onglet montre l'état au moment de l'export.

## 6. Catalogue des tables

Une table est désignée dans le code par son identifiant `<couche>.<table>` et vit dans
le lac sous le chemin `<couche>/<table>` (`config/tables.yaml`) ; la même table garde
le même nom d'une couche à l'autre.

| Table | Couches | Grain gold | Colonnes gold principales |
|---|---|---|---|
| `wind_farm` | bronze, silver, gold | 1 parc | `farm_id`, `capacity_mw`, `turbine_count`, `operating_state`, `commissioning_date`, `main_manufacturer`, `latitude`, `longitude` |
| `wind_turbine` | bronze, silver, gold | 1 aérogénérateur | `turbine_id`, `farm_id`, `department_code`, `region_code`, `capacity_mw`, `tip_height_m`, `rotor_diameter_m`, `manufacturer`, `model`, `latitude`, `longitude` |
| `wind_turbine_department` | gold | 1 département | `farm_count`, `turbine_count`, `capacity_mw`, `operating_capacity_mw`, `main_manufacturer`, centre et emprise |
| `wind_turbine_region` | gold | 1 région | idem, plus `department_count` |
| `regional_energy` | bronze, silver, gold | 1 région × 15 min | `measured_at`, `wind_mw`, `consumption_mw`, `rte_load_factor_pct`, `rte_implied_capacity_mw`, `oreol_operating_capacity_mw`, `oreol_load_factor_pct`, `load_factor_gap_pct` |
| `department_weather` | bronze, silver, gold | 1 département × relevé | `observed_at`, `wind_speed_100m_ms`, `wind_direction_100m_deg`, `wind_gusts_10m_ms`, `production_regime`, `operating_capacity_mw` |
| `regional_energy_daily`, `national_energy_daily` | gold | 1 région × jour, 1 jour | `day`, `is_complete`, `measure_count`, `wind_energy_mwh`, `consumption_mwh`, `wind_coverage_pct`, `rte_load_factor_pct`, `oreol_load_factor_pct`, `load_factor_gap_pts` |
| `regional_weather_daily`, `national_weather_daily` | gold | 1 région × jour, 1 jour | `day`, `is_complete`, `hour_count`, `wind_speed_100m_ms` (pondéré par la puissance en exploitation), `max_gust_10m_ms` |
| `runs` | monitoring | 1 étape exécutée | `execution_id`, `job`, `step`, `status`, `started_at`, `ended_at`, `rows`, `error`, `log_url` |
