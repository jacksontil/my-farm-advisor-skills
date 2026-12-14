"""Input contract checks for the field-level EDA.

The checks are intentionally boring and explicit. A wrong CDL year, a missing
weather field, or a silently changed CRS should stop the run before a figure
is rendered.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from .load import FarmInfo
from .weather import EXPECTED_SEASON_DAYS, SEASON_END_MONTH, SEASON_START_MONTH

AREA_TOLERANCE_ACRES = 1.0
PCT_SUM_TOLERANCE = 5.0


def _row(checks: list[dict], check: str, status: str, detail: str) -> None:
    checks.append({"check": check, "status": status, "detail": detail})


def run_qa(
    farms: list[FarmInfo],
    geometry: pd.DataFrame,
    cdl: pd.DataFrame,
    weather: pd.DataFrame,
    cdl_years: list[int],
    weather_start_year: int,
    weather_end_year: int,
) -> tuple[pd.DataFrame, list[str]]:
    checks: list[dict] = []
    critical: list[str] = []

    def fail(check: str, detail: str) -> None:
        _row(checks, check, "FAIL", detail)
        critical.append(f"{check}: {detail}")

    _row(checks, "farm_count", "PASS", f"{len(farms)} farms discovered")
    if len(farms) < 2:
        _row(checks, "cross_grower", "WARN", "fewer than two farms; comparisons are thin")

    geometry_fields = set(geometry["field_id"].astype(str))

    duplicate_ids = geometry["field_id"].astype(str)[
        geometry["field_id"].astype(str).duplicated()
    ]
    if duplicate_ids.any():
        fail("unique_field_ids", f"duplicate field ids: {sorted(set(duplicate_ids))}")
    else:
        _row(checks, "unique_field_ids", "PASS", f"{len(geometry_fields)} unique fields")

    area_diff = geometry["area_diff_acres"].abs()
    max_area_diff = float(area_diff.max()) if len(area_diff) else float("nan")
    if max_area_diff > AREA_TOLERANCE_ACRES:
        fail(
            "area_crosscheck",
            f"computed vs stored area differs by {max_area_diff:.3f} ac "
            f"(tolerance {AREA_TOLERANCE_ACRES} ac)",
        )
    else:
        _row(
            checks,
            "area_crosscheck",
            "PASS",
            f"max computed-vs-stored area difference {max_area_diff:.3f} ac",
        )

    for farm in farms:
        prefix = f"{farm.grower_slug}/{farm.farm_slug}"
        farm_geometry = geometry[
            (geometry["grower_slug"] == farm.grower_slug)
            & (geometry["farm_slug"] == farm.farm_slug)
        ]
        if len(farm_geometry) != farm.field_count:
            fail(
                "field_count",
                f"{prefix}: boundary has {farm.field_count} fields, "
                f"geometry produced {len(farm_geometry)}",
            )
        else:
            _row(checks, "field_count", "PASS", f"{prefix}: {len(farm_geometry)} fields")

        states = set(farm_geometry["state"].astype(str))
        counties = set(farm_geometry["county"].astype(str))
        if len(states) != 1 or len(counties) != 1:
            fail(
                "farm_state_county",
                f"{prefix}: expected one state/county, got states={sorted(states)} "
                f"counties={sorted(counties)}",
            )
        else:
            _row(
                checks,
                "farm_state_county",
                "PASS",
                f"{prefix}: {next(iter(states))} / {next(iter(counties))}",
            )

        farm_cdl = cdl[
            (cdl["grower_slug"] == farm.grower_slug)
            & (cdl["farm_slug"] == farm.farm_slug)
        ].copy()
        if farm_cdl.empty:
            fail("cdl_coverage", f"{prefix}: no CDL rows")
        else:
            farm_cdl["year"] = farm_cdl["year"].astype(int)
            years_present = sorted(farm_cdl["year"].unique())
            if years_present != sorted(cdl_years):
                fail(
                    "cdl_years",
                    f"{prefix}: CDL years {years_present} != requested {sorted(cdl_years)}",
                )
            field_years = farm_cdl.groupby(["field_id", "year"]).size().reset_index(name="n")
            expected = len(farm_geometry) * len(cdl_years)
            if len(field_years) != expected:
                fail(
                    "cdl_field_year_coverage",
                    f"{prefix}: {len(field_years)} field-year rows, expected {expected}",
                )
            else:
                _row(
                    checks,
                    "cdl_field_year_coverage",
                    "PASS",
                    f"{prefix}: {len(field_years)} field-year rows",
                )
            pct_sums = farm_cdl.groupby(["field_id", "year"])["pct"].sum()
            bad_sums = pct_sums[(pct_sums - 100.0).abs() > PCT_SUM_TOLERANCE]
            if len(bad_sums):
                fail(
                    "cdl_pct_sums",
                    f"{prefix}: {len(bad_sums)} field-years have pct sum outside "
                    f"100 +/- {PCT_SUM_TOLERANCE}",
                )
            else:
                _row(checks, "cdl_pct_sums", "PASS", f"{prefix}: pct sums within tolerance")
            if (farm_cdl["pixel_count"] < 0).any():
                fail("cdl_pixel_count", f"{prefix}: negative pixel_count rows")
            else:
                _row(checks, "cdl_pixel_count", "PASS", f"{prefix}: non-negative pixels")

        farm_weather = weather[
            (weather["grower_slug"] == farm.grower_slug)
            & (weather["farm_slug"] == farm.farm_slug)
        ].copy()
        if farm_weather.empty:
            fail("weather_coverage", f"{prefix}: no weather rows")
            continue
        farm_weather["date"] = pd.to_datetime(farm_weather["date"], errors="coerce")
        expected_days = (
            date(weather_end_year, 12, 31) - date(weather_start_year, 1, 1)
        ).days + 1
        days_per_field = farm_weather.groupby("field_id")["date"].nunique()
        bad_days = days_per_field[days_per_field != expected_days]
        if len(bad_days) or len(days_per_field) != len(farm_geometry):
            fail(
                "weather_days",
                f"{prefix}: {len(days_per_field)} fields, "
                f"{len(bad_days)} with != {expected_days} unique days",
            )
        else:
            _row(
                checks,
                "weather_days",
                "PASS",
                f"{prefix}: {len(days_per_field)} fields x {expected_days} days",
            )
        duplicates = farm_weather.duplicated(["field_id", "date"]).sum()
        if duplicates:
            fail("weather_duplicates", f"{prefix}: {duplicates} duplicate field/date rows")
        else:
            _row(checks, "weather_duplicates", "PASS", f"{prefix}: no duplicate dates")

        season = farm_weather[
            farm_weather["month"].between(SEASON_START_MONTH, SEASON_END_MONTH)
        ]
        season_days = season.groupby(["field_id", "year"])["date"].nunique()
        bad_season = season_days[season_days != EXPECTED_SEASON_DAYS]
        if len(bad_season):
            fail(
                "weather_season_days",
                f"{prefix}: {len(bad_season)} field-years have != "
                f"{EXPECTED_SEASON_DAYS} May-Sep days",
            )
        else:
            _row(
                checks,
                "weather_season_days",
                "PASS",
                f"{prefix}: all field-years have {EXPECTED_SEASON_DAYS} May-Sep days",
            )

        numeric = farm_weather[["T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"]]
        if numeric.isna().any().any():
            fail("weather_nulls", f"{prefix}: null weather values present")
        else:
            _row(checks, "weather_nulls", "PASS", f"{prefix}: no null weather values")
        if (farm_weather["PRECTOTCORR"] < 0).any():
            fail("weather_precip", f"{prefix}: negative daily precipitation")
        if (farm_weather["T2M_MIN"] > farm_weather["T2M_MAX"]).any():
            fail("weather_temperature", f"{prefix}: T2M_MIN > T2M_MAX")
        else:
            _row(
                checks,
                "weather_temperature",
                "PASS",
                f"{prefix}: daily min <= max",
            )

    return pd.DataFrame(checks), critical
