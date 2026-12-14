"""Soil health score (0-100) from SSURGO field summaries.

Four components, each normalised to 0-100, combined with fixed weights:

==============  ======  ====================================================
Component       Weight  Normalisation
==============  ======  ====================================================
Organic matter    30 %  (OM % - 0.5) / (5.0 - 0.5), clipped to 0-1
pH                30 %  100 - 45 * |pH - 6.5|, clipped to 0-100
Drainage          20 %  categorical table below
AWC               20 %  (AWC in - 2) / (12 - 2), clipped to 0-1
==============  ======  ====================================================

The weights are expert judgement for a corn/soy rotation, not a calibrated
index. They are deliberately visible in one place so a reviewer can reweight
them and see the ranking change. Missing components are dropped and the
remaining weights renormalised, with ``components_missing`` reporting what was
absent -- the score never silently treats a missing value as zero.
"""

from __future__ import annotations

WEIGHTS = {
    "organic_matter": 0.30,
    "ph": 0.30,
    "drainage": 0.20,
    "awc": 0.20,
}

OM_MIN_PCT, OM_MAX_PCT = 0.5, 5.0
PH_IDEAL = 6.5
PH_PENALTY_PER_UNIT = 45.0
AWC_MIN_IN, AWC_MAX_IN = 2.0, 12.0

#: Whole-profile drainage classes and their scores. Well-drained soils are
#: easiest to manage; very poorly drained soils need tile and delay spring work.
DRAINAGE_SCORES = {
    "excessively drained": 55.0,
    "somewhat excessively drained": 70.0,
    "well drained": 100.0,
    "moderately well drained": 85.0,
    "somewhat poorly drained": 65.0,
    "poorly drained": 40.0,
    "very poorly drained": 20.0,
}

BANDS = (
    (80.0, "good"),
    (60.0, "fair"),
    (40.0, "watch"),
    (0.0, "poor"),
)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _as_float(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def organic_matter_score(om_pct) -> float | None:
    value = _as_float(om_pct)
    if value is None:
        return None
    return 100.0 * _clamp((value - OM_MIN_PCT) / (OM_MAX_PCT - OM_MIN_PCT))


def ph_score(ph) -> float | None:
    value = _as_float(ph)
    if value is None:
        return None
    return _clamp(100.0 - PH_PENALTY_PER_UNIT * abs(value - PH_IDEAL), 0.0, 100.0)


def drainage_score(drainage_class) -> float | None:
    if not drainage_class:
        return None
    key = " ".join(str(drainage_class).replace("_", " ").split()).lower()
    return DRAINAGE_SCORES.get(key)


def awc_score(awc_in) -> float | None:
    value = _as_float(awc_in)
    if value is None:
        return None
    return 100.0 * _clamp((value - AWC_MIN_IN) / (AWC_MAX_IN - AWC_MIN_IN))


def band_for(total: float) -> str:
    for threshold, name in BANDS:
        if total >= threshold:
            return name
    return "poor"


def score_soil(soil: dict | None) -> dict | None:
    """Score one field's soil summary.

    ``soil`` is the parsed ``ssurgo_summary.csv`` row. Returns ``None`` when no
    component can be computed at all.
    """

    if not soil:
        return None

    components = {
        "organic_matter": {
            "label": "Organic matter",
            "raw": _as_float(soil.get("avg_om_pct")),
            "unit": "%",
            "score": organic_matter_score(soil.get("avg_om_pct")),
        },
        "ph": {
            "label": "pH (ideal 6.5)",
            "raw": _as_float(soil.get("avg_ph")),
            "unit": "",
            "score": ph_score(soil.get("avg_ph")),
        },
        "drainage": {
            "label": "Drainage",
            "raw": soil.get("drainage_class"),
            "unit": "",
            "score": drainage_score(soil.get("drainage_class")),
        },
        "awc": {
            "label": "Available water capacity",
            "raw": _as_float(soil.get("total_aws_inches")),
            "unit": "in",
            "score": awc_score(soil.get("total_aws_inches")),
        },
    }

    available = {name: item for name, item in components.items() if item["score"] is not None}
    if not available:
        return None

    weight_total = sum(WEIGHTS[name] for name in available)
    total = sum(
        WEIGHTS[name] * item["score"] for name, item in available.items()
    ) / weight_total

    for name, item in components.items():
        if name in available:
            item["weight"] = WEIGHTS[name] / weight_total
            item["contribution"] = WEIGHTS[name] * item["score"] / weight_total
        else:
            item["weight"] = 0.0
            item["contribution"] = 0.0

    return {
        "score": round(total, 1),
        "band": band_for(total),
        "components": components,
        "components_missing": sorted(name for name in components if name not in available),
        "dominant_soil": soil.get("dominant_soil"),
        "texture": {
            "clay_pct": _as_float(soil.get("avg_clay_pct")),
            "sand_pct": _as_float(soil.get("avg_sand_pct")),
        },
    }
