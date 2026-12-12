"""Month-by-month view: the season as it stood at the end of each month.

The slider answers a different question from the year dropdown. A year view is
the finished season; a month view is what a grower could have known on the last
day of that month. That distinction drives every rule here:

* **NDVI on the map is the month's own scenes**, not a running maximum. A month
  with no cloud-free pass is ``None`` -- drawn grey and labelled "no clear
  scene". An interpolated or carried-forward value would be invented evidence.
* **Fields to watch use only data available through the month end.** The NDVI
  input is the highest scene mean from March 1 to that date, and the baseline is
  the same through-month figure in the field's other years. Comparing a
  through-month number with a full-season mean would make every field look
  short in spring.
* **Rain, GDD, and hot days are cumulative from March 1**, compared with the
  multi-year average at the same point in the season, so "18 mm behind" means
  behind *by July*, not behind for the year.
* **Bare soil is not a canopy signal.** Scenes below :data:`CANOPY_FLOOR` are
  soil, residue, snow, or water. They stay on the map and the monthly chart (the
  measurement is real) but are withheld from the risk model, which ranks the
  field on soil alone until a scene clears the floor.

Nothing here re-reads the runtime tree: the scenes and daily weather are the
same objects the farm view uses.
"""

from __future__ import annotations

import calendar
import statistics
from datetime import date

from scripts.eda.grower_dashboard import risk

MONTHS = tuple(range(3, 12))
MONTH_LABELS = {month: date(2001, month, 1).strftime("%b") for month in MONTHS}

#: Scene-level NDVI below this is mostly soil, residue, snow, or water, not a
#: crop canopy. Two Iowa fields read 0.005 and 0.004 on 2025-03-06 -- real
#: Sentinel-2 means over snow -- and the risk model's "0.08 below the mean is
#: full risk" scale would have called them the worst fields on the farm. The
#: as-of ranking therefore withholds the NDVI component until a field's
#: through-month maximum clears the floor; the map, the monthly chart, and the
#: hover still show the raw measured value, because that is what the satellite
#: saw. Fields below the floor are ranked on soil alone and the note says so.
CANOPY_FLOOR = 0.30


def month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def month_ndvi(scenes: list[dict] | None, month: int) -> dict | None:
    """Mean of the scenes inside one calendar month, or ``None``.

    ``None`` is a real answer here: no clear pass that month. The caller must
    draw a gap rather than fall back to a neighbouring month.
    """

    picks = [
        scene
        for scene in (scenes or [])
        if int(str(scene["date"])[5:7]) == month and scene.get("mean") is not None
    ]
    if not picks:
        return None
    return {
        "value": round(statistics.fmean(float(scene["mean"]) for scene in picks), 3),
        "n": len(picks),
        "dates": sorted(str(scene["date"])[:10] for scene in picks),
    }


def through_month_ndvi(scenes: list[dict] | None, year: int, month: int) -> dict | None:
    """Highest scene mean from March 1 to the end of ``month``.

    This is the risk model's NDVI input in as-of mode. It is a maximum of
    measured scenes, not an interpolation, and it is ``None`` when the field has
    no clear pass yet -- which is a soil-only ranking, not a sick field.
    """

    cutoff = month_end(year, month)
    picks = [
        scene
        for scene in (scenes or [])
        if scene.get("mean") is not None
        and date.fromisoformat(str(scene["date"])[:10]) <= cutoff
    ]
    if not picks:
        return None
    best = max(picks, key=lambda scene: float(scene["mean"]))
    return {
        "value": round(float(best["mean"]), 3),
        "date": str(best["date"])[:10],
        "n": len(picks),
    }


def canopy_ndvi(scenes: list[dict] | None, year: int, month: int) -> dict | None:
    """Through-month maximum, but only once it is a canopy measurement.

    ``None`` here means "no NDVI input to the risk model yet" (no scene, or
    only bare-soil/snow scenes), which ranks the field on soil alone. The map
    keeps showing the raw month mean regardless.
    """

    record = through_month_ndvi(scenes, year, month)
    if record is None or record["value"] < CANOPY_FLOOR:
        return None
    return record


def to_date_weather(grower_year: dict, month: int) -> dict:
    """Season-to-date rain, GDD, and hot days at the end of ``month``."""

    span = [candidate for candidate in MONTHS if candidate <= month]
    return {
        "rain_mm": round(
            sum(grower_year["monthly_rain"].get(candidate, 0.0) for candidate in span), 1
        ),
        "gdd": round(grower_year["cumulative_gdd_by_month"].get(month, 0.0), 0),
        "hot_days": int(
            sum(grower_year.get("monthly_hot_days", {}).get(candidate, 0) for candidate in span)
        ),
    }


