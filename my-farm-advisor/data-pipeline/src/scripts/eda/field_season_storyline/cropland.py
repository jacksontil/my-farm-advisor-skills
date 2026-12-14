"""Dominant CDL crop per field-year.

Two backends, one schema:

* derived tables under ``farms/<farm>/derived/tables/<prefix>_<year>_cdl.csv``
  (the Assignment 2 path, 2019-2023 on the demo data);
* the shared state raster ``shared/cdl/rasters/CDL_<year>_<state_fips>.tif``,
  clipped to the exact field polygon (2024-2025 on the demo data).

The raster is EPSG:5070 at 30 m, so the boundary must be reprojected before
masking. Pixel counts are compared, never CDL class names, and ties break by
class name to stay deterministic.
"""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import rasterio
from rasterio.mask import mask as raster_mask
from rasterio.warp import transform_geom

# NASS CDL class names for the codes that occur in Corn Belt fields. The full
# CDL legend has ~130 classes; unknown codes fall back to "CDL class <code>".
CDL_CLASSES: dict[int, str] = {
    1: "Corn",
    2: "Cotton",
    3: "Rice",
    4: "Sorghum",
    5: "Soybeans",
    6: "Sunflower",
    10: "Peanuts",
    11: "Tobacco",
    12: "Sweet Corn",
    13: "Pop or Orn Corn",
    14: "Mint",
    21: "Barley",
    22: "Durum Wheat",
    23: "Spring Wheat",
    24: "Winter Wheat",
    25: "Other Small Grains",
    26: "Dbl Crop WinWht/Soybeans",
    27: "Rye",
    28: "Oats",
    29: "Millet",
    30: "Speltz",
    31: "Canola",
    32: "Flaxseed",
    33: "Safflower",
    34: "Rape Seed",
    35: "Mustard",
    36: "Alfalfa",
    37: "Other Hay/Non Alfalfa",
    38: "Camelina",
    39: "Buckwheat",
    41: "Sugarbeets",
    42: "Dry Beans",
    43: "Potatoes",
    44: "Other Crops",
    45: "Sugarcane",
    46: "Sweet Potatoes",
    47: "Misc Vegs & Fruits",
    48: "Watermelons",
    49: "Onions",
    50: "Cucumbers",
    51: "Chick Peas",
    52: "Lentils",
    53: "Peas",
    54: "Tomatoes",
    55: "Caneberries",
    56: "Hops",
    57: "Herbs",
    58: "Clover/Wildflowers",
    59: "Sod/Grass Seed",
    60: "Switchgrass",
    61: "Fallow/Idle Cropland",
    62: "Pasture/Grass",
    63: "Forest",
    64: "Shrubland",
    65: "Barren",
    66: "Cherries",
    67: "Peaches",
    68: "Apples",
    69: "Grapes",
    70: "Christmas Trees",
    71: "Other Tree Crops",
    72: "Citrus",
    74: "Pecans",
    75: "Almonds",
    76: "Walnuts",
    77: "Pears",
    81: "Clouds/No Data",
    82: "Developed",
    83: "Water",
    87: "Wetlands",
    88: "Nonag/Undefined",
    92: "Aquaculture",
    111: "Open Water",
    112: "Perennial Ice/Snow",
    121: "Developed/Open Space",
    122: "Developed/Low Intensity",
    123: "Developed/Med Intensity",
    124: "Developed/High Intensity",
    131: "Barren",
    141: "Deciduous Forest",
    142: "Evergreen Forest",
    143: "Mixed Forest",
    152: "Shrubland",
    176: "Grass/Pasture",
    190: "Woody Wetlands",
    195: "Herbaceous Wetlands",
}

# Classes that are never an intended crop. They are excluded from the
# dominant-class vote when at least one real crop class is present.
NON_CROP_CODES = {0, 81, 82, 83, 87, 88, 92, 111, 112, 121, 122, 123, 124, 131, 141, 142, 143, 152, 190, 195}


def class_name(code: int) -> str:
    return CDL_CLASSES.get(int(code), f"CDL class {int(code)}")


def _result(code: int, purity_pct: float, source: str, pixels: int) -> dict:
    return {
        "code": int(code),
        "name": class_name(code),
        "purity_pct": round(float(purity_pct), 1),
        "source": source,
        "pixel_count": int(pixels),
    }


def crop_from_table(table_path: Path, field_id: str) -> dict | None:
    """Dominant class from a derived CDL table."""

    with Path(table_path).open(newline="", encoding="utf-8") as handle:
        rows = [row for row in csv.DictReader(handle) if row.get("field_id") == field_id]
    if not rows:
        return None

    def pixels(row: dict) -> float:
        try:
            return float(row.get("pixel_count", 0) or 0)
        except ValueError:
            return 0.0

    rows.sort(key=lambda row: (-pixels(row), row.get("crop_name", "")))
    total = sum(pixels(row) for row in rows)
    if total <= 0:
        return None
    top = rows[0]
    return _result(
        int(top.get("crop_code", 0)),
        100.0 * pixels(top) / total,
        "derived table",
        int(pixels(top)),
    )


def crop_from_raster(raster_path: Path, geometry: dict) -> dict | None:
    """Dominant class from the shared CDL raster, clipped to the field polygon."""

    with rasterio.open(raster_path) as dataset:
        projected = transform_geom("EPSG:4326", dataset.crs or "EPSG:5070", geometry)
        try:
            data, _ = raster_mask(dataset, [projected], crop=True, filled=False)
        except ValueError:
            return None
        values = data.compressed().astype(int)
        if values.size == 0:
            return None

    codes, counts = np.unique(values, return_counts=True)
    crop_mask = ~np.isin(codes, list(NON_CROP_CODES))
    if crop_mask.any():
        codes, counts = codes[crop_mask], counts[crop_mask]
    if codes.size == 0:
        return None

    order = np.lexsort((np.array([class_name(code) for code in codes]), -counts))
    top_index = int(order[0])
    total = int(counts.sum())
    return _result(
        int(codes[top_index]),
        100.0 * int(counts[top_index]) / total,
        "CDL raster",
        int(counts[top_index]),
    )
