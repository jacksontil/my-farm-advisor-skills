"""Per-field drill-down data: one record per field-year.

Everything here is built from modules that already exist, so the drill-down
cannot drift from the farm view or from the Assignment 3 storyline:

* **NDVI curves** reuse :mod:`scripts.eda.grower_dashboard.curves` on the scene
  series already read for the peak ranking. No raster is opened twice.
* **Season weather** is literally the field-season storyline engine
  (``season_frame``, ``cumulative_gdd``, ``window_metrics``,
  ``detect_weather_events``), so a field-year drill-down and its storyline PNG
  carry the same rain total, the same GDD curve, and the same threshold events.

The record is deliberately *data*, not figures: 50 field-years of charts would
bloat the HTML, while the series themselves are cheap for the page to draw on
demand.
"""

from __future__ import annotations

import statistics

from scripts.eda.field_season_storyline import events as storyline_events
from scripts.eda.field_season_storyline import weather as storyline_weather
from scripts.eda.field_season_storyline.weather import (
    GDD_BASE_C,
    GDD_CAP_C,
    WINDOW_END,
    WINDOW_START,
    cumulative_gdd,
    window_metrics,
)

from scripts.eda.grower_dashboard import monthly
from scripts.eda.grower_dashboard.curves import (
    average_curves,
    grid_offsets,
    leave_one_out_mean,
    offset_for,
    season_curve,
)

#: Thresholds used by the storyline event detector. Kept here so the JSON a
#: reader sees on the page names the same numbers that raised each event.
EVENT_PARAMS = {
    **storyline_events.DEFAULTS,
}


def _events_for_season(season, year: int) -> list[dict]:
    found = storyline_events.detect_weather_events(season, EVENT_PARAMS)
    return [
        {
            "type": event.type,
            "date": event.start.isoformat(),
            "label": event.label,
            "severity": event.severity,
            "offset": offset_for(event.start.isoformat(), year),
        }
        for event in sorted(found, key=lambda item: (item.start, item.type))
    ]


def _weather_detail(frame, year: int) -> dict | None:
    from scripts.eda.field_season_storyline.weather import season_frame

    season = season_frame(frame, year, WINDOW_START, WINDOW_END)
    if season.empty:
        return None

    metrics = window_metrics(
        season,
        base_c=GDD_BASE_C,
        cap_c=GDD_CAP_C,
        heavy_rain_mm=EVENT_PARAMS["heavy_rain_mm"],
        hot_day_c=EVENT_PARAMS["hot_day_c"],
        frost_c=EVENT_PARAMS["frost_c"],
    )
    cumulative = cumulative_gdd(frame, year)
    window = cumulative[
        cumulative["date"].dt.date.between(
            season["date"].iloc[0], season["date"].iloc[-1]
        )
    ]

    # Monthly aggregates power the drill-down's month strip. They are built from
    # the same rows the daily arrays use, so the bars and the line cannot
    # disagree about what fell in July.
    daily = season.assign(
        month=[day.month for day in season["date"]],
        rain=season["PRECTOTCORR"].fillna(0.0),
        gdd=storyline_weather.daily_gdd(season["T2M_MAX"], season["T2M_MIN"]),
    )
    monthly_rain = {
        str(month): round(float(value), 1)
        for month, value in daily.groupby("month")["rain"].sum().items()
    }
    monthly_gdd = {
        str(month): round(float(value), 1)
        for month, value in daily.groupby("month")["gdd"].sum().items()
    }
    monthly_gdd_cum = {
        str(month): round(float(value), 0)
        for month, value in window.assign(month=window["date"].dt.month)
        .groupby("month")["gdd_cum"]
        .last()
        .items()
    }

    return {
        "precip": [round(float(value), 1) for value in season["PRECTOTCORR"].fillna(0.0)],
        "tmax": [round(float(value), 1) for value in season["T2M_MAX"]],
        "tmin": [round(float(value), 1) for value in season["T2M_MIN"]],
        "gdd_cum": [round(float(value), 0) for value in window["gdd_cum"]],
        "monthly_rain": monthly_rain,
        "monthly_gdd": monthly_gdd,
        "monthly_gdd_cum": monthly_gdd_cum,
        "metrics": {
            "precip_mm": round(metrics["precip_mm"], 0),
            "gdd": round(metrics["gdd"], 0),
            "hot_days": metrics["hot_days"],
            "frost_days": metrics["frost_days"],
            "heavy_rain_days": metrics["heavy_rain_days"],
            "tmax_max_c": round(metrics["tmax_max_c"], 1),
            "tmax_max_date": metrics["tmax_max_date"],
            "tmin_min_c": round(metrics["tmin_min_c"], 1),
            "tmin_min_date": metrics["tmin_min_date"],
            "tmean_c": round(metrics["tmean_c"], 1),
        },
        "events": _events_for_season(season, year),
    }