def month_baseline(grower_weather: dict[int, dict]) -> dict[str, dict]:
    """Multi-year average of the to-date values, computed at the same dates.

    Averaging full-season totals and calling it a "to-date mean" would compare
    August with November; each month gets the mean of that month's to-date
    figure in every year on disk.
    """

    years = sorted(year for year, item in grower_weather.items() if item)
    baseline: dict[str, dict] = {}
    for month in MONTHS:
        rows = [to_date_weather(grower_weather[year], month) for year in years]
        baseline[str(month)] = {
            "rain_mm": round(statistics.fmean(row["rain_mm"] for row in rows), 1) if rows else 0.0,
            "gdd": round(statistics.fmean(row["gdd"] for row in rows), 0) if rows else 0.0,
            "hot_days": round(statistics.fmean(row["hot_days"] for row in rows), 1) if rows else 0.0,
            "years": years,
        }
    return baseline


def _delta(current: dict, base: dict) -> dict:
    return {
        "rain_mm": round(current["rain_mm"] - base["rain_mm"], 1),
        "gdd": round(current["gdd"] - base["gdd"], 0),
        "hot_days": round(current["hot_days"] - base["hot_days"], 1),
    }


def build_months(
    grower,
    *,
    year: int,
    years,
    crops: dict[str, dict],
    ndvi_scenes: dict[str, dict[int, dict | None]],
    soil_by_field: dict[str, dict | None],
    grower_weather: dict[int, dict],
    baseline: dict[str, dict],
) -> dict[str, dict]:
    """One record per month for ``year``.

    ``ndvi_scenes`` is ``{field_id: {year: peak record}}`` where the record
    carries the full scene ``series``. ``grower_weather`` must cover every year
    on disk, because the as-of baseline needs the other seasons.
    """

    if not grower_weather.get(year):
        # No complete weather year means no honest to-date numbers; an empty
        # month list makes the page say so instead of drawing zeros.
        return {}

    months: dict[str, dict] = {}
    for month in MONTHS:
        label = MONTH_LABELS[month]
        ndvi_month: dict[str, dict | None] = {}
        as_of_records: list[dict] = []
        series_by_field: dict[str, dict[int, float | None]] = {}
        below_floor: list[str] = []

        for item in grower.fields:
            field_scenes = {
                candidate: ((ndvi_scenes.get(item.field_id) or {}).get(candidate) or {}).get("series")
                or []
                for candidate in years
            }
            ndvi_month[item.field_id] = month_ndvi(field_scenes.get(year) or [], month)

            through_by_year: dict[int, float | None] = {}
            for candidate in years:
                canopy = canopy_ndvi(field_scenes.get(candidate) or [], candidate, month)
                through_by_year[candidate] = canopy["value"] if canopy else None
            series_by_field[item.field_id] = through_by_year

            current = canopy_ndvi(field_scenes.get(year) or [], year, month)
            raw = through_month_ndvi(field_scenes.get(year) or [], year, month)
            if current is None and raw is not None:
                below_floor.append(item.field_id)

            as_of_records.append(
                {
                    "field_id": item.field_id,
                    "acres": item.acres,
                    "crop": crops.get(item.field_id),
                    "ndvi": current,
                    "soil": soil_by_field.get(item.field_id),
                    "missing": [],
                }
            )

        weather = to_date_weather(grower_weather[year], month)
        base_row = baseline.get(str(month)) or {"rain_mm": 0.0, "gdd": 0.0, "hot_days": 0.0}
        change = _delta(weather, base_row)
        wet = risk.is_wet_year(change["rain_mm"])

        present = [record for record in ndvi_month.values() if record]
        baselines = risk.ndvi_baselines(series_by_field, year)
        as_of_rows = risk.build_risk_rows(
            as_of_records,
            baselines,
            wet_year=wet,
            horizon=month_end(year, month).strftime("%b %d"),
        )
        note = risk.risk_note(wet, horizon=month_end(year, month).strftime("%b %d"))
        if below_floor:
            note += (
                f" NDVI under {CANOPY_FLOOR:.2f} is bare soil, residue, snow, or water rather than"
                " canopy, so fields whose best scene is still below it are ranked on soil alone"
                f" at this date ({', '.join(sorted(below_floor))})."
            )

        months[str(month)] = {
            "month": month,
            "label": label,
            "as_of": month_end(year, month).isoformat(),
            "weather": weather,
            "delta": change,
            "ndvi": ndvi_month,
            "avg_ndvi": round(statistics.fmean(row["value"] for row in present), 3)
            if present
            else None,
            "ndvi_n": len(present),
            "no_scene": [field_id for field_id, record in ndvi_month.items() if not record],
            "below_floor": sorted(below_floor),
            "risk_table": as_of_rows,
            "risk_note": note,
            "wet_year": wet,
        }
    return months
