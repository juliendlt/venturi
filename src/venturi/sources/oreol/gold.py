"""Gold OREOL : dimensions parc et aérogénérateur, agrégats par département et par région."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pyspark.sql import functions as F

from ...core.context import Context
from .lambert93 import lambert93_to_latitude, lambert93_to_longitude

if TYPE_CHECKING:
    from pyspark.sql import DataFrame

# Valeur de `farm_operating_state` (reprise telle quelle de la source) qui désigne
# un parc en service.
OPERATING_STATE = "En exploitation"


def summarize_turbines(turbine: DataFrame) -> DataFrame:
    """Résumé des aérogénérateurs recensés, une ligne par parc."""
    return turbine.groupBy("farm_id").agg(
        F.count("*").cast("int").alias("located_turbine_count"),
        F.round(F.sum("capacity_mw"), 2).alias("located_capacity_mw"),
        F.max("tip_height_m").alias("max_tip_height_m"),
        # Un parc peut s'étendre sur plusieurs départements : on garde le plus
        # représenté parmi ses aérogénérateurs.
        F.mode("department_code").alias("department_code"),
        F.mode("region_code").alias("region_code"),
        F.mode("manufacturer").alias("main_manufacturer"),
    )


def transform_wind_farm(farm: DataFrame, turbine: DataFrame) -> DataFrame:
    """Dimension parc : une ligne par parc, enrichie du résumé de ses aérogénérateurs.

    `turbine_count` et `capacity_mw` sont les valeurs déclarées dans le registre des
    parcs ; `located_turbine_count` et `located_capacity_mw` sont recalculées à
    partir des aérogénérateurs recensés. Les deux peuvent différer.

    La jointure est à gauche : un parc sans aérogénérateur recensé est conservé,
    avec `located_turbine_count` à 0.
    """
    f = farm.alias("f")
    s = summarize_turbines(turbine).alias("s")

    return f.join(s, F.col("f.farm_id") == F.col("s.farm_id"), "left").select(
        F.col("f.farm_id").alias("farm_id"),
        F.col("f.farm_name").alias("farm_name"),
        F.col("s.department_code").alias("department_code"),
        F.col("s.region_code").alias("region_code"),
        F.col("f.capacity_mw").alias("capacity_mw"),
        F.col("f.turbine_count").alias("turbine_count"),
        F.coalesce(F.col("s.located_turbine_count"), F.lit(0)).alias("located_turbine_count"),
        F.col("s.located_capacity_mw").alias("located_capacity_mw"),
        F.col("s.max_tip_height_m").alias("max_tip_height_m"),
        F.col("s.main_manufacturer").alias("main_manufacturer"),
        F.col("f.substation_count").alias("substation_count"),
        F.col("f.permit_request_date").alias("permit_request_date"),
        F.col("f.commissioning_date").alias("commissioning_date"),
        F.col("f.decommissioning_date").alias("decommissioning_date"),
        F.col("f.operating_state").alias("operating_state"),
        F.col("f.permit_type").alias("permit_type"),
        F.col("f.permit_status").alias("permit_status"),
        F.col("f.longitude").alias("longitude"),
        F.col("f.latitude").alias("latitude"),
        F.col("f.updated_at").alias("updated_at"),
    )


def transform_wind_turbine(turbine: DataFrame, farm: DataFrame) -> DataFrame:
    """Dimension aérogénérateur : une ligne par aérogénérateur, prête pour l'analyse.

    Chaque aérogénérateur reçoit sa position en longitude / latitude (WGS84),
    calculée à partir des coordonnées Lambert-93 du silver, et les attributs de son
    parc (nom, état, statut), pour être lu sans jointure.

    La jointure est à gauche : un aérogénérateur dont le parc est absent du registre
    des parcs est conservé, avec les attributs du parc à null.
    """
    t = turbine.alias("t")
    f = farm.alias("f")

    return t.join(f, F.col("t.farm_id") == F.col("f.farm_id"), "left").select(
        F.col("t.turbine_id").alias("turbine_id"),
        F.col("t.turbine_name").alias("turbine_name"),
        F.col("t.farm_id").alias("farm_id"),
        F.col("f.farm_name").alias("farm_name"),
        F.col("f.operating_state").alias("farm_operating_state"),
        F.col("f.permit_status").alias("farm_permit_status"),
        F.col("f.commissioning_date").alias("farm_commissioning_date"),
        F.col("t.insee_code").alias("insee_code"),
        F.col("t.commune_name").alias("commune_name"),
        F.col("t.department_code").alias("department_code"),
        F.col("t.region_code").alias("region_code"),
        F.col("t.capacity_mw").alias("capacity_mw"),
        F.col("t.tip_height_m").alias("tip_height_m"),
        F.col("t.hub_height_m").alias("hub_height_m"),
        F.col("t.rotor_diameter_m").alias("rotor_diameter_m"),
        F.col("t.elevation_m").alias("elevation_m"),
        F.col("t.manufacturer").alias("manufacturer"),
        F.col("t.model").alias("model"),
        lambert93_to_longitude(F.col("t.x_lambert93"), F.col("t.y_lambert93")).alias("longitude"),
        lambert93_to_latitude(F.col("t.x_lambert93"), F.col("t.y_lambert93")).alias("latitude"),
        F.col("t.updated_at").alias("updated_at"),
    )


def transform_department(turbine: DataFrame) -> DataFrame:
    """Indicateurs des aérogénérateurs par département, une ligne par département.

    Le département est celui de la commune d'implantation de chaque aérogénérateur.
    Un parc à cheval sur deux départements est compté dans `farm_count` de chacun.

    `longitude` / `latitude` sont le centre des aérogénérateurs du département ;
    les colonnes `min_` / `max_` donnent leur emprise.
    """
    is_operating = F.col("farm_operating_state") == F.lit(OPERATING_STATE)

    return turbine.groupBy("region_code", "department_code").agg(
        F.count_distinct("farm_id").cast("int").alias("farm_count"),
        F.count("*").cast("int").alias("turbine_count"),
        F.round(F.sum("capacity_mw"), 2).alias("capacity_mw"),
        F.count_if(is_operating).cast("int").alias("operating_turbine_count"),
        F.round(F.coalesce(F.sum(F.when(is_operating, F.col("capacity_mw"))), F.lit(0.0)), 2).alias("operating_capacity_mw"),
        F.round(F.avg("capacity_mw"), 2).alias("avg_turbine_capacity_mw"),
        F.max("tip_height_m").alias("max_tip_height_m"),
        F.mode("manufacturer").alias("main_manufacturer"),
        F.avg("longitude").alias("longitude"),
        F.avg("latitude").alias("latitude"),
        F.min("longitude").alias("min_longitude"),
        F.max("longitude").alias("max_longitude"),
        F.min("latitude").alias("min_latitude"),
        F.max("latitude").alias("max_latitude"),
    )


def transform_region(turbine: DataFrame) -> DataFrame:
    """Indicateurs des aérogénérateurs par région, une ligne par région.

    La région est celle de la commune d'implantation de chaque aérogénérateur.
    Un parc à cheval sur deux régions est compté dans `farm_count` de chacune.

    `longitude` / `latitude` sont le centre des aérogénérateurs de la région ;
    les colonnes `min_` / `max_` donnent leur emprise.
    """
    is_operating = F.col("farm_operating_state") == F.lit(OPERATING_STATE)

    return turbine.groupBy("region_code").agg(
        F.count_distinct("department_code").cast("int").alias("department_count"),
        F.count_distinct("farm_id").cast("int").alias("farm_count"),
        F.count("*").cast("int").alias("turbine_count"),
        F.round(F.sum("capacity_mw"), 2).alias("capacity_mw"),
        F.count_if(is_operating).cast("int").alias("operating_turbine_count"),
        F.round(F.coalesce(F.sum(F.when(is_operating, F.col("capacity_mw"))), F.lit(0.0)), 2).alias("operating_capacity_mw"),
        F.round(F.avg("capacity_mw"), 2).alias("avg_turbine_capacity_mw"),
        F.max("tip_height_m").alias("max_tip_height_m"),
        F.mode("manufacturer").alias("main_manufacturer"),
        F.avg("longitude").alias("longitude"),
        F.avg("latitude").alias("latitude"),
        F.min("longitude").alias("min_longitude"),
        F.max("longitude").alias("max_longitude"),
        F.min("latitude").alias("min_latitude"),
        F.max("latitude").alias("max_latitude"),
    )


def wind_farm(ctx: Context) -> int | None:
    df = transform_wind_farm(ctx.read("silver.wind_farm"), ctx.read("silver.wind_turbine"))
    return ctx.write(df, "gold.wind_farm", key=["farm_id"])


def wind_turbine(ctx: Context) -> int | None:
    df = transform_wind_turbine(ctx.read("silver.wind_turbine"), ctx.read("silver.wind_farm"))
    return ctx.write(df, "gold.wind_turbine", key=["turbine_id"])


def wind_turbine_department(ctx: Context) -> int | None:
    df = transform_department(ctx.read("gold.wind_turbine"))
    return ctx.write(df, "gold.wind_turbine_department", key=["department_code"])


def wind_turbine_region(ctx: Context) -> int | None:
    df = transform_region(ctx.read("gold.wind_turbine"))
    return ctx.write(df, "gold.wind_turbine_region", key=["region_code"])
