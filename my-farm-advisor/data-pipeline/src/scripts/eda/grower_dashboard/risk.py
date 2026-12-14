"""Risk ranking, one-line reasons, and suggested actions.

Risk answers "which fields need attention first" and is built only from signals
that differ between fields on the same farm:

================  ======  ==================================================
Component         Weight  Definition
================  ======  ==================================================
NDVI shortfall     60 %   peak-season NDVI below *that field's own*
                          multi-year mean, where 0.08 NDVI = full risk
Soil deficit       40 %   soil health score below the grower's best field
================  ======  ==================================================

Weather is deliberately **not** scored. Fields on one farm sit on the same
gridded weather product, so a rainfall term moves every field together and
explains none of the field-to-field differences. Wet seasons are handled as a
flag instead: a poorly drained field with below-average NDVI in a wet year gets
a ponding watch, because excess water -- not deficit -- is the plausible
mechanism.

The baseline is the mean of the field's *other* years (leave-one-out), so a
single odd year cannot hide inside its own comparison. Weights renormalise when
a component is missing. A field with neither NDVI nor soil is **not** ranked; it
is returned as a data gap instead, because a missing raster is not evidence of
a sick field.
"""

from __future__ import annotations

import statistics

WEIGHTS = {"ndvi": 0.60, "soil": 0.40}

#: NDVI drop below the field's own mean that counts as full shortfall risk.
NDVI_FULL_RISK = 0.08

#: Growing-season rainfall anomaly (mm) above which the year counts as wet.
WET_YEAR_ANOMALY_MM = 50.0

#: Drainage subscore at or below this counts as poorly drained for ponding.
POORLY_DRAINED_SCORE = 45.0

#: NDVI drop below the field's own mean needed before a wet-season ponding
#: watch is raised; smaller dips are sampling noise, not evidence of water.
PONDING_NDVI_DROP = 0.02

#: At most this many fields carry a ponding watch. A very wet year can pull
#: every field down; naming the three worst keeps the flag actionable and the
#: rest are marked "monitor" instead.
PONDING_WATCH_LIMIT = 3


def ndvi_mean(series: dict[int, float | None], exclude_year: int | None = None) -> float | None:
    values = [
        value
        for year, value in series.items()
        if value is not None and year != exclude_year
    ]
    if not values:
        return None
    return sum(values) / len(values)


def ndvi_baselines(series_by_field: dict[str, dict[int, float | None]], year: int) -> dict[str, float]:
    """Each field's leave-one-out multi-year NDVI mean for ``year``."""

    baselines: dict[str, float] = {}
    for field_id, series in series_by_field.items():
        mean = ndvi_mean(series, exclude_year=year)
        if mean is None:
            mean = ndvi_mean(series)
        if mean is not None:
            baselines[field_id] = round(mean, 3)
    return baselines


def _is_poorly_drained(soil: dict) -> bool:
    components = soil.get("components", {})
    drainage = components.get("drainage", {})
    score = drainage.get("score")
    if score is not None:
        return float(score) <= POORLY_DRAINED_SCORE
    raw = str(drainage.get("raw") or "").lower()
    return "poorly drained" in raw or "very poorly" in raw


def is_wet_year(rain_anomaly_mm: float | None) -> bool:
    return rain_anomaly_mm is not None and rain_anomaly_mm >= WET_YEAR_ANOMALY_MM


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


