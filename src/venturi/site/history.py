"""Onglet Historique : KPI journaliers de la production éolienne, par périmètre (US-17).

Les valeurs viennent des agrégats gold journaliers (`gold/regional_energy_daily`,
`gold/national_energy_daily`, `gold/regional_weather_daily`,
`gold/national_weather_daily`). Ce module les met en séries continues et calcule le
contexte de chaque KPI : valeur du dernier jour complet, écart aux moyennes des 7 et
30 jours précédents, tendance, minimum et maximum de chaque période. La page affiche
ces chiffres sans les recalculer.

Un jour incomplet ou absent vaut `None` : un trou dans la courbe, jamais un zéro.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

Rows = list[dict[str, Any]]

FRANCE = "FR"

# `table` : agrégat journalier qui porte la colonne ; `sources` : sources citées sous le KPI ; `delta` : un écart s'exprime en
# pourcentage de la moyenne (`percent`) ou en points (`points`, pour un KPI déjà en %).
KPIS = [
    {
        "key": "wind_energy_gwh",
        "label": "Production éolienne",
        "unit": "GWh",
        "decimals": 1,
        "delta": "percent",
        "table": "energy",
        "sources": ["eco2mix"],
        "note": "Énergie produite dans la journée : somme des puissances au quart d'heure × 0,25 h.",
    },
    {
        "key": "oreol_load_factor_pct",
        "label": "Facteur de charge OREOL",
        "unit": "%",
        "decimals": 1,
        "delta": "points",
        "table": "energy",
        "sources": ["eco2mix", "oreol"],
        "note": "Production rapportée à la puissance en exploitation du registre OREOL. "
        "La puissance d'aujourd'hui est appliquée à tout le passé : celle d'une date passée n'est pas connue.",
    },
    {
        "key": "rte_load_factor_pct",
        "label": "Facteur de charge RTE",
        "unit": "%",
        "decimals": 1,
        "delta": "points",
        "table": "energy",
        "sources": ["eco2mix"],
        "note": "Taux de charge publié par RTE, rapporté à la puissance que RTE considère raccordée.",
    },
    {
        "key": "load_factor_gap_pts",
        "label": "Écart OREOL − RTE",
        "unit": "pts",
        "decimals": 1,
        "delta": "points",
        "table": "energy",
        "sources": ["eco2mix", "oreol"],
        "note": "Écart entre les deux facteurs de charge : une différence de périmètre entre les deux sources, "
        "pas une perte de production.",
    },
    {
        "key": "wind_coverage_pct",
        "label": "Taux de couverture éolien",
        "unit": "%",
        "decimals": 1,
        "delta": "points",
        "table": "energy",
        "sources": ["eco2mix"],
        "note": "Part de la consommation de la journée couverte par la production éolienne.",
    },
    {
        "key": "wind_speed_100m_ms",
        "label": "Vent moyen à 100 m",
        "unit": "m/s",
        "decimals": 1,
        "delta": "percent",
        "table": "weather",
        "sources": ["weather", "oreol"],
        "note": "Modèle météo Open-Meteo au centre des départements, pondéré par leur puissance en exploitation : "
        "pas une mesure au mât.",
    },
]

# Périodes proposées, en jours ; `all` : tout l'historique exporté.
PERIODS = {"14": 14, "30": 30, "all": None}
# Fenêtres de comparaison, en jours précédant le dernier jour complet.
WINDOWS = {"avg_7d": 7, "avg_30d": 30}
# Une moyenne n'est donnée que si au moins cette part de la fenêtre est renseignée.
MIN_WINDOW_SHARE = 0.75
# En dessous de cet écart à la moyenne des 7 jours, la tendance est dite stable.
STABLE_PERCENT = 5.0
STABLE_POINTS = 1.0


def kpi_value(row: dict[str, Any], key: str) -> float | None:
    """Valeur d'un KPI dans une ligne d'agrégat journalier ; None si le jour est incomplet."""
    if not row["is_complete"]:
        return None
    if key == "wind_energy_gwh":
        return None if row["wind_energy_mwh"] is None else round(row["wind_energy_mwh"] / 1000, 3)
    return row[key]


def average(values: list[float | None]) -> float | None:
    known = [value for value in values if value is not None]
    return sum(known) / len(known) if known else None


def window_average(values: list[float | None], end: int, size: int) -> float | None:
    """Moyenne des `size` jours qui précèdent l'indice `end` ; None si l'historique ne
    remonte pas assez loin ou si trop de jours manquent."""
    if end - size < 0:
        return None
    window = [value for value in values[end - size : end] if value is not None]
    if len(window) < size * MIN_WINDOW_SHARE:
        return None
    return sum(window) / len(window)


def rolling_average(values: list[float | None], size: int = 7) -> list[float | None]:
    """Moyenne glissante sur `size` jours, jour compris ; None tant que la moitié manque."""
    rolled = []
    for index in range(len(values)):
        window = [value for value in values[max(0, index - size + 1) : index + 1] if value is not None]
        rolled.append(round(sum(window) / len(window), 3) if len(window) * 2 > size else None)
    return rolled


def comparison(current: float, reference: float | None, delta: str) -> dict[str, Any] | None:
    """Écart de la valeur actuelle à une moyenne : en valeur, et en pourcentage pour un
    KPI qui n'est pas déjà un pourcentage."""
    if reference is None:
        return None
    difference = current - reference
    percent = difference / abs(reference) * 100 if delta == "percent" and reference else None
    return {
        "average": round(reference, 3),
        "difference": round(difference, 3),
        "percent": None if percent is None else round(percent, 1),
    }


