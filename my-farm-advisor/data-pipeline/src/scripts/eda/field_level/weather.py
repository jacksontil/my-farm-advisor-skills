"""Growing-season weather aggregation.

The pipeline stores daily NASA POWER values at each field centroid. This module
turns them into field-year growing-season metrics:

* May 1 - Sep 30 (153 days);
* precipitation sum in mm;
* corn GDD with base 10 C and upper cap 30 C;
* mean daily temperature in C.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SEASON_START_MONTH = 5
SEASON_END_MONTH = 9
GDD_BASE_C = 10.0
GDD_CAP_C = 30.0
EXPECTED_SEASON_DAYS = 153


def daily_gdd(tmax: pd.Series, tmin: pd.Series) -> pd.Series:
    """Daily corn GDD using the capped-average method."""

    tmax = pd.to_numeric(tmax, errors="coerce")
    tmin = pd.to_numeric(tmin, errors="coerce")
    return (
        (np.minimum(tmax, GDD_CAP_C) + np.maximum(tmin, GDD_BASE_C)) / 2.0
        - GDD_BASE_C
    ).clip(lower=0.0)


def seasonal_weather(
    weather: pd.DataFrame,
    start_month: int = SEASON_START_MONTH,
    end_month: int = SEASON_END_MONTH,
) -> pd.DataFrame:
    """Aggregate daily weather into one row per grower/farm/field/year."""

    frame = weather.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date", "field_id"])
    frame["year"] = frame["date"].dt.year
    frame["month"] = frame["date"].dt.month
    season = frame[frame["month"].between(start_month, end_month)].copy()
    season["gdd"] = daily_gdd(season["T2M_MAX"], season["T2M_MIN"])

    keys = ["grower_slug", "farm_slug", "field_id", "year"]
    result = (
        season.groupby(keys, dropna=False)
        .agg(
            precip_mm=("PRECTOTCORR", "sum"),
            gdd=("gdd", "sum"),
            tmean_c=("T2M", "mean"),
            season_days=("date", "nunique"),
        )
        .reset_index()
        .sort_values(keys)
    )
    result["year"] = result["year"].astype(int)
    return result


def weather_summary(field_year: pd.DataFrame) -> pd.DataFrame:
    grouped = (
        field_year.groupby(["grower_slug"], dropna=False)
        .agg(
            n_field_years=("field_id", "size"),
            n_fields=("field_id", "nunique"),
            precip_mean_mm=("precip_mm", "mean"),
            precip_median_mm=("precip_mm", "median"),
            precip_sd_mm=("precip_mm", "std"),
            precip_min_mm=("precip_mm", "min"),
            precip_max_mm=("precip_mm", "max"),
            gdd_mean=("gdd", "mean"),
            gdd_median=("gdd", "median"),
            gdd_sd=("gdd", "std"),
            gdd_min=("gdd", "min"),
            gdd_max=("gdd", "max"),
            tmean_mean_c=("tmean_c", "mean"),
            tmean_median_c=("tmean_c", "median"),
            tmean_sd_c=("tmean_c", "std"),
            tmean_min_c=("tmean_c", "min"),
            tmean_max_c=("tmean_c", "max"),
        )
        .reset_index()
        .sort_values("grower_slug")
    )
    return grouped


def weather_by_year(field_year: pd.DataFrame) -> pd.DataFrame:
    return (
        field_year.groupby(["grower_slug", "year"], dropna=False)
        .agg(
            n_fields=("field_id", "nunique"),
            precip_mean_mm=("precip_mm", "mean"),
            gdd_mean=("gdd", "mean"),
            tmean_mean_c=("tmean_c", "mean"),
        )
        .reset_index()
        .sort_values(["grower_slug", "year"])
    )


def field_mean_sensitivity(field_year: pd.DataFrame) -> pd.DataFrame:
    """One observation per field, used as a pseudo-replication check."""

    return (
        field_year.groupby(["grower_slug", "field_id"], dropna=False)
        .agg(
            precip_mean_mm=("precip_mm", "mean"),
            gdd_mean=("gdd", "mean"),
            tmean_mean_c=("tmean_c", "mean"),
        )
        .reset_index()
        .sort_values(["grower_slug", "field_id"])
    )
