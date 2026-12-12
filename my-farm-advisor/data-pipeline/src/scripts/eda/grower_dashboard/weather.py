"""Weather aggregation for the grower dashboard.

One job: turn each field's ``daily_weather.csv`` into season metrics (rainfall
by month, cumulative GDD, heat and dry-spell counts) plus a multi-year
climatology so the dashboard can show anomalies.

GDD uses the same capped-average method and base/cap temperatures as the
field-season storyline skill, so grower numbers reconcile with field figures.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

GDD_BASE_C = 10.0  # 50 F
GDD_CAP_C = 30.0  # 86 F
RAIN_HEAVY_MM = 25.0
HOT_DAY_C = 32.0
FROST_C = 0.0
SEASON_START_MONTH = 3
SEASON_END_MONTH = 11
DRY_SPELL_MIN_DAYS = 14
DRY_SPELL_MAX_MM = 1.0


def load_weather(path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    return frame.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)


def daily_gdd(tmax: pd.Series, tmin: pd.Series) -> pd.Series:
    capped_max = np.minimum(pd.to_numeric(tmax, errors="coerce"), GDD_CAP_C)
    capped_min = np.minimum(pd.to_numeric(tmin, errors="coerce"), GDD_CAP_C)
    return ((capped_max + np.maximum(capped_min, GDD_BASE_C)) / 2.0 - GDD_BASE_C).clip(lower=0.0)


def season_frame(weather: pd.DataFrame, year: int) -> pd.DataFrame:
    start = date(year, SEASON_START_MONTH, 1)
    end = date(year, SEASON_END_MONTH, 30)
    frame = weather[weather["date"].dt.date.between(start, end)]
    return frame.sort_values("date").reset_index(drop=True)


def _longest_dry_spell(frame: pd.DataFrame) -> int:
    longest = run = 0
    for _, row in frame.iterrows():
        if row["date"].month < 5 or row["date"].month > 9:
            continue
        if float(row["PRECTOTCORR"]) < DRY_SPELL_MAX_MM:
            run += 1
            longest = max(longest, run)
        else:
            run = 0
    return longest


def season_metrics(weather: pd.DataFrame, year: int) -> dict:
    frame = weather.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = season_frame(frame, year)
    if frame.empty:
        return {}

    rain = pd.to_numeric(frame["PRECTOTCORR"], errors="coerce").fillna(0.0)
    tmax = pd.to_numeric(frame["T2M_MAX"], errors="coerce")
    tmin = pd.to_numeric(frame["T2M_MIN"], errors="coerce")
    frame = frame.assign(rain=rain, gdd=daily_gdd(tmax, tmin))

    monthly = (
        frame.assign(month=frame["date"].dt.month)
        .groupby("month")
        .agg(rain_mm=("rain", "sum"), gdd=("gdd", "sum"))
    )
    for month in range(SEASON_START_MONTH, SEASON_END_MONTH + 1):
        if month not in monthly.index:
            monthly.loc[month] = [0.0, 0.0]
    monthly = monthly.sort_index()

    # Hot days are counted, not averaged: a month-by-month view has to be able
    # to say "six hot days so far", so the daily flag is aggregated per month
    # and accumulated in the same pass as GDD.
    hot = (
        frame.assign(month=frame["date"].dt.month, hot=(tmax >= HOT_DAY_C).astype(int))
        .groupby("month")["hot"]
        .sum()
        .reindex(range(SEASON_START_MONTH, SEASON_END_MONTH + 1))
        .fillna(0)
        .astype(int)
    )
    hot_cum = hot.cumsum()

    cumulative = frame[["date", "gdd"]].copy()
    cumulative["gdd_cum"] = cumulative["gdd"].cumsum()
    month_end_cum = (
        cumulative.assign(month=cumulative["date"].dt.month)
        .groupby("month")["gdd_cum"]
        .last()
        .reindex(range(SEASON_START_MONTH, SEASON_END_MONTH + 1))
        .ffill()
        .fillna(0.0)
    )

    mid = frame[frame["date"].dt.month.between(6, 8)]
    return {
        "rain_mm": round(float(rain.sum()), 1),
        "gdd_total": round(float(frame["gdd"].sum()), 0),
        "monthly_rain": {int(m): round(float(v), 1) for m, v in monthly["rain_mm"].items()},
        "monthly_gdd": {int(m): round(float(v), 1) for m, v in monthly["gdd"].items()},
        "cumulative_gdd_by_month": {int(m): round(float(v), 1) for m, v in month_end_cum.items()},
        "monthly_hot_days": {int(m): int(v) for m, v in hot.items()},
        "cumulative_hot_days_by_month": {int(m): int(v) for m, v in hot_cum.items()},
        "hot_days": int((tmax >= HOT_DAY_C).sum()),
        "frost_days": int((tmin <= FROST_C).sum()),
        "heavy_rain_days": int((rain >= RAIN_HEAVY_MM).sum()),
        "max_daily_rain_mm": round(float(rain.max()), 1),
        "longest_dry_spell_days": _longest_dry_spell(frame),
        "mid_season_heat_days": int((mid["T2M_MAX"] >= HOT_DAY_C).sum()),
    }


def _merge_values(values: list[dict]) -> dict[int, float]:
    """Mean of one monthly/seasonal series across the years present."""

    if not values:
        return {}
    keys = sorted({int(k) for item in values for k in item})
    merged = {}
    for key in keys:
        present = [float(item[str(key)] if str(key) in item else item.get(key, np.nan)) for item in values]
        present = [v for v in present if v == v]
        merged[key] = round(float(np.mean(present)), 1) if present else 0.0
    return merged


def climatology(per_year: dict[int, dict]) -> dict:
    """Multi-year monthly means and the cumulative GDD envelope."""

    years = sorted(per_year)
    monthly_rain = _merge_values([per_year[y]["monthly_rain"] for y in years])
    cumulative = _merge_values([per_year[y]["cumulative_gdd_by_month"] for y in years])
    return {
        "years": years,
        "monthly_rain_mean": monthly_rain,
        "cumulative_gdd_mean": cumulative,
        "rain_mm_mean": round(float(np.mean([per_year[y]["rain_mm"] for y in years])), 1),
    }


def anomalies(per_year: dict[int, dict], year: int) -> dict:
    base = climatology(per_year)
    current = per_year[year]
    monthly = {}
    for month, value in current["monthly_rain"].items():
        mean = base["monthly_rain_mean"].get(month, 0.0)
        monthly[month] = round(value - mean, 1)
    return {
        "monthly_rain": monthly,
        "rain_mm": round(current["rain_mm"] - base["rain_mm_mean"], 1),
        "gdd_total": round(
            current["gdd_total"]
            - float(np.mean([per_year[y]["gdd_total"] for y in base["years"]])),
            0,
        ),
        "baseline_years": base["years"],
    }


def season_dates(year: int) -> list[date]:
    start = date(year, SEASON_START_MONTH, 1)
    end = date(year, SEASON_END_MONTH, 30)
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
