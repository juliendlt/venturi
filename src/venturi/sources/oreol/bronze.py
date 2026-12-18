"""Bronze OREOL : fichiers du registre versionnés dans le dépôt, toutes colonnes en chaîne."""

from __future__ import annotations

from pyspark.sql.types import StringType, StructField, StructType

from ...core.context import Context
from ...core.spark.lake import read_csv
from . import WIND_FARM_FOLDER, WIND_TURBINE_FOLDER

# `parc.csv` : une ligne par parc et par commune d'implantation.
WIND_FARM_SCHEMA = StructType(
    [
        StructField("id_parc", StringType(), True),
        StructField("nom_usuel", StringType(), True),
        StructField("raison_sociale", StringType(), True),
        StructField("siret", StringType(), True),
        StructField("puissance_parc_mw", StringType(), True),
        StructField("nombre_aerogenerateur", StringType(), True),
        StructField("nombre_poste_livraison", StringType(), True),
        StructField("code_insee", StringType(), True),
        StructField("nom_commune", StringType(), True),
        StructField("code_dept", StringType(), True),
        StructField("code_reg", StringType(), True),
        StructField("date_depot_demande_autorisation", StringType(), True),
        StructField("date_delivrance_avis_autorite_environnementale", StringType(), True),
        StructField("date_delivrance_autorisation", StringType(), True),
        StructField("date_debut_construction", StringType(), True),
        StructField("date_mise_en_service", StringType(), True),
        StructField("date_debut_demantelement", StringType(), True),
        StructField("etat_parc", StringType(), True),
        StructField("statut_admin", StringType(), True),
        StructField("statut_parc", StringType(), True),
        StructField("date_arrete_prefectoral_complementaire_renouvellement", StringType(), True),
        StructField("renouvellement", StringType(), True),
        StructField("geom_wgs84_point", StringType(), True),
        StructField("x_parc", StringType(), True),
        StructField("y_parc", StringType(), True),
        StructField("date_maj", StringType(), True),
    ]
)

# `aerogenerator.csv` : une ligne par aérogénérateur.
WIND_TURBINE_SCHEMA = StructType(
    [
        StructField("id_aerogenerateur", StringType(), True),
        StructField("nom_eolienne", StringType(), True),
        StructField("id_parc", StringType(), True),
        StructField("nom_usuel", StringType(), True),
        StructField("code_insee", StringType(), True),
        StructField("nom_commune", StringType(), True),
        StructField("code_dept", StringType(), True),
        StructField("code_reg", StringType(), True),
        StructField("puissance_mw", StringType(), True),
        StructField("hauteur_totale", StringType(), True),
        StructField("hauteur_mat_nacelle", StringType(), True),
        StructField("diametre_rotor", StringType(), True),
        StructField("cote_ngf", StringType(), True),
        StructField("periode_allumage", StringType(), True),
        StructField("type_feu", StringType(), True),
        StructField("constructeur", StringType(), True),
        StructField("reference_modele", StringType(), True),
        StructField("x_aerogenerateur", StringType(), True),
        StructField("y_aerogenerateur", StringType(), True),
        StructField("epsg", StringType(), True),
        StructField("etat_parc", StringType(), True),
        StructField("statut_parc", StringType(), True),
        StructField("date_maj", StringType(), True),
    ]
)


def wind_farm(ctx: Context) -> int | None:
    return ctx.write(read_csv(ctx.spark, str(WIND_FARM_FOLDER), WIND_FARM_SCHEMA), "bronze.wind_farm")


def wind_turbine(ctx: Context) -> int | None:
    return ctx.write(read_csv(ctx.spark, str(WIND_TURBINE_FOLDER), WIND_TURBINE_SCHEMA), "bronze.wind_turbine")