def build_field_detail(
    grower,
    *,
    year: int,
    years,
    rendered_years=None,
    crops_by_year: dict[int, dict[str, dict]],
    ndvi_all_years: dict[int, dict[str, dict]],
    weather_frames: dict,
) -> dict[str, dict]:
    """One drill-down record per field for ``year``.

    ``ndvi_all_years`` must cover every supported year (not just the rendered
    ones): the leave-one-out baseline needs the other seasons. ``years`` is the
    crop-history span; ``rendered_years`` marks which of those years actually
    have a page, so the table only offers a click that will land somewhere.
    """

    rendered = set(rendered_years if rendered_years is not None else years)
    offsets = grid_offsets(year)
    farm_curves = {
        item.field_id: season_curve(
            ((ndvi_all_years.get(year) or {}).get(item.field_id) or {}).get("series") or [],
            year,
            offsets,
        )
        for item in grower.fields
    }
    farm_mean = average_curves([curve for curve in farm_curves.values() if curve], offsets)

    detail: dict[str, dict] = {}
    for item in grower.fields:
        curves_by_year = {
            candidate: season_curve(
                ((ndvi_all_years.get(candidate) or {}).get(item.field_id) or {}).get("series") or [],
                candidate,
                offsets,
            )
            for candidate in years
        }
        own_mean = leave_one_out_mean(curves_by_year, offsets, exclude_year=year)

        peak = (ndvi_all_years.get(year) or {}).get(item.field_id)
        scenes = [
            [offset_for(scene["date"], year), round(float(scene["mean"]), 3)]
            for scene in (peak or {}).get("series") or []
        ]

        crop_history = []
        for candidate in years:
            candidate_peak = (ndvi_all_years.get(candidate) or {}).get(item.field_id) or {}
            crop = (crops_by_year.get(candidate) or {}).get(item.field_id) or {}
            crop_history.append(
                {
                    "year": candidate,
                    "crop": crop.get("name"),
                    "peak_ndvi": candidate_peak.get("value"),
                    "peak_date": candidate_peak.get("date"),
                    "rendered": candidate in rendered,
                }
            )

        frame = weather_frames.get(item.field_id)
        detail[item.field_id] = {
            "ndvi": {
                "scenes": scenes,
                "own_mean": own_mean,
                "farm_mean": farm_mean,
                "peak": peak.get("value") if peak else None,
                "peak_date": peak.get("date") if peak else None,
                "scene_count": len(scenes),
                # Month means, with a real null where no cloud-free pass fell in
                # that month: the strip has to show the gap, not fill it.
                "monthly": {
                    str(month): monthly.month_ndvi((peak or {}).get("series") or [], month)
                    for month in monthly.MONTHS
                },
            },
            "crop_history": crop_history,
            "weather": _weather_detail(frame, year) if frame is not None else None,
        }
    return detail


def soil_farm_average(soil_rows: list[dict]) -> dict:
    """Farm-average raw value and subscore for each soil component.

    Drainage is categorical, so it is reported as a modal class rather than an
    averaged number that would mean nothing.
    """

    rows = [row for row in soil_rows if row.get("components")]
    if not rows:
        return {}

    average: dict[str, dict] = {}
    for key in ("organic_matter", "ph", "awc"):
        raws = [
            row["components"][key]["raw"]
            for row in rows
            if row["components"].get(key) and isinstance(row["components"][key]["raw"], (int, float))
        ]
        scores = [
            row["components"][key]["score"]
            for row in rows
            if row["components"].get(key) and row["components"][key]["score"] is not None
        ]
        average[key] = {
            "raw": round(statistics.fmean(raws), 2) if raws else None,
            "score": round(statistics.fmean(scores), 1) if scores else None,
            "n": len(scores),
        }

    drainage = [
        str(row["components"]["drainage"]["raw"])
        for row in rows
        if row["components"].get("drainage") and row["components"]["drainage"].get("raw")
    ]
    average["drainage"] = {
        "raw": statistics.mode(drainage) if drainage else None,
        "score": round(statistics.fmean([
            row["components"]["drainage"]["score"]
            for row in rows
            if row["components"].get("drainage")
            and row["components"]["drainage"].get("score") is not None
        ]), 1) if drainage else None,
        "n": len(drainage),
    }
    return average
