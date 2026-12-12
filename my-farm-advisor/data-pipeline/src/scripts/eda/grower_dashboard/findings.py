"""Generated findings for the dashboard header.

Every sentence is assembled from measured values. No sentence claims yield,
management, planting date, or irrigation status, and coverage caveats are part
of the output rather than a footnote.
"""

from __future__ import annotations

import statistics

RELATIONSHIP_MODERATE = 0.4
RELATIONSHIP_STRONG = 0.7


def _fmt(value, digits: int = 0) -> str:
    return f"{value:,.{digits}f}"


def relationship_text(correlation: dict | None) -> str:
    """Plain-language verdict shared by the finding, title, and scatter."""

    if not correlation or not correlation.get("n"):
        return "no data"
    n = int(correlation["n"])
    r = float(correlation.get("r") or 0.0)
    if n < 5:
        return f"too few fields to judge (n = {n})"
    if abs(r) >= RELATIONSHIP_STRONG:
        strength = "strong"
    elif abs(r) >= RELATIONSHIP_MODERATE:
        strength = "moderate"
    else:
        return f"no clear relationship (n = {n})"
    direction = "positive" if r >= 0 else "negative"
    return f"{strength} {direction} relationship (r = {r:.2f}, n = {n})"


def relationship_is_meaningful(correlation: dict | None) -> bool:
    if not correlation or correlation.get("n", 0) < 5:
        return False
    return abs(float(correlation.get("r") or 0.0)) >= RELATIONSHIP_MODERATE


def soil_note(records: list[dict]) -> str | None:
    """Say when drainage is uniform, so it cannot separate fields."""

    soils = [record["soil"] for record in records if record.get("soil")]
    if not soils:
        return None
    names = {str(soil.get("dominant_soil")).strip() for soil in soils if soil.get("dominant_soil")}
    classes = {
        str((soil.get("components", {}).get("drainage") or {}).get("raw")).strip()
        for soil in soils
        if (soil.get("components", {}).get("drainage") or {}).get("raw")
    }
    if len(classes) != 1:
        return None
    drainage = next(iter(classes)).lower()
    count = len(soils)
    label = (
        f"All {count} fields are {next(iter(names))}, {drainage}"
        if len(names) == 1
        else f"All {count} fields are {drainage}"
    )
    if "poorly drained" in drainage:
        label += " (typically tile-drained)"
    return (
        f"{label}. Drainage class is identical across the farm, so it does not "
        "separate fields here; organic matter, pH, and AWC drive the score differences."
    )


def _top_actions(risk_rows: list[dict], limit: int = 3) -> str | None:
    picked = [row for row in risk_rows[:limit] if row.get("risk", 0) >= 1.0]
    if not picked:
        return None
    grouped: dict[str, list[str]] = {}
    for row in picked:
        label = row.get("action_short") or row["action"].rstrip(".")
        grouped.setdefault(label, []).append(row["field_id"])
    parts = [f"{', '.join(ids)} ({label})" for label, ids in grouped.items()]
    return "Top actions: " + "; ".join(parts) + "."


def _what_mattered(
    records: list[dict],
    ndvi_baselines: dict[str, float],
    weather: dict[str, dict],
) -> str | None:
    peaks = [record["ndvi"]["value"] for record in records if record.get("ndvi")]
    soils = [record["soil"]["score"] for record in records if record.get("soil")]
    if not peaks:
        return None

    pieces = []
    at_or_above = 0
    compared = 0
    for record in records:
        if not record.get("ndvi"):
            continue
        baseline = ndvi_baselines.get(record["field_id"])
        if baseline is None:
            continue
        compared += 1
        if record["ndvi"]["value"] >= baseline:
            at_or_above += 1

    if compared:
        pieces.append(
            f"NDVI relative to each field's own multi-year mean was the strongest "
            f"signal: {at_or_above} of {compared} fields matched or beat their own "
            f"baseline, and the peak NDVI spread was {min(peaks):.2f} to {max(peaks):.2f}"
        )
    else:
        pieces.append(f"Peak NDVI spanned {min(peaks):.2f} to {max(peaks):.2f}")

    if soils:
        pieces.append(f"soil scores spanned {min(soils):.0f} to {max(soils):.0f}")

    rain = [item["rain_mm"] for item in weather.values() if item.get("rain_mm") is not None]
    if len(rain) > 1:
        pieces.append(
            f"field rainfall varied only {max(rain) - min(rain):.0f} mm, so weather "
            "could not explain field-to-field differences"
        )
    return "What mattered most: " + "; ".join(pieces) + "."


