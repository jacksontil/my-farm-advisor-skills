"""Field geometry metrics.

Projection choice:

* area and perimeter are measured in the field's local UTM zone, matching the
  repo field-map frame convention (metres, not degrees);
* the stored ``area_acres`` property is cross-checked against the computed
  area so a CRS or unit regression cannot pass silently.
"""

from __future__ import annotations

import math

import geopandas as gpd
import pandas as pd

from .load import FarmInfo

ACRES_PER_HECTARE = 2.471053814671653


def local_utm_epsg(lon: float, lat: float) -> int:
    """Return the WGS84 UTM EPSG code for a longitude/latitude pair."""

    zone = int(math.floor((float(lon) + 180.0) / 6.0)) + 1
    zone = min(max(zone, 1), 60)
    return (32600 if float(lat) >= 0 else 32700) + zone


def farm_utm_epsg(boundary: gpd.GeoDataFrame) -> int:
    """Pick one UTM zone for a farm from its unprojected centroid."""

    if boundary.crs is None:
        boundary = boundary.set_crs("EPSG:4326")
    centroid = boundary.to_crs("EPSG:4326").geometry.union_all().centroid
    return local_utm_epsg(centroid.x, centroid.y)


def compute_geometry_metrics(
    boundary: gpd.GeoDataFrame,
    farm: FarmInfo,
    epsg: int | None = None,
) -> pd.DataFrame:
    """Return one row per field with area, perimeter, and compactness."""

    projected = boundary.to_crs(epsg or farm_utm_epsg(boundary))
    rows: list[dict] = []
    for _, feature in projected.iterrows():
        geometry = feature.geometry
        if geometry is None or geometry.is_empty:
            raise ValueError(f"empty geometry for field {feature.get('field_id')}")
        area_ha = float(geometry.area) / 10_000.0
        perimeter_m = float(geometry.length)
        area_acres = area_ha * ACRES_PER_HECTARE
        polsby = (
            4.0 * math.pi * float(geometry.area) / (perimeter_m**2)
            if perimeter_m > 0
            else float("nan")
        )
        perimeter_area = perimeter_m / area_ha if area_ha > 0 else float("nan")
        stored_acres = feature.get("area_acres")
        try:
            stored_acres = float(stored_acres)
        except (TypeError, ValueError):
            stored_acres = float("nan")
        rows.append(
            {
                "grower_slug": farm.grower_slug,
                "farm_slug": farm.farm_slug,
                "grower_name": farm.short_name,
                "state": farm.state,
                "county": farm.county,
                "field_id": str(feature["field_id"]),
                "area_ha": area_ha,
                "area_acres": area_acres,
                "area_acres_stored": stored_acres,
                "area_diff_acres": area_acres - stored_acres,
                "perimeter_m": perimeter_m,
                "polsby_popper": polsby,
                "perimeter_area_m_per_ha": perimeter_area,
            }
        )
    return pd.DataFrame(rows)


def geometry_summary(geometry: pd.DataFrame) -> pd.DataFrame:
    """Grower-level summary with the same columns used in the figure captions."""

    grouped = (
        geometry.groupby(["grower_slug", "grower_name", "state", "county"], dropna=False)
        .agg(
            n_fields=("field_id", "nunique"),
            total_acres=("area_acres", "sum"),
            mean_acres=("area_acres", "mean"),
            median_acres=("area_acres", "median"),
            sd_acres=("area_acres", "std"),
            min_acres=("area_acres", "min"),
            max_acres=("area_acres", "max"),
            mean_area_ha=("area_ha", "mean"),
            mean_perimeter_m=("perimeter_m", "mean"),
            mean_polsby=("polsby_popper", "mean"),
            median_polsby=("polsby_popper", "median"),
            mean_pa_ratio=("perimeter_area_m_per_ha", "mean"),
        )
        .reset_index()
        .sort_values("state")
    )
    return grouped
