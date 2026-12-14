"""Daily weather aggregation for a field-season storyline.

All calculations use the field's own ``weather/daily_weather.csv`` (NASA
POWER at the field centroid). Two windows matter:

* the storyline window, Mar 1 - Nov 30, which matches the Sentinel scene
  season and captures spring/fall frost;
* the Assignment 2 reconciliation window, May 1 - Sep 30.

GDD uses the capped-average method with a state base temperature. The US Corn
Belt default is 50 F base / 86 F cap, i.e. 10 C / 30 C.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

WINDOW_START = (3, 1)
WINDOW_END = (11, 30)
MAY_SEP_START = (5, 1)
MAY_SEP_END = (9, 30)

GDD_BASE_C = 10.0
GDD_CAP_C = 30.0


def window_dates(year: int, start: tuple[int, int], end: tuple[int, int]) -> tuple[date, date]:
    return date(year, start[0], start[1]), date(year, end[0], end[1])


def window_days(year: int) -> int:
    start, end = window_dates(year, WINDOW_START, WINDOW_END)
    return (end - start).days + 1


def daily_gdd(
    tmax: pd.Series,
    tmin: pd.Series,
    base_c: float = GDD_BASE_C,
    cap_c: float = GDD_CAP_C,
) -> pd.Series:
    """Daily growing degree days using the capped-average method."""

    tmax = pd.to_numeric(tmax, errors="coerce")
    tmin = pd.to_numeric(tmin, errors="coerce")
    capped_max = np.minimum(tmax, cap_c)
    capped_min = np.minimum(tmin, cap_c)
    return (
        (capped_max + np.maximum(capped_min, base_c)) / 2.0 - base_c
    ).clip(lower=0.0)


def season_frame(
    weather: pd.DataFrame,
    year: int,
    start: tuple[int, int] = WINDOW_START,
    end: tuple[int, int] = WINDOW_END,
) -> pd.DataFrame:
    """Rows inside one calendar window, sorted by date."""

    frame = weather.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.date
    first, last = window_dates(year, start, end)
    frame = frame[frame["date"].between(first, last)]
    return frame.sort_values("date").reset_index(drop=True)


def cumulative_gdd(
    weather: pd.DataFrame,
    year: int,
    base_c: float = GDD_BASE_C,
    cap_c: float = GDD_CAP_C,
) -> pd.DataFrame:
    """Cumulative GDD from Jan 1 through Nov 30 of ``year``.

    Accumulating from Jan 1 is the standard crop-reporting convention and keeps
    the March value of the plotted curve non-zero.
    """

    frame = weather.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame[frame["date"].dt.year == year].copy()
    frame = frame[frame["date"] <= pd.Timestamp(date(year, 11, 30))].sort_values("date")
    frame["gdd"] = daily_gdd(frame["T2M_MAX"], frame["T2M_MIN"], base_c, cap_c)
    frame["gdd_cum"] = frame["gdd"].cumsum()
    return frame[["date", "gdd", "gdd_cum"]].reset_index(drop=True)


def window_metrics(
    frame: pd.DataFrame,
    base_c: float = GDD_BASE_C,
    cap_c: float = GDD_CAP_C,
    heavy_rain_mm: float = 25.0,
    hot_day_c: float = 32.0,
    frost_c: float = 0.0,
) -> dict:
    """Summary metrics for a weather window."""

    if frame.empty:
        raise ValueError("weather window is empty")

    precip = pd.to_numeric(frame["PRECTOTCORR"], errors="coerce")
    tmax = pd.to_numeric(frame["T2M_MAX"], errors="coerce")
    tmin = pd.to_numeric(frame["T2M_MIN"], errors="coerce")
    tmean = pd.to_numeric(frame["T2M"], errors="coerce")
    gdd = daily_gdd(tmax, tmin, base_c, cap_c)
    dates = pd.to_datetime(frame["date"])

    hottest_index = tmax.idxmax()
    coldest_index = tmin.idxmin()

    return {
        "days": int(len(frame)),
        "precip_mm": float(precip.sum()),
        "gdd": float(gdd.sum()),
        "tmean_c": float(tmean.mean()),
        "tmax_max_c": float(tmax.max()),
        "tmax_max_date": dates.loc[hottest_index].date().isoformat(),
        "tmin_min_c": float(tmin.min()),
        "tmin_min_date": dates.loc[coldest_index].date().isoformat(),
        "hot_days": int((tmax >= hot_day_c).sum()),
        "frost_days": int((tmin <= frost_c).sum()),
        "heavy_rain_days": int((precip >= heavy_rain_mm).sum()),
    }
