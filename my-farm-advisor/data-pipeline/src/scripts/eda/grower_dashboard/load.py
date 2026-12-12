"""Discover a grower, its fields, and the per-field inputs they need.

Everything is read from ``$DATA_PIPELINE_DATA_ROOT/data-pipeline``. The
discovery contract is the canonical runtime tree:

    growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
    growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv
    growers/<grower>/farms/<farm>/fields/<field>/soil/ssurgo_summary.csv
    growers/<grower>/farms/<farm>/fields/<field>/satellite/sentinel/<year>/
    growers/<grower>/farms/<farm>/derived/tables/<state>_<year>_cdl.csv
    shared/cdl/rasters/CDL_<year>_<state_fips>.tif
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from scripts.eda.field_season_storyline.cropland import crop_from_raster, crop_from_table
from scripts.lib.paths import DATA_ROOT


@dataclass
class Field:
    field_id: str
    slug: str
    geometry: dict
    acres: float
    county: str
    state: str
    state_fips: str
    field_dir: Path
    weather_path: Path
    soil: dict | None = None


@dataclass
class Grower:
    slug: str
    farm_slug: str
    farm_name: str
    farm_dir: Path
    fields: list[Field] = field(default_factory=list)

    @property
    def total_acres(self) -> float:
        return round(sum(item.acres for item in self.fields), 1)


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _farm_slug_from_grower(grower_dir: Path) -> tuple[str, Path]:
    farms = sorted(path for path in (grower_dir / "farms").glob("*") if path.is_dir())
    if not farms:
        raise FileNotFoundError(f"no farms under {grower_dir}")
    return farms[0].name, farms[0]


def _read_soil(field_dir: Path, farm_dir: Path, field_id: str, state: str) -> dict | None:
    field_summary = field_dir / "soil" / "ssurgo_summary.csv"
    farm_summary = farm_dir / "derived" / "tables" / f"{state}_ssurgo_summary.csv"

    for path in (field_summary, farm_summary):
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as handle:
            rows = [row for row in csv.DictReader(handle) if row.get("field_id") == field_id]
        if rows:
            return rows[0]

    fields_soil = farm_dir / "derived" / "tables" / f"{state}_fields_soil.csv"
    if fields_soil.exists():
        # Horizon-level rows: aggregate the topsoil horizon as a last resort.
        with fields_soil.open(newline="", encoding="utf-8") as handle:
            rows = [row for row in csv.DictReader(handle) if row.get("field_id") == field_id]
        top = [row for row in rows if float(row.get("hzdept_r") or 999) <= 30]
        if top:
            def mean(key: str) -> float | None:
                values = [float(row[key]) for row in top if row.get(key) not in (None, "")]
                return round(sum(values) / len(values), 3) if values else None

            return {
                "field_id": field_id,
                "avg_om_pct": mean("om_r"),
                "avg_ph": mean("ph1to1h2o_r"),
                "total_aws_inches": mean("awc_r"),
                "avg_clay_pct": mean("claytotal_r"),
                "avg_sand_pct": mean("sandtotal_r"),
                "drainage_class": top[0].get("drainagecl"),
                "dominant_soil": top[0].get("compname"),
            }
    return None


def discover_grower(grower_slug: str, data_root: Path | str | None = None) -> Grower:
    root = Path(data_root) if data_root is not None else Path(DATA_ROOT)
    grower_dir = root / "growers" / grower_slug
    if not grower_dir.exists():
        raise FileNotFoundError(f"grower not found: {grower_dir}")

    farm_slug, farm_dir = _farm_slug_from_grower(grower_dir)
    boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
    if not boundary_path.exists():
        raise FileNotFoundError(f"farm boundary missing: {boundary_path}")

    farm_doc = _read_json(farm_dir / "farm.json") if (farm_dir / "farm.json").exists() else {}
    farm_name = farm_doc.get("farm_name") or farm_slug.replace("-", " ").title()

    document = _read_json(boundary_path)
    fields: list[Field] = []
    for feature in document.get("features", []):
        props = feature.get("properties", {})
        geometry = feature.get("geometry")
        if not geometry:
            continue
        field_id = str(props.get("field_id") or "")
        if not field_id:
            continue
        slug = str(props.get("field_slug") or field_id)
        state = str(props.get("state") or "").upper()
        state_fips = str(props.get("state_fips") or "").zfill(2)
        field_dir = farm_dir / "fields" / slug
        fields.append(
            Field(
                field_id=field_id,
                slug=slug,
                geometry=geometry,
                acres=float(props.get("area_acres") or 0.0),
                county=str(props.get("county") or ""),
                state=state,
                state_fips=state_fips,
                field_dir=field_dir,
                weather_path=field_dir / "weather" / "daily_weather.csv",
                soil=_read_soil(field_dir, farm_dir, field_id, state.lower()),
            )
        )

    fields.sort(key=lambda item: item.field_id)
    return Grower(
        slug=grower_slug,
        farm_slug=farm_slug,
        farm_name=farm_name,
        farm_dir=farm_dir,
        fields=fields,
    )


def crop_for_year(grower: Grower, year: int) -> dict[str, dict]:
    """Dominant CDL class per field for ``year`` (derived table, then raster)."""

    state = grower.fields[0].state.lower() if grower.fields else ""
    table = grower.farm_dir / "derived" / "tables" / f"{state}_{year}_cdl.csv"
    result: dict[str, dict] = {}
    for item in grower.fields:
        crop = crop_from_table(table, item.field_id) if table.exists() else None
        if crop is None and item.state_fips:
            raster = (
                Path(DATA_ROOT) / "shared" / "cdl" / "rasters"
                / f"CDL_{year}_{item.state_fips}.tif"
            )
            if raster.exists():
                crop = crop_from_raster(raster, item.geometry)
        if crop:
            result[item.field_id] = crop
    return result
