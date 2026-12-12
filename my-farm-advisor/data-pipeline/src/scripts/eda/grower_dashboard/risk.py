"""Risk ranking, one-line reasons, and suggested actions.

Risk is a 0-100 blend of three deficits, each normalised inside the grower so
the ranking is relative (it answers "which fields need attention first", not
"how bad is this field in absolute terms"):

- NDVI deficit   40 %  peak-season NDVI below the grower's best field
- Soil deficit   30 %  100 - soil health score
- Weather stress 30 %  rainfall deficit, heat days, and dry-spell length

Weights renormalise when a component is missing. A field with neither NDVI nor
soil is **not** ranked; it is returned as a data gap instead, because a missing
raster is not evidence of a sick field.
"""

from __future__ import annotations

import statistics

WEIGHTS = {"ndvi": 0.40, "soil": 0.30, "weather": 0.30}
HOT_DAY_REFERENCE = 30.0
DRY_SPELL_REFERENCE = 21.0


def _normalise(values: dict[str, float], invert: bool = False) -> dict[str, float]:
    if not values:
        return {}
    low, high = min(values.values()), max(values.values())
    if high - low < 1e-9:
        return {key: 0.5 for key in values}
    scaled = {key: (value - low) / (high - low) for key, value in values.items()}
    return {key: 1.0 - value for key, value in scaled.items()} if invert else scaled


def _weather_components(weather: dict[str, dict]) -> dict[str, dict[str, float]]:
    rain = {key: float(value.get("rain_mm", 0.0)) for key, value in weather.items()}
    heat = {key: float(value.get("hot_days", 0.0)) for key, value in weather.items()}
    dry = {key: float(value.get("longest_dry_spell_days", 0.0)) for key, value in weather.items()}

    # Lower rainfall is worse, so invert the normalised value.
    rain_stress = _normalise(rain, invert=True)
    heat_stress = _normalise(heat)
    dry_stress = _normalise(dry)
    return {
        key: {
            "rain": rain_stress.get(key, 0.0),
            "heat": heat_stress.get(key, 0.0),
            "dry": dry_stress.get(key, 0.0),
            "total": statistics.fmean(
                [
                    rain_stress.get(key, 0.0),
                    heat_stress.get(key, 0.0),
                    dry_stress.get(key, 0.0),
                ]
            ),
        }
        for key in weather
    }


def _soil_weakness(soil: dict) -> str:
    components = soil.get("components", {})
    weakest = min(
        (item for item in components.values() if item.get("score") is not None),
        key=lambda item: item["score"],
        default=None,
    )
    if weakest is None:
        return "no soil component available"
    raw = weakest.get("raw")
    unit = weakest.get("unit") or ""
    return f"{weakest['label'].lower()} {raw}{unit} (subscore {weakest['score']:.0f})"


def build_risk_rows(records: list[dict], weather: dict[str, dict]) -> list[dict]:
    """Rank fields that have at least one growth or soil signal."""

    scored = [
        record
        for record in records
        if record.get("ndvi") is not None or record.get("soil") is not None
    ]
    if not scored:
        return []

    ndvi_values = {
        record["field_id"]: record["ndvi"]["value"]
        for record in scored
        if record.get("ndvi")
    }
    soil_values = {
        record["field_id"]: record["soil"]["score"]
        for record in scored
        if record.get("soil")
    }
    ndvi_deficit = _normalise(ndvi_values, invert=True)
    soil_deficit = _normalise(soil_values, invert=True)
    weather_norm = _weather_components(weather)

    rows = []
    for record in scored:
        field_id = record["field_id"]
        parts: dict[str, float] = {}
        if field_id in ndvi_deficit:
            parts["ndvi"] = ndvi_deficit[field_id]
        if field_id in soil_deficit:
            parts["soil"] = soil_deficit[field_id]
        if field_id in weather_norm:
            parts["weather"] = weather_norm[field_id]["total"]

        weight_total = sum(WEIGHTS[key] for key in parts)
        risk = 100.0 * sum(WEIGHTS[key] * value for key, value in parts.items()) / weight_total
        dominant = max(parts, key=parts.get)

        rows.append(
            {
                "field_id": field_id,
                "acres": record["acres"],
                "crop": record.get("crop"),
                "risk": round(risk, 1),
                "dominant_driver": dominant,
                "reason": _reason(
                    record,
                    dominant,
                    ndvi_values,
                    soil_values,
                    weather.get(field_id, {}),
                ),
                "action": _action(dominant, record),
                "ndvi": record["ndvi"]["value"] if record.get("ndvi") else None,
                "soil_score": record["soil"]["score"] if record.get("soil") else None,
            }
        )

    rows.sort(key=lambda item: item["risk"], reverse=True)
    return rows


def _reason(record, dominant: str, ndvi_values, soil_values, weather: dict) -> str:
    field_id = record["field_id"]
    if dominant == "ndvi" and record.get("ndvi"):
        median = statistics.median(ndvi_values.values())
        peak = record["ndvi"]
        return (
            f"peak NDVI {peak['value']:.2f} ({peak['date']}), "
            f"{peak['value'] - median:+.2f} vs the grower median"
        )
    if dominant == "soil" and record.get("soil"):
        return f"soil score {record['soil']['score']:.0f} ({record['soil']['band']}): {_soil_weakness(record['soil'])}"
    return (
        f"{weather.get('rain_mm', 0):.0f} mm Mar-Nov, "
        f"{weather.get('hot_days', 0):.0f} days at or above 32 C, "
        f"{weather.get('longest_dry_spell_days', 0):.0f}-day longest dry spell"
    )


def _action(dominant: str, record) -> str:
    if dominant == "ndvi":
        return (
            "Scout for stand loss, ponding, or late planting and compare this field "
            "with its own multi-year NDVI curve before changing management."
        )
    if dominant == "soil":
        return (
            "Review drainage and pH first, then retest P/K; soil limits this field "
            "more than this season's weather."
        )
    return (
        "Check soil moisture in the driest areas and review irrigation, cover, or "
        "tillage decisions before the next dry window."
    )


def gap_rows(records: list[dict]) -> list[dict]:
    return [
        {
            "field_id": record["field_id"],
            "acres": record["acres"],
            "missing": ", ".join(record["missing"]),
        }
        for record in records
        if record.get("missing")
    ]
