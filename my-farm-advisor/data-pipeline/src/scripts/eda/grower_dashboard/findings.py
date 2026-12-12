"""Generated findings for the dashboard header.

Every sentence is assembled from measured values. No sentence claims yield,
management, planting date, or irrigation status, and coverage caveats are part
of the output rather than a footnote.
"""

from __future__ import annotations

import statistics


def _fmt(value, digits: int = 0) -> str:
    return f"{value:,.{digits}f}"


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
) -> list[str]:
    sentences: list[str] = []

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

    ndvi_records = [record for record in records if record.get("ndvi")]
    if ndvi_records:
        best = max(ndvi_records, key=lambda record: record["ndvi"]["value"])
        worst = min(ndvi_records, key=lambda record: record["ndvi"]["value"])
        sentences.append(
            f"Peak-season NDVI ranged from {worst['ndvi']['value']:.2f} "
            f"({worst['field_id']}) to {best['ndvi']['value']:.2f} ({best['field_id']}); "
            f"the grower mean is {statistics.fmean(r['ndvi']['value'] for r in ndvi_records):.2f} "
            f"from {len(ndvi_records)} of {field_count} fields."
        )

    if correlation and correlation.get("n", 0) >= 3:
        strength = "strong" if abs(correlation["r"]) >= 0.7 else "moderate" if abs(correlation["r"]) >= 0.4 else "weak"
        direction = "positive" if correlation["r"] >= 0 else "negative"
        sentences.append(
            f"Soil score and peak NDVI show a {strength} {direction} relationship "
            f"(r = {correlation['r']:.2f}, n = {correlation['n']})."
        )

    weather_values = list(weather.values())
    if weather_values:
        mean_rain = statistics.fmean(value["rain_mm"] for value in weather_values)
        sentences.append(
            f"Mar-Nov rainfall averaged {_fmt(mean_rain, 0)} mm, "
            f"{anomaly['rain_mm']:+.0f} mm versus the {anomaly['baseline_years'][0]}-"
            f"{anomaly['baseline_years'][-1]} mean; "
            f"fields averaged {statistics.fmean(value['hot_days'] for value in weather_values):.0f} "
            f"days at or above 32 C."
        )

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