def trend(versus_7d: dict[str, Any] | None, delta: str) -> str | None:
    """`up`, `down` ou `stable` par rapport à la moyenne des 7 jours précédents."""
    if versus_7d is None:
        return None
    if delta == "percent":
        if versus_7d["percent"] is None:
            return None
        gap, threshold = versus_7d["percent"], STABLE_PERCENT
    else:
        gap, threshold = versus_7d["difference"], STABLE_POINTS
    if abs(gap) < threshold:
        return "stable"
    return "up" if gap > 0 else "down"


def extremes(days: list[date], values: list[float | None]) -> dict[str, Any] | None:
    known = [(value, day) for day, value in zip(days, values, strict=True) if value is not None]
    if not known:
        return None
    low, high = min(known), max(known)
    return {
        "min": {"day": low[1], "value": low[0]},
        "max": {"day": high[1], "value": high[0]},
        "average": round(sum(value for value, _ in known) / len(known), 3),
        "day_count": len(known),
    }


def describe(days: list[date], values: list[float | None], delta: str) -> dict[str, Any]:
    """Série d'un KPI et son contexte : valeur actuelle, comparaisons, tendance, extrêmes."""
    known = [index for index, value in enumerate(values) if value is not None]
    described: dict[str, Any] = {
        "values": values,
        "rolling_7d": rolling_average(values),
        "current": None,
        "avg_7d": None,
        "avg_30d": None,
        "trend": None,
        "periods": {
            name: extremes(days[-size:] if size else days, values[-size:] if size else values) for name, size in PERIODS.items()
        },
    }
    if not known:
        return described
    last = known[-1]
    described["current"] = {"day": days[last], "value": values[last]}
    for name, size in WINDOWS.items():
        described[name] = comparison(values[last], window_average(values, last, size), delta)
    described["trend"] = trend(described["avg_7d"], delta)
    return described


def scope_history(code: str, name: str, energy: Rows, weather: Rows, days: list[date]) -> dict[str, Any]:
    """Séries et contexte des KPI d'un périmètre (la France ou une région), sur `days`."""
    rows_by_day = {
        "energy": {row["day"]: row for row in energy},
        "weather": {row["day"]: row for row in weather},
    }
    kpis = {}
    for kpi in KPIS:
        rows = rows_by_day[kpi["table"]]
        values = [kpi_value(rows[day], kpi["key"]) if day in rows else None for day in days]
        kpis[kpi["key"]] = describe(days, values, kpi["delta"])
    return {"code": code, "name": name, "kpis": kpis}


def coverage(rows: Rows, last_column: str) -> dict[str, Any] | None:
    """Période couverte par un agrégat : premier et dernier jour complet, dernière donnée reçue."""
    complete = [row["day"] for row in rows if row["is_complete"]]
    if not complete:
        return None
    return {
        "first_day": min(complete),
        "last_day": max(complete),
        "day_count": len(set(complete)),
        "last_data_at": max(row[last_column] for row in rows if row[last_column] is not None),
    }


def build(
    regional_energy: Rows, national_energy: Rows, regional_weather: Rows, national_weather: Rows, depth_days: int
) -> dict[str, Any]:
    """Contenu de `api/history.json` : les KPI de la France et de chaque région eco2mix,
    sur les `depth_days` derniers jours connus."""
    known_days = [row["day"] for row in national_energy + national_weather + regional_energy]
    if not known_days:
        return {"kpis": KPIS, "periods": list(PERIODS), "days": [], "scopes": [], "coverage": {"energy": None, "weather": None}}
    last_day = max(known_days)
    first_day = max(min(known_days), last_day - timedelta(days=depth_days - 1))
    days = [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]

    region_names = {row["region_code"]: row["region_name"] for row in regional_energy}
    scopes = [scope_history(FRANCE, "France", national_energy, national_weather, days)]
    for code, name in sorted(region_names.items(), key=lambda region: region[1]):
        scopes.append(
            scope_history(
                code,
                name,
                [row for row in regional_energy if row["region_code"] == code],
                [row for row in regional_weather if row["region_code"] == code],
                days,
            )
        )
    return {
        "kpis": KPIS,
        "periods": list(PERIODS),
        "days": days,
        "scopes": scopes,
        "coverage": {
            "energy": coverage(national_energy, "last_measured_at"),
            "weather": coverage(national_weather, "last_observed_at"),
        },
    }
