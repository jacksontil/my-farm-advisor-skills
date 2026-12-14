"""Runtime discovery and loading for the field-level EDA subskill.

All paths come from :mod:`scripts.lib.paths`, so the command must run from the
installed runtime source copy (or with the repo ``src`` on ``PYTHONPATH`` and
``DATA_PIPELINE_DATA_ROOT`` pointing at a runtime tree).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import geopandas as gpd
import pandas as pd

from scripts.lib.paths import (
    GROWERS_ROOT,
    SHARED_ROOT,
    farm_boundary_path,
    farm_cdl_year_table_path,
    farm_weather_path,
    shared_geoadmin_counties_dir,
    shared_geoadmin_states_dir,
)
from scripts.lib.us_states import state_abbr_from_fips

_DEMO_SUFFIX = " Demo Farm"

# Panel/figure order follows the assignment story (Illinois, Iowa, Nebraska)
# rather than grower directory or postal-code order.
STATE_ORDER = ("IL", "IA", "NE")


def state_sort_key(state: str) -> tuple[int, str]:
    state = str(state or "").upper()
    try:
        return (STATE_ORDER.index(state), state)
    except ValueError:
        return (len(STATE_ORDER), state)


def field_sort_key(field_id: str) -> tuple[tuple[int, int | str], ...]:
    """Natural sort for field ids so ``*-2`` precedes ``*-10``."""

    parts = re.split(r"(\d+)", str(field_id))
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part) for part in parts if part
    )


class DataContractError(RuntimeError):
    """Raised when a required input is missing or violates the schema."""


@dataclass(frozen=True)
class FarmInfo:
    grower_slug: str
    farm_slug: str
    grower_name: str
    farm_name: str
    state: str
    state_fips: str
    county: str
    boundary_path: Path
    field_count: int

    @property
    def short_name(self) -> str:
        name = self.farm_name.strip()
        if name.endswith(_DEMO_SUFFIX):
            return name[: -len(_DEMO_SUFFIX)]
        return name or self.state or self.farm_slug

    @property
    def label(self) -> str:
        return f"{self.short_name} ({self.county} County, {self.state})"


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _first_feature_properties(boundary: gpd.GeoDataFrame) -> dict:
    if boundary.empty:
        raise DataContractError("boundary has no features")
    return dict(boundary.iloc[0].drop(labels=["geometry"]).to_dict())


def _normalise_fips(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none"}:
        return ""
    if text.endswith(".0"):
        text = text[:-2]
    if text.isdigit():
        text = str(int(text))
    return text.zfill(2)


def discover_farms(
    growers_root: Path | None = None,
    grower_slugs: Iterable[str] | None = None,
) -> list[FarmInfo]:
    """Return farms that have a canonical boundary file.

    Discovery is intentionally permissive about extra grower directories but
    strict about the three inputs the EDA needs: boundary, CDL tables, and
    weather table. The latter two are checked when loaded so ``--dry-run`` can
    report every missing input instead of failing on the first one.
    """

    root = Path(growers_root) if growers_root is not None else GROWERS_ROOT
    if not root.exists():
        raise DataContractError(f"growers root does not exist: {root}")

    wanted = {str(slug).strip() for slug in (grower_slugs or []) if str(slug).strip()}
    farms: list[FarmInfo] = []

    for grower_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        if wanted and grower_dir.name not in wanted:
            continue
        farms_dir = grower_dir / "farms"
        if not farms_dir.is_dir():
            continue

        grower_meta = _read_json(grower_dir / "grower.json")
        grower_name = str(
            grower_meta.get("display_name") or grower_meta.get("grower_slug") or grower_dir.name
        )

        for farm_dir in sorted(path for path in farms_dir.iterdir() if path.is_dir()):
            boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
            if not boundary_path.exists():
                continue

            boundary = gpd.read_file(boundary_path)
            if boundary.empty:
                raise DataContractError(f"boundary has no features: {boundary_path}")
            props = _first_feature_properties(boundary)
            farm_meta = _read_json(farm_dir / "farm.json")
            state_fips = _normalise_fips(props.get("state_fips"))
            state = str(props.get("state") or "").strip().upper()
            if not state:
                state = state_abbr_from_fips(state_fips)
            if not state:
                state = str(farm_meta.get("state") or "").strip().upper()

            farms.append(
                FarmInfo(
                    grower_slug=grower_dir.name,
                    farm_slug=farm_dir.name,
                    grower_name=grower_name,
                    farm_name=str(
                        farm_meta.get("display_name")
                        or farm_meta.get("farm_slug")
                        or farm_dir.name
                    ),
                    state=state,
                    state_fips=state_fips,
                    county=str(props.get("county") or "").strip(),
                    boundary_path=boundary_path,
                    field_count=int(len(boundary)),
                )
            )

    if not farms:
        raise DataContractError(
            "no farms with boundary/field_boundaries.geojson found under "
            f"{root}; check DATA_PIPELINE_DATA_ROOT and --growers"
        )
    farms.sort(key=lambda farm: (state_sort_key(farm.state), farm.grower_slug))
    return farms


def load_boundaries(farm: FarmInfo) -> gpd.GeoDataFrame:
    boundary = gpd.read_file(farm.boundary_path)
    if boundary.empty:
        raise DataContractError(f"empty boundary: {farm.boundary_path}")
    if boundary.crs is None:
        boundary = boundary.set_crs("EPSG:4326")
    if not boundary.crs.is_geographic:
        raise DataContractError(
            f"expected EPSG:4326/CRS84 boundary, got {boundary.crs}: {farm.boundary_path}"
        )
    required = {"field_id", "area_acres"}
    missing = required - set(boundary.columns)
    if missing:
        raise DataContractError(
            f"boundary missing columns {sorted(missing)}: {farm.boundary_path}"
        )
    if boundary["field_id"].astype(str).duplicated().any():
        raise DataContractError(f"duplicate field_id values: {farm.boundary_path}")
    return boundary


def cdl_years_from_args(start_year: int, end_year: int) -> list[int]:
    if start_year > end_year:
        raise DataContractError(f"CDL start year {start_year} > end year {end_year}")
    return list(range(start_year, end_year + 1))


def load_cdl(farm: FarmInfo, years: Sequence[int]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for year in years:
        path = farm_cdl_year_table_path(farm.grower_slug, farm.farm_slug, int(year))
        if not path.exists():
            raise DataContractError(f"missing CDL table for {year}: {path}")
        frame = pd.read_csv(path)
        required = {"field_id", "year", "crop_code", "crop_name", "pixel_count", "pct"}
        missing = required - set(frame.columns)
        if missing:
            raise DataContractError(f"CDL table missing columns {sorted(missing)}: {path}")
        frame["field_id"] = frame["field_id"].astype(str)
        frame["crop_name"] = frame["crop_name"].fillna("Unknown").astype(str)
        frame["year"] = pd.to_numeric(frame["year"], errors="coerce").astype("Int64")
        frame["pixel_count"] = pd.to_numeric(frame["pixel_count"], errors="coerce")
        frame["pct"] = pd.to_numeric(frame["pct"], errors="coerce")
        frame["grower_slug"] = farm.grower_slug
        frame["farm_slug"] = farm.farm_slug
        frame["state"] = farm.state
        frames.append(frame)
    if not frames:
        raise DataContractError(f"no CDL years requested for {farm.farm_slug}")
    return pd.concat(frames, ignore_index=True)


def load_weather(farm: FarmInfo, start_year: int, end_year: int) -> pd.DataFrame:
    path = farm_weather_path(farm.grower_slug, farm.farm_slug, start_year, end_year)
    if not path.exists():
        raise DataContractError(f"missing weather table: {path}")
    weather = pd.read_csv(path, parse_dates=["date"])
    required = {"field_id", "date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"}
    missing = required - set(weather.columns)
    if missing:
        raise DataContractError(f"weather table missing columns {sorted(missing)}: {path}")
    weather["field_id"] = weather["field_id"].astype(str)
    weather["grower_slug"] = farm.grower_slug
    weather["farm_slug"] = farm.farm_slug
    weather["state"] = farm.state
    weather["year"] = weather["date"].dt.year
    weather["month"] = weather["date"].dt.month
    return weather


def _read_geoadmin(
    level_dir: Path,
    filename_stem: str,
    filters: list[tuple[str, str, object]] | None = None,
) -> gpd.GeoDataFrame:
    parquet = level_dir / f"{filename_stem}.parquet"
    geojson = level_dir / f"{filename_stem}.geojson"
    if parquet.exists():
        try:
            return gpd.read_parquet(parquet, filters=filters)
        except (TypeError, ValueError, OSError):
            pass
    if not geojson.exists():
        raise DataContractError(f"missing geoadmin layer: {geojson}")
    frame = gpd.read_file(geojson)
    if filters:
        for column, operation, values in filters:
            if operation != "in" or column not in frame.columns:
                continue
            frame = frame[frame[column].isin(values)]
    return frame


def load_states() -> gpd.GeoDataFrame:
    states = _read_geoadmin(shared_geoadmin_states_dir(), "states_usa")
    if states.crs is None:
        states = states.set_crs("EPSG:4326")
    return states


def load_counties(state_fips: Sequence[str]) -> gpd.GeoDataFrame:
    values = sorted({str(value).zfill(2) for value in state_fips if str(value).strip()})
    filters = [("state_fips", "in", values)] if values else None
    counties = _read_geoadmin(shared_geoadmin_counties_dir(), "counties_usa", filters=filters)
    if counties.crs is None:
        counties = counties.set_crs("EPSG:4326")
    return counties


def output_root_default() -> Path:
    return SHARED_ROOT / "eda" / "assignment2"
