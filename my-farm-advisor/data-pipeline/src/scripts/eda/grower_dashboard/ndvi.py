"""Peak-season NDVI per field-year.

Reuses the field-season storyline rules so grower numbers match the field
dashboards: NDVI is recomputed from the red/NIR bands (with the Sentinel-2 L2A
BOA offset handled by scene year), masked to the exact field polygon, and
scenes below 35 % usable coverage are dropped.
"""

from __future__ import annotations

from pathlib import Path

from scripts.eda.field_season_storyline.ndvi import year_series

PEAK_START = (6, 1)
PEAK_END = (8, 31)


def _in_peak_season(day) -> bool:
    return PEAK_START <= (day.month, day.day) <= PEAK_END


def field_peak_ndvi(field_dir: Path | str, year: int) -> dict | None:
    """Return the peak NDVI scene for one field-year, or ``None``.

    The peak is the maximum polygon-masked scene mean inside Jun 1 - Aug 31.
    When a year has no scene in that window the whole season is used and
    ``window`` records the fallback, so the page can disclose it.
    """

    scenes, skipped = year_series(Path(field_dir), year)
    if not scenes:
        return None

    pool = [scene for scene in scenes if _in_peak_season(scene["date"])]
    window = "peak"
    if not pool:
        pool = scenes
        window = "season"

    best = max(pool, key=lambda scene: scene["mean"])
    return {
        "value": round(float(best["mean"]), 3),
        "date": best["date"].isoformat(),
        "window": window,
        "scene_count": len(scenes),
        "skipped_count": len(skipped),
        "min_coverage": round(min(float(scene["coverage"]) for scene in scenes), 3),
        "series": [
            {"date": scene["date"].isoformat(), "mean": round(float(scene["mean"]), 3)}
            for scene in scenes
        ],
    }
