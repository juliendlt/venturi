# Architecture de VENTURI

Ce document décrit l'architecture du projet et le parcours des données, de la source
jusqu'à la carte. Les choix qui la fondent sont dans les [ADR](adr/README.md) ; le
besoin métier est dans la [note de cadrage](projet_VENTURI_cadrage.md).

1. [Vue d'ensemble](#1-vue-densemble)
2. [Hébergement en ligne](#2-hébergement-en-ligne)
3. [Ports et adaptateurs](#3-ports-et-adaptateurs)
4. [Lignage des données](#4-lignage-des-données)
5. [Déroulé d'un job](#5-déroulé-dun-job)
6. [Utilisation des données](#6-utilisation-des-données)
7. [Catalogue des tables](#7-catalogue-des-tables)
8. [Configuration](#8-configuration)

## 1. Vue d'ensemble

Le même code tourne de deux façons, choisies par la configuration de la plateforme
(`config/platform.yaml` ou `config/platform.ci.yaml`) :

- **en ligne** (https://juliendlt.github.io/venturi/) : les jobs tournent toutes les
  heures dans GitHub Actions, les données sont sur un stockage objet S3 (Backblaze
  B2) et la carte est publiée en site statique sur GitHub Pages
  ([section 2](#2-hébergement-en-ligne), [ADR 0016](adr/0016-hebergement-github-actions-s3.md)) ;
- **sur un poste ou une VM**, ci-dessous : deux services systemd, le planificateur,
  qui alimente les tables, et l'application, qui les lit. Ils ne partagent que des
  fichiers : les tables Delta sous `data/` et la base de supervision SQLite.

```mermaid
flowchart LR
    subgraph EXT["Sources externes"]
        OREOL["Registre OREOL<br/>parcs et aérogénérateurs<br/><i>fichiers versionnés</i>"]
        RTE["RTE eco2mix régional<br/>temps réel (ODRÉ)<br/><i>API CSV</i>"]
        OM["Open-Meteo<br/>vent courant<br/><i>API JSON</i>"]
        GEO["france-geojson<br/>contours des régions<br/>et des départements<br/><i>fichiers versionnés</i>"]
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
| Export statique | `venturi-export <dossier>` | Écrit la page et chaque réponse de l'API en fichiers, pour un hébergement statique. |
| Supervision distante | `venturi-state pull\|push` | Copie la base de supervision depuis ou vers le stockage objet (CI). |

L'application ne démarre jamais Spark : elle relit une table gold seulement quand sa
version Delta change, et garde la réponse précédente si la relecture échoue.

## 2. Hébergement en ligne

Les jobs ne tournent que quelques minutes par heure, et la carte ne fait que lire des
tables gold : aucune machine permanente n'est nécessaire. GitHub Actions lance les
jobs toutes les heures sur une machine vierge. Les données qui doivent survivre d'un
run à l'autre (tables Delta, landing, supervision) sont sur Backblaze B2, par son API
compatible S3. Le résultat est publié en site statique sur GitHub Pages et intégré au
portfolio ([ADR 0016](adr/0016-hebergement-github-actions-s3.md)).

```mermaid
flowchart TB
    classDef gh fill:#eceff1,stroke:#24292f,color:#24292f
    classDef s3 fill:#fdecea,stroke:#c62828,color:#4a1010
    classDef web fill:#e3f2fd,stroke:#1e88e5,color:#0d2a45

    subgraph REPO["Dépôt GitHub juliendlt/venturi"]
        direction LR
        WF["Workflow pipelines.yml<br/>cron horaire, sur master, à la demande"]:::gh
        CODE["Code, config, fichiers versionnés<br/>(OREOL, contours)"]:::gh
        SECRETS["Secrets B2_KEY_ID, B2_APPLICATION_KEY<br/>→ AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY"]:::gh
    end

    subgraph RUNNER["Runner GitHub Actions : machine vierge à chaque run"]
        direction LR
        PULL["1. venturi-state pull"]:::gh
        SCHED["2. venturi-scheduler --once<br/>jobs dus, Spark local + Delta<br/>hadoop-aws (s3a)"]:::gh
        PUSH["3. venturi-state push"]:::gh
        EXPORT["4. venturi-export _site"]:::gh
        PULL --> SCHED --> PUSH --> EXPORT
    end

    subgraph EXT["Sources externes"]
        RTE["RTE eco2mix (ODRÉ)"]
        OM["Open-Meteo"]
    end

    subgraph B2["Backblaze B2 : bucket venturi-lake, préfixe venturi/"]
        direction LR
        MON[("data/monitoring/venturi.db<br/>supervision SQLite")]:::s3
        RAW[("data/raw<br/>landing")]:::s3
        LAKE[("data/bronze · silver · gold<br/>tables Delta")]:::s3
    end

    subgraph WEB["Publication"]
        direction LR
        PAGES["GitHub Pages<br/>juliendlt.github.io/venturi/<br/>page + api/*.json"]:::web
        PORTFOLIO["Portfolio juliendlt.github.io<br/>page du projet (iframe)"]:::web
    end

    REPO --> RUNNER
    RTE & OM -- "HTTP" --> SCHED
    MON -- "téléchargée" --> PULL
    SCHED -- "dépose, lit<br/>(versioned_files : OREOL, contours)" --> RAW
    SCHED -- "écrit, lit (s3a://)" --> LAKE
    PUSH -- "copie cohérente" --> MON
    LAKE -- "deltalake (s3://)" --> EXPORT
    EXPORT -- "upload-pages-artifact<br/>deploy-pages" --> PAGES
    PAGES --> PORTFOLIO
```

Ce qui change par rapport à une VM :

| Sujet | VM ou poste (`platform.yaml`) | En ligne (`platform.ci.yaml`) |
|---|---|---|
| Lancement des jobs | `venturi-scheduler`, service permanent | `venturi-scheduler --once`, chaque heure (cron `17 * * * *`), une exécution à la fois (`concurrency`) |
| Tables Delta | `data/` sous le projet | `s3a://venturi-lake/venturi/data/…`, emplacement résolu par `core/storage.py` |
| Landing | `LocalLandingStore`, `data/raw` | `S3LandingStore` ; `landing.versioned_files` y copie OREOL et les contours |
| Supervision | `data/monitoring/venturi.db` sur le disque | même base, récupérée avant les jobs et renvoyée après (`monitoring.backup: s3`) |
| Retard du déclencheur | – | `scheduler.grace_minutes: 15` : un job horaire part dès 45 min après le précédent |
| Application | `venturi-map`, serveur HTTP et API à jour en continu | site statique : instantané publié à la fin de chaque run |
| Clés d'accès | – | secrets du dépôt, exposés en variables d'environnement, jamais dans la config |

Le site statique reprend les chemins de l'API du serveur (`api/regions.json`…) : la
page est la même dans les deux cas. Elle lit `api/meta.json` pour savoir si elle est
servie en direct ou en instantané, et la supervision affiche alors la date de
publication. L'instantané contient les 50 derniers runs, les 10 derniers de chaque
pipeline et le détail (logs) de chaque run cité.

Un second workflow, `ci.yml`, lance les tests à chaque pull request.

## 3. Ports et adaptateurs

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
        P2["LandingStore<br/>save · put · list_files · read · purge"]
        P3["RunStore<br/>start · finish · add_log · add_output"]
        P4["TableReader<br/>info (version) · read"]
    end

    subgraph ADAPTERS["adapters/ (choisis par platform.yaml)"]
        A1["HttpSourceClient<br/>urllib, reprises, délai"]
        A2["LocalLandingStore<br/>data/raw, fichiers horodatés"]
        A5["S3LandingStore<br/>stockage objet S3 (B2)"]
        A3["SqliteRunStore<br/>SQLite en mode WAL"]
        A4["DeltaLakeTableReader<br/>deltalake + datafusion<br/>disque local ou S3"]
    end

    BOOT["bootstrap.py<br/>assemble selon platform.yaml"]

    RUNNER --> PIPE
    PIPE --> P1 & P2 & P3
    APP --> P3 & P4 & P2
    A1 -. implémente .-> P1
    A2 -. implémente .-> P2
    A5 -. implémente .-> P2
    A3 -. implémente .-> P3
    A4 -. implémente .-> P4
    BOOT --> A1 & A2 & A3 & A4 & A5
    BOOT --> RUNNER
```

Les lectures et écritures Spark ne passent pas par un port : elles sont centralisées
dans `core/commons/reader.py` et `writer.py` (`read_table`, `write_table`,
[ADR 0008](adr/0008-ecriture-des-tables-par-une-fonction.md)). C'est le seul endroit
à adapter pour un autre service d'exécution. L'emplacement d'une table, chemin local
ou URI `s3a://`, y est résolu par `core/storage.py` selon `storage.lake` ;
`tables.yaml` ne donne qu'un chemin relatif.

## 4. Lignage des données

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

    subgraph LANDING["Landing (data/raw, en local ou sur S3)"]
        R1["oreol/wind_farm<br/>CSV versionné"]:::raw
        R2["oreol/wind_turbine<br/>CSV versionné"]:::raw
        R3["odre/eco2mix_regional<br/>CSV horodaté, 3 j"]:::raw
        R4["open_meteo/department_weather<br/>JSONL horodaté, 3 j"]:::raw
        R5["geo/region_boundary<br/>geo/department_boundary<br/>GeoJSON versionnés"]:::raw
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
| Landing | Fichiers bruts sous `data/raw/<source>/<jeu>/`, en local ou sur S3 | Fichiers OREOL et contours versionnés, copiés sur S3 par `landing.versioned_files` ; extractions RTE et Open-Meteo horodatées (`20261205T083000Z.csv`) et purgées après `retention_days` ; une réponse vide n'écrit rien ([ADR 0015](adr/0015-sources-temps-reel.md)). |
| Bronze | Copie fidèle de la landing | Schéma déclaré, une colonne `StringType` par champ, plus `_source_file` ([ADR 0007](adr/0007-schemas-bronze-en-chaine.md)). |
| Silver | Une ligne par entité, typée | Un seul `select`, colonnes en anglais, `cast` strict ; dédoublonnage qui garde le fichier source le plus récent ([ADR 0009](adr/0009-transformations-silver.md)). |
| Gold | Dimensions, agrégats et faits | Jointure à gauche, puis un seul `select` ([ADR 0010](adr/0010-dimensions-gold.md)) ; les agrégats par territoire lisent `dim_wind_turbine` ([ADR 0012](adr/0012-agregats-gold-par-territoire.md)). |

Dépendances entre jobs : `eco2mix` et `weather` lisent les agrégats gold produits par
`oreol`. Au premier lancement, il faut donc exécuter `oreol` en premier. Ensuite, chaque
job relit la dernière version disponible.

## 5. Déroulé d'un job

```mermaid
sequenceDiagram
    autonumber
    participant S as venturi-scheduler
    participant M as venturi --job eco2mix
    participant R as runner
    participant P as Pipeline
    participant SRC as RTE (HTTP)
    participant L as Landing (data/raw ou S3)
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

## 6. Utilisation des données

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

    R["/api/regions.json<br/>/api/energy.json<br/>/api/geo/regions.json"]:::api --> N1
    D["/api/departments.json<br/>/api/weather.json<br/>/api/geo/departments.json"]:::api --> N2
    F["/api/farms.json"]:::api --> N3
    T["/api/turbines.json"]:::api --> N4
```

| Route | Table ou fichier | Niveau |
|---|---|---|
| `/api/regions.json` | `gold.agg_wind_turbine_region` | France (étiquettes, panneau) |
| `/api/energy.json` | `gold.fact_regional_energy_15min` | France (couleur), région (fiche RTE, courbe 24 h) |
| `/api/geo/regions.json` | `data/raw/geo/region_boundary/regions.geojson` | France, contours |
| `/api/departments.json` | `gold.agg_wind_turbine_department` | Région (étiquettes, panneau) |
| `/api/weather.json` | `gold.fact_department_weather_15min` | Région (couleur, étiquette), département (vent) |
| `/api/geo/departments.json` | `data/raw/geo/department_boundary/departements.geojson` | Région et département, contours |
| `/api/farms.json` | `gold.dim_wind_farm` | Département, parc |
| `/api/turbines.json` | `gold.dim_wind_turbine` | Parc |
| `/api/sources.json` | `config/landing.yaml` | Tous : attribution, licences |

Les chiffres des étiquettes portent sur le parc **en exploitation**
(`operating_capacity_mw`, `operating_turbine_count`) ; le total tous états est
rappelé dans le panneau.

| Question métier | Donnée | Affichage |
|---|---|---|
| Où est installé l'éolien, et quelle puissance ? | `dim_wind_turbine`, `dim_wind_farm`, agrégats par territoire | Étiquettes des régions puis des départements, parcs et éoliennes au clic |
| Combien l'éolien produit-il maintenant, par région ? | `fact_regional_energy_15min.wind_mw`, `rte_load_factor_pct` | Couleur de chaque région, panneau de la région |
| Le parc OREOL déclaré correspond-il à ce que voit RTE ? | `oreol_operating_capacity_mw`, `rte_implied_capacity_mw`, `load_factor_gap_pct` | Panneau de la région : les deux taux de charge et leur écart |
| La production suit-elle le vent ? | `fact_department_weather_15min.wind_speed_100m_ms`, `production_regime` | Couleur et étiquette des départements, régime attendu (sous le seuil de démarrage, charge partielle, pleine puissance, au-delà de la coupure) |
| La donnée est-elle à jour ? | `measured_at`, `observed_at`, `freshness_minutes` | Date dans chaque légende et chaque fiche, badge « donnée ancienne » au-delà de 3 h |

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

    T1 & T2 --> O["/api/monitoring/overview.json"]:::api
    T1 --> R["/api/monitoring/pipelines/&lt;nom&gt;.json"]:::api
    T1 & T2 & T3 --> D["/api/monitoring/runs/&lt;id&gt;.json"]:::api
    LAKE --> F["/api/monitoring/freshness.json"]:::api

    O --> V1["État par job et par pipeline"]:::ui
    R --> V2["Historique d'un pipeline<br/>(10 derniers runs)"]:::ui
    D --> V3["Détail d'un run : logs, lignes écrites"]:::ui
    F --> V4["Fraîcheur de chaque source"]:::ui
```

La fraîcheur est jugée sur la date de la donnée la plus récente (`freshness_column`),
pas sur l'heure du dernier run : une API qui répond sans données récentes est donc
signalée.

## 7. Catalogue des tables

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

## 8. Configuration

Le comportement se règle dans `config/`, sans toucher au code :

| Fichier | Contenu | Utilisé par |
|---|---|---|
| `tables.yaml` | Tables par zone : nom complet, chemin, version | Pipelines (`load_tables`), application |
| `landing.yaml` | Jeux bruts : dossier, attribution, licence, fraîcheur, bloc `extract` (URL, paramètres, rétention) | Pipelines landing et bronze, application (`/api/sources.json`, fraîcheur) |
| `jobs.yaml` | Jobs : pipelines dans l'ordre, fréquence | Lanceur, planificateur |
| `platform.yaml` | Adaptateurs choisis, HTTP, supervision, serveur, planificateur | `bootstrap.py` |
| `platform.ci.yaml` | Plateforme en ligne : tables, landing et supervision sur S3 (B2), marge du planificateur | `bootstrap.py`, choisi par `VENTURI_PLATFORM` |
| `log4j2-spark.properties` | Journaux de la JVM Spark en local | `core/spark.py` |
| `.github/workflows/` | `ci.yml` (tests), `pipelines.yml` (jobs horaires, publication sur Pages) | GitHub Actions |

Ajouter une source suit la skill `nouvelle-source` : déclarer le jeu dans
`landing.yaml`, écrire les pipelines landing → gold, les enregistrer dans
`pipeline/registry.py`, les ajouter à un job, puis exposer une route et une couche de
carte.