def build_risk_rows(
    records: list[dict],
    ndvi_baselines: dict[str, float] | None = None,
    *,
    wet_year: bool = False,
    horizon: str | None = None,
) -> list[dict]:
    """Rank fields that have at least one growth or soil signal.

    ``horizon`` names the last date the view is allowed to use ("2025-07-31").
    When it is set the NDVI input is expected to be a through-horizon maximum
    and the wording changes, so a July ranking cannot be read as a season
    verdict. The model, weights, and ponding rule are otherwise identical.
    """

    baselines = ndvi_baselines or {}
    scored = [
        record
        for record in records
        if record.get("ndvi") is not None or record.get("soil") is not None
    ]
    if not scored:
        return []

    soil_values = {
        record["field_id"]: record["soil"]["score"]
        for record in scored
        if record.get("soil")
    }
    soil_low = min(soil_values.values()) if soil_values else 0.0
    soil_high = max(soil_values.values()) if soil_values else 0.0
    soil_span = soil_high - soil_low
    best_soil_field = (
        max(soil_values, key=soil_values.get) if soil_values else None
    )

    # How far each field fell below its own mean, and where the year as a whole
    # landed. A wet or dry year can pull almost every field down, so a watch
    # flag is ranked against the year's median dip rather than a fixed number.
    deltas: dict[str, float] = {}
    for record in scored:
        peak = record.get("ndvi")
        baseline = baselines.get(record["field_id"])
        if peak and baseline is not None:
            deltas[record["field_id"]] = peak["value"] - baseline
    median_delta = statistics.median(deltas.values()) if deltas else 0.0

    rows = []
    for record in scored:
        field_id = record["field_id"]
        peak = record.get("ndvi")
        baseline = baselines.get(field_id)
        parts: dict[str, float] = {}

        delta = deltas.get(field_id)
        if delta is not None:
            parts["ndvi"] = max(0.0, min(1.0, -delta / NDVI_FULL_RISK))

        soil = record.get("soil")
        if soil:
            if soil_span > 1e-9:
                parts["soil"] = (soil_high - soil["score"]) / soil_span
            else:
                parts["soil"] = 0.0

        weight_total = sum(WEIGHTS[key] for key in parts)
        risk = (
            100.0 * sum(WEIGHTS[key] * value for key, value in parts.items()) / weight_total
            if weight_total
            else 0.0
        )

        contributions = {
            key: WEIGHTS[key] * value / weight_total if weight_total else 0.0
            for key, value in parts.items()
        }
        # Below one point of risk there is no actionable shortfall: reporting a
        # driver there would imply a problem the data does not show.
        dominant = max(contributions, key=contributions.get) if contributions else "ndvi"
        if risk < 1.0:
            dominant = "none"

        rows.append(
            {
                "field_id": field_id,
                "acres": record["acres"],
                "crop": (record.get("crop") or {}).get("name"),
                "risk": round(risk, 1),
                "dominant_driver": dominant,
                "flags": [],
                "ndvi_delta": round(delta, 3) if delta is not None else None,
                "ndvi_baseline": baseline,
                "reason": _reason(
                    record,
                    dominant,
                    baseline,
                    soil_values,
                    best_soil_field,
                    ponding=False,
                    horizon=horizon,
                ),
                "action": _action(dominant, False),
                "action_short": _action_short(dominant, False),
                "ndvi": peak["value"] if peak else None,
                "soil_score": soil["score"] if soil else None,
                "poorly_drained": bool(soil and _is_poorly_drained(soil)),
            }
        )

    if wet_year and rows:
        candidates = [
            row
            for row in rows
            if row["poorly_drained"]
            and row["ndvi_delta"] is not None
            and row["ndvi_delta"] <= -PONDING_NDVI_DROP
        ]
        # Worst relative to the other fields that year, not merely to itself:
        # in a wet year that pulled the whole farm down, the field that dropped
        # least is not a ponding suspect.
        candidates.sort(key=lambda row: row["ndvi_delta"] - median_delta)
        for index, row in enumerate(candidates):
            if index < PONDING_WATCH_LIMIT:
                row["flags"] = ["ponding"]
                row["reason"] += "; wet season and poorly drained soil point to ponding"
                row["action"] = _action("ponding", True)
                row["action_short"] = _action_short("ponding", True)
            else:
                row["flags"] = ["monitor"]

    for row in rows:
        row.pop("poorly_drained", None)

    rows.sort(key=lambda item: (-item["risk"], item["field_id"]))
    return rows


def _reason(
    record,
    dominant: str,
    baseline: float | None,
    soil_values: dict[str, float],
    best_soil_field: str | None,
    ponding: bool,
    horizon: str | None = None,
) -> str:
    peak = record.get("ndvi")
    soil = record.get("soil")
    ndvi_part = ""
    if peak and baseline is not None:
        delta = peak["value"] - baseline
        if horizon:
            ndvi_part = (
                f"highest NDVI through {horizon}: {peak['value']:.2f} on {peak['date']}, "
                f"{delta:+.2f} vs its own through-{horizon} mean ({baseline:.2f})"
            )
        else:
            ndvi_part = (
                f"peak NDVI {peak['value']:.2f} on {peak['date']}, "
                f"{delta:+.2f} vs its own multi-year mean ({baseline:.2f})"
            )

    soil_part = ""
    if soil:
        soil_part = (
            f"soil score {soil['score']:.0f}/100 ({soil['band']}): "
            f"{_soil_weakness(soil)}"
        )
        if best_soil_field and best_soil_field in soil_values:
            gap = soil_values[best_soil_field] - soil["score"]
            if gap >= 1.0:
                soil_part += (
                    f", {gap:.0f} points below {best_soil_field} "
                    f"({soil_values[best_soil_field]:.0f})"
                )

    if dominant == "soil" and soil_part:
        reason = soil_part
    elif ndvi_part:
        reason = ndvi_part
    else:
        reason = soil_part or "no growth or soil signal"

    if ponding:
        reason += "; wet season and poorly drained soil point to ponding"
    return reason


def _action(dominant: str, ponding: bool) -> str:
    if ponding:
        return (
            "After heavy rain, walk the ponded low spots, check tile outlets and "
            "intakes, and scout for stand loss before changing management."
        )
    if dominant == "ndvi":
        return (
            "Scout for stand loss, disease, or late planting and compare with this "
            "field's own multi-year NDVI curve before changing management."
        )
    if dominant == "soil":
        return (
            "Review tile drainage and outlets first, then pH and organic matter; "
            "retest P/K before the next crop."
        )
    return "No action flagged beyond routine scouting."


def _action_short(dominant: str, ponding: bool) -> str:
    if ponding:
        return "check ponded low spots and tile outlets"
    if dominant == "ndvi":
        return "scout against its own NDVI curve"
    if dominant == "soil":
        return "review drainage, pH, and organic matter"
    return "routine scouting only"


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


def risk_note(wet_year: bool, horizon: str | None = None) -> str:
    scope = (
        f"View as of {horizon}: only scenes and weather through that date are used, "
        "and each field is compared with its own mean at the same point in the season. "
        if horizon
        else ""
    )
    if wet_year:
        return (
            scope
            + "Ranked by NDVI shortfall against each field's own multi-year mean and by "
            "soil score. Weather is not scored because all fields share it. This wet "
            "season pulled most fields below their own NDVI mean, so only the three "
            "worst-affected poorly drained fields get a ponding check; the rest are "
            "marked monitor. These fields are rain-fed."
        )
    return (
        scope
        + "Ranked by NDVI shortfall against each field's own multi-year mean and by "
        "soil score. Weather is not scored because all fields share the same gridded "
        "weather product, so it cannot explain field-to-field differences. These "
        "fields are rain-fed."
    )
