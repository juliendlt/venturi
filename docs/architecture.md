# Architecture de VENTURI

Ce document décrit l'architecture du projet et le parcours des données, de la source
jusqu'à la carte. Les choix qui la fondent sont dans les [ADR](adr/README.md) ; le
besoin métier est dans la [note de cadrage](projet_VENTURI_cadrage.md).

1. [Vue d'ensemble](#1-vue-densemble)
2. [Ports et adaptateurs](#2-ports-et-adaptateurs)
3. [Lignage des données](#3-lignage-des-données)
4. [Déroulé d'un job](#4-déroulé-dun-job)
5. [Utilisation des données](#5-utilisation-des-données)
6. [Catalogue des tables](#6-catalogue-des-tables)
7. [Configuration](#7-configuration)

## 1. Vue d'ensemble

Tout tourne sur une seule VM, avec deux services systemd : le planificateur, qui
alimente les tables, et l'application, qui les lit. Ils ne partagent que des fichiers :
les tables Delta sous `data/` et la base de supervision SQLite.

```mermaid
flowchart LR
    subgraph EXT["Sources externes"]
        OREOL["Registre OREOL<br/>parcs et aérogénérateurs<br/><i>fichiers versionnés</i>"]
        RTE["RTE eco2mix régional<br/>temps réel (ODRÉ)<br/><i>API CSV</i>"]
        OM["Open-Meteo<br/>vent courant<br/><i>API JSON</i>"]
        GEO["france-geojson<br/>contours des régions<br/><i>fichier versionné</i>"]
    end

    subgraph VM["VM"]
        SCHED["venturi-scheduler<br/><i>service systemd</i>"]
        JOB["venturi --job &lt;nom&gt;<br/>un processus par job<br/>Spark local + Delta"]

        subgraph STORE["Stockage local (data/)"]
            RAW[("data/raw<br/>landing")]
            LAKE[("data/bronze · silver · gold<br/>tables Delta")]
            MON[("data/monitoring<br/>venturi.db (SQLite)")]
        end

        MAP["venturi-map<br/>serveur HTTP + API JSON<br/><i>service systemd</i>"]
    end

    USER["Navigateur<br/>onglets Carte et Supervision"]

    SCHED -- "lance à la fréquence<br/>de jobs.yaml" --> JOB
    RTE -- "HTTP, toutes les heures" --> JOB
    OM -- "HTTP, toutes les heures" --> JOB
    OREOL --> RAW
    GEO --> RAW
    JOB -- "dépose les extractions" --> RAW
    RAW -- "lit" --> JOB
    JOB -- "écrit" --> LAKE
    JOB -- "runs, logs, lignes écrites" --> MON
    LAKE -- "deltalake (sans Spark)" --> MAP
    MON --> MAP
    RAW -- "contours GeoJSON" --> MAP
    MAP -- "127.0.0.1:8050<br/>derrière un proxy HTTPS" --> USER
```

| Composant | Commande | Rôle |
|---|---|---|
| Planificateur | `venturi-scheduler` | Lance chaque job à sa fréquence, dans un sous-processus, avec une durée maximale ; purge l'historique de supervision. |
| Lanceur | `venturi --job <nom>`, `--all`, `<pipeline>` | Exécute les pipelines d'un job dans l'ordre, avec une seule session Spark, et trace chaque exécution. |
| Application | `venturi-map` | Sert la page Leaflet et l'API JSON ; lit les tables gold avec `deltalake`, sans JVM. |

L'application ne démarre jamais Spark : elle relit une table gold seulement quand sa
version Delta change, et garde la réponse précédente si la relecture échoue.

## 2. Ports et adaptateurs

Les pipelines et l'application ne dépendent que d'interfaces (`ports/`). Les
implémentations (`adapters/`) sont choisies dans `config/platform.yaml` et assemblées
dans `bootstrap.py` ([ADR 0013](adr/0013-ports-et-adaptateurs.md)). Changer
d'environnement, par exemple pour Databricks ou une base de supervision partagée,
revient à écrire un adaptateur et à le choisir dans la config.

```mermaid
flowchart TB
    subgraph CORE["Cœur : sans dépendance technique"]
        PIPE["Pipelines<br/>landing · bronze · silver · gold"]
        APP["Application<br/>datasets, supervision"]
        RUNNER["core/runner.py<br/>construit le Context"]
    end

    subgraph PORTS["ports/ (typing.Protocol)"]
        P1["SourceClient<br/>fetch(url, params)"]
        P2["LandingStore<br/>save · list_files · read · purge"]
        P3["RunStore<br/>start · finish · add_log · add_output"]
        P4["TableReader<br/>info (version) · read"]
    end

    subgraph ADAPTERS["adapters/ (choisis par platform.yaml)"]
        A1["HttpSourceClient<br/>urllib, reprises, délai"]
        A2["LocalLandingStore<br/>data/raw, fichiers horodatés"]
        A3["SqliteRunStore<br/>SQLite en mode WAL"]
        A4["DeltaLakeTableReader<br/>deltalake + datafusion"]
    end

    BOOT["bootstrap.py<br/>assemble selon platform.yaml"]

    RUNNER --> PIPE
    PIPE --> P1 & P2 & P3
    APP --> P3 & P4 & P2
    A1 -. implémente .-> P1
    A2 -. implémente .-> P2
    A3 -. implémente .-> P3
    A4 -. implémente .-> P4
    BOOT --> A1 & A2 & A3 & A4
    BOOT --> RUNNER
```

Les lectures et écritures Spark ne passent pas par un port : elles sont centralisées
dans `core/commons/reader.py` et `writer.py` (`read_table`, `write_table`,
[ADR 0008](adr/0008-ecriture-des-tables-par-une-fonction.md)). C'est le seul endroit
à adapter pour un autre service d'exécution.

## 3. Lignage des données

Chaque source suit la même chaîne : landing → bronze → silver → gold. Le gold des
sources temps réel est croisé avec le gold OREOL, ce qui donne les indicateurs propres
au projet.

```mermaid
flowchart LR
    classDef raw fill:#eceff1,stroke:#607d8b,color:#263238
    classDef bronze fill:#f3e0d0,stroke:#a0522d,color:#3e2010
    classDef silver fill:#e8eaf0,stroke:#7a869a,color:#20242c
    classDef gold fill:#fff3c4,stroke:#c9a227,color:#3d3000
    classDef app fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45

    subgraph LANDING["Landing (data/raw)"]
        R1["oreol/wind_farm<br/>CSV versionné"]:::raw
        R2["oreol/wind_turbine<br/>CSV versionné"]:::raw
        R3["odre/eco2mix_regional<br/>CSV horodaté, 3 j"]:::raw
        R4["open_meteo/department_weather<br/>JSONL horodaté, 3 j"]:::raw
        R5["geo/region_boundary<br/>GeoJSON versionné"]:::raw
    end

    subgraph BRONZE["Bronze : texte brut + _source_file"]
        B1["bronze.wind_farm"]:::bronze
        B2["bronze.wind_turbine"]:::bronze
        B3["bronze.odre_eco2mix_regional_tr"]:::bronze
        B4["bronze.open_meteo_current"]:::bronze
    end

    subgraph SILVER["Silver : typé, renommé, dédoublonné"]
        S1["silver.wind_farm"]:::silver
        S2["silver.wind_turbine<br/>Lambert-93"]:::silver
        S3["silver.regional_energy"]:::silver
        S4["silver.department_weather"]:::silver
    end

    subgraph GOLD["Gold : prêt pour la carte"]
        G1["gold.dim_wind_farm"]:::gold
        G2["gold.dim_wind_turbine<br/>WGS84"]:::gold
        G3["gold.agg_wind_turbine_department"]:::gold
        G4["gold.agg_wind_turbine_region"]:::gold
        G5["gold.fact_regional_energy_15min"]:::gold
        G6["gold.fact_department_weather_15min"]:::gold
    end

    R1 --> B1 --> S1
    R2 --> B2 --> S2
    R3 --> B3 --> S3
    R4 --> B4 --> S4

    S1 --> G1
    S2 --> G1
    S2 --> G2
    S1 --> G2
    G2 --> G3
    G2 --> G4

    S3 --> G5
    G4 -- "puissance installée<br/>par région" --> G5
    S4 --> G6
    G3 -- "puissance installée<br/>par département" --> G6
    G3 -. "centres des départements :<br/>points interrogés" .-> R4

    G1 & G2 & G3 & G4 & G5 & G6 --> API["API venturi-map"]:::app
    R5 --> API
```

Règles de chaque zone :

| Zone | Contenu | Règles |
|---|---|---|
| Landing | Fichiers bruts sous `data/raw/<source>/<jeu>/` | Fichiers OREOL et contours versionnés ; extractions RTE et Open-Meteo horodatées (`20261205T083000Z.csv`) et purgées après `retention_days` ; une réponse vide n'écrit rien ([ADR 0015](adr/0015-sources-temps-reel.md)). |
| Bronze | Copie fidèle de la landing | Schéma déclaré, une colonne `StringType` par champ, plus `_source_file` ([ADR 0007](adr/0007-schemas-bronze-en-chaine.md)). |
| Silver | Une ligne par entité, typée | Un seul `select`, colonnes en anglais, `cast` strict ; dédoublonnage qui garde le fichier source le plus récent ([ADR 0009](adr/0009-transformations-silver.md)). |
| Gold | Dimensions, agrégats et faits | Jointure à gauche, puis un seul `select` ([ADR 0010](adr/0010-dimensions-gold.md)) ; les agrégats par territoire lisent `dim_wind_turbine` ([ADR 0012](adr/0012-agregats-gold-par-territoire.md)). |

Dépendances entre jobs : `eco2mix` et `weather` lisent les agrégats gold produits par
`oreol`. Au premier lancement, il faut donc exécuter `oreol` en premier. Ensuite, chaque
job relit la dernière version disponible.

## 4. Déroulé d'un job

```mermaid
sequenceDiagram
    autonumber
    participant S as venturi-scheduler
    participant M as venturi --job eco2mix
    participant R as runner
    participant P as Pipeline
    participant SRC as RTE (HTTP)
    participant L as data/raw
    participant D as Tables Delta
    participant DB as venturi.db

    S->>S: le dernier lancement date de plus de every_minutes ?
    S->>M: sous-processus, limité à job_timeout_minutes
    M->>R: run_job("eco2mix")
    loop pour chaque pipeline de jobs.yaml
        R->>DB: start(run : RUNNING)
        R->>P: run(context)
        alt landing.eco2mix_regional
            P->>SRC: fetch(url, params) avec reprises
            SRC-->>P: CSV
            P->>L: save(fichier horodaté) puis purge(> 3 j)
        else bronze / silver / gold
            P->>D: read_table / lecture du fichier
            P->>D: write_table(df, table, mode)
            P->>DB: context.run.output(table, lignes écrites)
        end
        P-->>R: fin (logs envoyés vers DB, secrets masqués)
        R->>DB: finish(SUCCESS ou FAILED, durée, erreur)
        opt échec
            R->>DB: pipelines suivants du job : SKIPPED
        end
    end
    M-->>S: code de sortie
    S->>DB: les runs du job restés RUNNING passent en échec
    S->>DB: purge des runs de plus de 30 j (10 derniers gardés par pipeline)
```

La session Spark n'est créée qu'au premier pipeline qui en a besoin : un pipeline
landing ne démarre pas de JVM. Elle est ensuite partagée par tout le job.

## 5. Utilisation des données

### Carte

```mermaid
flowchart LR
    classDef gold fill:#fff3c4,stroke:#c9a227,color:#3d3000
    classDef api fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45
    classDef ui fill:#e8f5e9,stroke:#43a047,color:#1b3a1d

    G4["agg_wind_turbine_region"]:::gold --> A1["/api/regions"]:::api
    G3["agg_wind_turbine_department"]:::gold --> A2["/api/departments"]:::api
    G1["dim_wind_farm"]:::gold --> A3["/api/farms"]:::api
    G2["dim_wind_turbine"]:::gold --> A4["/api/turbines"]:::api
    G5["fact_regional_energy_15min"]:::gold --> A5["/api/energy"]:::api
    G6["fact_department_weather_15min"]:::gold --> A6["/api/weather"]:::api
    GEO["regions.geojson"] --> A7["/api/geo/regions"]:::api
    CFG["landing.yaml"] --> A8["/api/sources"]:::api

    A1 --> U1["Repères régionaux<br/>(zoom ≤ 6)"]:::ui
    A2 --> U2["Repères départementaux<br/>(zoom 7–8)"]:::ui
    A3 --> U3["Parcs<br/>(zoom 9–10)"]:::ui
    A4 --> U4["Éoliennes<br/>(zoom ≥ 11)"]:::ui
    A7 --> U5["Choroplèthe des régions<br/>taux de charge RTE"]:::ui
    A5 --> U5
    A5 --> U6["Fiche région<br/>OREOL vs RTE, courbe 24 h"]:::ui
    A1 --> U6
    A6 --> U7["Flèches de vent<br/>(zoom ≥ 9)"]:::ui
    A8 --> U8["Attributions, licences,<br/>badge donnée ancienne"]:::ui
```

| Question métier | Donnée | Affichage |
|---|---|---|
| Où est installé l'éolien, et quelle puissance ? | `dim_wind_turbine`, `dim_wind_farm`, agrégats par territoire | Repères par région, puis par département, parcs et éoliennes selon le zoom |
| Combien l'éolien produit-il maintenant, par région ? | `fact_regional_energy_15min.wind_mw`, `rte_load_factor_pct` | Couleur de chaque région, fiche région |
| Le parc OREOL déclaré correspond-il à ce que voit RTE ? | `oreol_operating_capacity_mw`, `rte_implied_capacity_mw`, `load_factor_gap_pct` | Fiche région : les deux taux de charge et leur écart |
| La production suit-elle le vent ? | `fact_department_weather_15min.wind_speed_100m_ms`, `production_regime` | Flèches de vent, régime attendu (sous le seuil de démarrage, charge partielle, pleine puissance, au-delà de la coupure) |
| La donnée est-elle à jour ? | `measured_at`, `observed_at`, `freshness_minutes` | Date dans chaque fiche, badge « donnée ancienne » au-delà de 3 h |

Note : le parc OREOL est majoritairement terrestre, alors que RTE compte aussi
l'éolien en mer. L'écart des taux de charge est donc à lire en tenant compte de cette
différence de périmètre.

### Supervision

```mermaid
flowchart LR
    classDef db fill:#ede7f6,stroke:#5e35b1,color:#24123f
    classDef api fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45
    classDef ui fill:#e8f5e9,stroke:#43a047,color:#1b3a1d

    T1[("run<br/>pipeline, job, statut,<br/>début, fin, erreur")]:::db
    T2[("run_output<br/>table écrite, lignes")]:::db
    T3[("run_log<br/>niveau, message")]:::db
    LAKE[("Tables gold<br/>colonne de fraîcheur")]

    T1 & T2 --> O["/api/monitoring/overview"]:::api
    T1 --> R["/api/monitoring/runs"]:::api
    T1 & T2 & T3 --> D["/api/monitoring/runs/&lt;id&gt;"]:::api
    LAKE --> F["/api/monitoring/freshness"]:::api

    O --> V1["État par job et par pipeline"]:::ui
    R --> V2["Historique d'un pipeline<br/>(10 derniers runs)"]:::ui
    D --> V3["Détail d'un run : logs, lignes écrites"]:::ui
    F --> V4["Fraîcheur de chaque source"]:::ui
```

La fraîcheur est jugée sur la date de la donnée la plus récente (`freshness_column`),
pas sur l'heure du dernier run : une API qui répond sans données récentes est donc
signalée.

## 6. Catalogue des tables

Les noms suivent l'[ADR 0002](adr/0002-nomenclature-des-tables.md). Le code utilise la
clé de `tables.yaml`, stable d'une zone à l'autre ; le nom physique se change dans le
YAML seul.

| Clé | Silver | Gold | Grain gold | Colonnes gold principales |
|---|---|---|---|---|
| `wind_farm` | `silver.wind_farm` | `gold.dim_wind_farm` | 1 parc | `farm_id`, `capacity_mw`, `turbine_count`, `operating_state`, `commissioning_date`, `main_manufacturer`, `latitude`, `longitude` |
| `wind_turbine` | `silver.wind_turbine` | `gold.dim_wind_turbine` | 1 aérogénérateur | `turbine_id`, `farm_id`, `department_code`, `region_code`, `capacity_mw`, `tip_height_m`, `rotor_diameter_m`, `manufacturer`, `model`, `latitude`, `longitude` |
| `wind_turbine_department` | – | `gold.agg_wind_turbine_department` | 1 département | `farm_count`, `turbine_count`, `capacity_mw`, `operating_capacity_mw`, `main_manufacturer`, centre et emprise |
| `wind_turbine_region` | – | `gold.agg_wind_turbine_region` | 1 région | idem, plus `department_count` |
| `regional_energy` | `silver.regional_energy` | `gold.fact_regional_energy_15min` | 1 région × 15 min | `measured_at`, `wind_mw`, `consumption_mw`, `rte_load_factor_pct`, `rte_implied_capacity_mw`, `oreol_operating_capacity_mw`, `oreol_load_factor_pct`, `load_factor_gap_pct` |
| `department_weather` | `silver.department_weather` | `gold.fact_department_weather_15min` | 1 département × relevé | `observed_at`, `wind_speed_100m_ms`, `wind_direction_100m_deg`, `wind_gusts_10m_ms`, `production_regime`, `operating_capacity_mw` |

Les sources temps réel en bronze sont `bronze.odre_eco2mix_regional_tr` et
`bronze.open_meteo_current`. Le bronze OREOL reprend la clé : `bronze.wind_farm` et
`bronze.wind_turbine`.

## 7. Configuration

Le comportement se règle dans `config/`, sans toucher au code :

| Fichier | Contenu | Utilisé par |
|---|---|---|
| `tables.yaml` | Tables par zone : nom complet, chemin, version | Pipelines (`load_tables`), application |
| `landing.yaml` | Jeux bruts : dossier, attribution, licence, fraîcheur, bloc `extract` (URL, paramètres, rétention) | Pipelines landing et bronze, application (`/api/sources`, fraîcheur) |
| `jobs.yaml` | Jobs : pipelines dans l'ordre, fréquence | Lanceur, planificateur |
| `platform.yaml` | Adaptateurs choisis, HTTP, supervision, serveur, planificateur | `bootstrap.py` |
| `log4j2-spark.properties` | Journaux de la JVM Spark en local | `core/spark.py` |

Ajouter une source suit la skill `nouvelle-source` : déclarer le jeu dans
`landing.yaml`, écrire les pipelines landing → gold, les enregistrer dans
`pipeline/registry.py`, les ajouter à un job, puis exposer une route et une couche de
carte.