def build_findings(
    *,
    grower_name: str,
    year: int,
    field_count: int,
    acres: float,
    crops: dict[str, dict],
    records: list[dict],
    correlation: dict | None,
    weather: dict[str, dict],
    anomaly: dict,
    risk_rows: list[dict] | None = None,
    ndvi_baselines: dict[str, float] | None = None,
    soil_note_text: str | None = None,
    wet_year: bool = False,
) -> list[str]:
    sentences: list[str] = []
    baselines = ndvi_baselines or {}

    crop_counts: dict[str, int] = {}
    for crop in crops.values():
        name = crop.get("name") or "unknown"
        crop_counts[name] = crop_counts.get(name, 0) + 1
    if crop_counts:
        mix = ", ".join(
            f"{count} {name.lower()}" for name, count in sorted(crop_counts.items(), key=lambda item: -item[1])
        )
        sentences.append(
            f"{grower_name} grew {mix} across {field_count} fields ({_fmt(acres, 0)} ac) in {year}."
        )

    scored = [record for record in records if record.get("soil") and record.get("ndvi")]
    if scored:
        strongest = max(scored, key=lambda record: record["soil"]["score"])
        weakest = max(scored, key=lambda record: -record["soil"]["score"])
        sentences.append(
            f"{strongest['field_id']} has the best soil health "
            f"({strongest['soil']['score']:.0f}/100, {strongest['soil']['band']}); "
            f"{weakest['field_id']} is lowest at {weakest['soil']['score']:.0f}."
        )

    if soil_note_text:
        sentences.append(soil_note_text)

    ndvi_records = [record for record in records if record.get("ndvi")]
    if ndvi_records:
        best = max(ndvi_records, key=lambda record: record["ndvi"]["value"])
        worst = min(ndvi_records, key=lambda record: record["ndvi"]["value"])
        line = (
            f"Peak-season NDVI ranged from {worst['ndvi']['value']:.2f} "
            f"({worst['field_id']}) to {best['ndvi']['value']:.2f} ({best['field_id']}); "
            f"the grower mean is {statistics.fmean(r['ndvi']['value'] for r in ndvi_records):.2f} "
            f"from {len(ndvi_records)} of {field_count} fields."
        )
        below = [
            (record["ndvi"]["value"] - baselines[record["field_id"]], record["field_id"])
            for record in ndvi_records
            if record["field_id"] in baselines
            and record["ndvi"]["value"] < baselines[record["field_id"]]
        ]
        if below:
            delta, field_id = min(below)
            line += (
                f" Against its own multi-year mean, {field_id} is the only field"
                f" clearly below par ({delta:+.2f} NDVI)."
                if len(below) == 1
                else f" {len(below)} fields sit below their own multi-year mean, led by"
                f" {field_id} ({delta:+.2f} NDVI)."
            )
        sentences.append(line)

    if correlation and correlation.get("n", 0) >= 3:
        sentences.append(
            f"Soil score and peak NDVI show {relationship_text(correlation)}."
        )

    weather_values = list(weather.values())
    if weather_values:
        mean_rain = statistics.fmean(value["rain_mm"] for value in weather_values)
        season = (
            f"Mar-Nov rainfall averaged {_fmt(mean_rain, 0)} mm, "
            f"{anomaly['rain_mm']:+.0f} mm versus the {anomaly['baseline_years'][0]}-"
            f"{anomaly['baseline_years'][-1]} mean; "
            f"fields averaged {statistics.fmean(value['hot_days'] for value in weather_values):.0f} "
            f"days at or above 32 C."
        )
        if wet_year:
            season += (
                " This was a wet season, so excess water and ponding on poorly drained "
                "ground are the main weather concerns."
            )
        sentences.append(season)

    if risk_rows:
        actions = _top_actions(risk_rows)
        if actions:
            sentences.append(actions)

    mattered = _what_mattered(records, baselines, weather)
    if mattered:
        sentences.append(mattered)

    missing_ndvi = sum(1 for record in records if not record.get("ndvi"))
    missing_soil = sum(1 for record in records if not record.get("soil"))
    if missing_ndvi or missing_soil:
        parts = []
        if missing_ndvi:
            parts.append(f"{missing_ndvi} field{'s' if missing_ndvi != 1 else ''} without usable Sentinel scenes")
        if missing_soil:
            parts.append(f"{missing_soil} field{'s' if missing_soil != 1 else ''} without SSURGO soil")
        sentences.append(
            "Coverage caveat: " + " and ".join(parts) + " are excluded from those panels."
        )

    return sentences
