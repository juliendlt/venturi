"""Silver OREOL : parcs et aérogénérateurs typés, renommés en anglais."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.context import Context

if TYPE_CHECKING:
    from pyspark.sql import DataFrame


def transform_wind_farm(bronze: DataFrame) -> DataFrame:
    """Parcs éoliens typés, renommés en anglais, une ligne par parc.

    Seules les colonnes utiles à l'analyse sont gardées. Le bronze a une ligne par parc et par commune d'implantation. Les colonnes de
    commune (`code_insee`, `nom_commune`, `code_dept`, `code_reg`) sont les seules à
    varier pour un même parc : elles sont retirées, puis les lignes dédoublonnées.
    La commune reste disponible par aérogénérateur dans `silver/wind_turbine`.

    Les conversions sont strictes (`cast` en mode ANSI) : une valeur qui ne se
    convertit pas fait échouer le pipeline au lieu de devenir null.
    """
    return bronze.select(
        F.col("id_parc").alias("farm_id"),
        F.trim(F.col("nom_usuel")).alias("farm_name"),
        F.col("puissance_parc_mw").cast("double").alias("capacity_mw"),
        F.col("nombre_aerogenerateur").cast("int").alias("turbine_count"),
        F.col("nombre_poste_livraison").cast("int").alias("substation_count"),
        F.col("date_depot_demande_autorisation").cast("date").alias("permit_request_date"),
        F.col("date_mise_en_service").cast("date").alias("commissioning_date"),
        F.col("date_debut_demantelement").cast("date").alias("decommissioning_date"),
        F.col("etat_parc").alias("operating_state"),
        F.col("statut_admin").alias("permit_type"),
        F.col("statut_parc").alias("permit_status"),
        # x_parc / y_parc sont déjà en WGS84 : geom_wgs84_point (EWKB) est redondant.
        F.col("x_parc").cast("double").alias("longitude"),
        F.col("y_parc").cast("double").alias("latitude"),
        F.col("date_maj").cast("timestamp").alias("updated_at"),
    ).distinct()


def transform_wind_turbine(bronze: DataFrame) -> DataFrame:
    """Aérogénérateurs typés et renommés en anglais, une ligne par aérogénérateur.

    Le grain du bronze est conservé (`id_aerogenerateur` est unique). Seules les
    colonnes utiles à l'analyse sont gardées : les attributs du parc recopiés par la
    source (nom, état, statut) se lisent dans `silver/wind_farm` par `farm_id`, et
    le balisage lumineux est écarté.

    Les conversions sont strictes (`cast` en mode ANSI) : une valeur qui ne se
    convertit pas fait échouer le pipeline au lieu de devenir null.
    """
    return bronze.select(
        F.col("id_aerogenerateur").alias("turbine_id"),
        F.trim(F.col("nom_eolienne")).alias("turbine_name"),
        F.col("id_parc").alias("farm_id"),
        F.col("code_insee").alias("insee_code"),
        F.col("nom_commune").alias("commune_name"),
        F.col("code_dept").alias("department_code"),
        F.col("code_reg").alias("region_code"),
        F.col("puissance_mw").cast("double").alias("capacity_mw"),
        F.col("hauteur_totale").cast("double").alias("tip_height_m"),
        F.col("hauteur_mat_nacelle").cast("double").alias("hub_height_m"),
        F.col("diametre_rotor").cast("double").alias("rotor_diameter_m"),
        F.col("cote_ngf").cast("double").alias("elevation_m"),
        # La source mélange les casses : SENVION / Senvion, GAMESA / Gamesa.
        F.upper(F.trim(F.col("constructeur"))).alias("manufacturer"),
        F.trim(F.col("reference_modele")).alias("model"),
        # Coordonnées projetées en Lambert-93 : la colonne epsg vaut toujours 2154.
        F.col("x_aerogenerateur").cast("double").alias("x_lambert93"),
        F.col("y_aerogenerateur").cast("double").alias("y_lambert93"),
        F.col("date_maj").cast("timestamp").alias("updated_at"),
    )


def wind_farm(ctx: Context) -> int | None:
    return ctx.write(transform_wind_farm(ctx.read("bronze.wind_farm")), "silver.wind_farm", key=["farm_id"])


def wind_turbine(ctx: Context) -> int | None:
    return ctx.write(transform_wind_turbine(ctx.read("bronze.wind_turbine")), "silver.wind_turbine", key=["turbine_id"])
