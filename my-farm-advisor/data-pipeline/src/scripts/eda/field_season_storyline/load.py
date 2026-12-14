"""Discovery and loading for one field's season storyline.

The workflow reads the canonical runtime tree and never writes inside a
grower/farm directory:

    growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
    growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv
    growers/<grower>/farms/<farm>/derived/tables/<prefix>_<year>_cdl.csv
    shared/cdl/rasters/CDL_<year>_<state_fips>.tif
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from pyproj import Geod
from shapely.geometry import shape

from scripts.lib.paths import DATA_ROOT

from . import cropland, ndvi


class DataContractError(RuntimeError):
    """Raised when the runtime tree cannot satisfy the storyline contract."""


@dataclass(frozen=True)
class FieldContext:
    field_id: str
    grower_slug: str
    farm_slug: str
    grower_name: str
    farm_name: str
    state: str
    state_fips: str
    county: str
    area_acres: float
    geometry: dict
    boundary_path: Path
    farm_dir: Path
    data_root: Path

    @property
    def field_dir(self) -> Path:
        return self.farm_dir / "fields" / self.field_id

    @property
    def weather_path(self) -> Path:
        return self.field_dir / "weather" / "daily_weather.csv"

    @property
    def label(self) -> str:
        return f"{self.county} County, {self.state}"


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataContractError(f"cannot read {path}: {exc}") from exc


def _display_name(path: Path, fallback: str) -> str:
    if not path.exists():
        return fallback
    document = _read_json(path)
    for key in ("name", "farm_name", "grower_name", "display_name"):
        if document.get(key):
            return str(document[key])
    return fallback


def compute_area_acres(geometry: dict) -> float:
    """Geodesic area in acres for a GeoJSON geometry."""

    geod = Geod(ellps="WGS84")
    area_m2, _ = geod.geometry_area_perimeter(shape(geometry))
    return abs(area_m2) / 4046.8564224


def discover_field(field_id: str, data_root: Path | str | None = None) -> FieldContext:
    """Locate a field by id across every grower/farm boundary file."""

    root = Path(data_root) if data_root else Path(DATA_ROOT)
    candidates = sorted(root.glob("growers/*/farms/*/boundary/field_boundaries.geojson"))
    if not candidates:
        raise DataContractError(f"no farm boundary files under {root}")

    for boundary_path in candidates:
        document = _read_json(boundary_path)
        for feature in document.get("features", []):
            properties = feature.get("properties", {})
            if str(properties.get("field_id")) != str(field_id):
                continue

            farm_dir = boundary_path.parent.parent
            grower_dir = farm_dir.parent.parent
            geometry = feature.get("geometry")
            if not geometry:
                raise DataContractError(f"{field_id} has no geometry in {boundary_path}")

            state = str(properties.get("state", "")).upper()
            state_fips = str(properties.get("state_fips", "")).zfill(2)
            if state_fips in {"", "00"}:
                raise DataContractError(f"{field_id} is missing state_fips")

            computed = compute_area_acres(geometry)
            stored = properties.get("area_acres")
            stored_area = float(stored) if stored not in (None, "") else computed

            return FieldContext(
                field_id=str(field_id),
                grower_slug=grower_dir.name,
                farm_slug=farm_dir.name,
                grower_name=_display_name(grower_dir / "grower.json", grower_dir.name),
                farm_name=_display_name(farm_dir / "farm.json", farm_dir.name),
                state=state,
                state_fips=state_fips,
                county=str(properties.get("county", "")),
                area_acres=stored_area,
                geometry=geometry,
                boundary_path=boundary_path,
                farm_dir=farm_dir,
                data_root=root,
            )

    raise DataContractError(f"field_id {field_id!r} not found under {root}")


def load_weather(context: FieldContext) -> pd.DataFrame:
    path = context.weather_path
    if not path.exists():
        raise DataContractError(f"missing weather file: {path}")

    frame = pd.read_csv(path)
    required = {"date", "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"}
    missing = required - set(frame.columns)
    if missing:
        raise DataContractError(f"{path} is missing columns: {', '.join(sorted(missing))}")

    for column in ("T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if frame[list(required)].isna().any().any():
        raise DataContractError(f"{path} contains null weather values")
    if (frame["PRECTOTCORR"] < 0).any():
        raise DataContractError(f"{path} contains negative precipitation")
    if (frame["T2M_MIN"] > frame["T2M_MAX"]).any():
        raise DataContractError(f"{path} contains T2M_MIN > T2M_MAX")

    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    return frame.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)


def _cdl_table(farm_dir: Path, year: int, field_id: str) -> Path | None:
    for path in sorted((farm_dir / "derived" / "tables").glob(f"*_{year}_cdl.csv")):
        with path.open(newline="", encoding="utf-8") as handle:
            header = handle.readline()
        if "field_id" not in header:
            continue
        return path
    return None


def crop_for_year(context: FieldContext, year: int) -> dict:
    """Dominant crop from the derived table when present, else the CDL raster."""

    table = _cdl_table(context.farm_dir, year, context.field_id)
    if table is not None:
        result = cropland.crop_from_table(table, context.field_id)
        if result is not None:
            result["year"] = year
            return result

    raster = context.data_root / "shared" / "cdl" / "rasters" / f"CDL_{year}_{context.state_fips}.tif"
    if not raster.exists():
        raise DataContractError(
            f"no CDL table or raster for {context.field_id} {year} "
            f"(expected {table} or {raster})"
        )

    result = cropland.crop_from_raster(raster, context.geometry)
    if result is None:
        raise DataContractError(f"CDL raster {raster} has no crop pixels in {context.field_id}")
    result["year"] = year
    return result


def ndvi_for_year(context: FieldContext, year: int) -> tuple[list[dict], list[dict]]:
    return ndvi.year_series(context.field_dir, year)
