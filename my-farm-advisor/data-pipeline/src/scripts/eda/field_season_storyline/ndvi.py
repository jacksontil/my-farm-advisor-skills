"""Sentinel-2 NDVI statistics on the exact field polygon.

Two corrections matter here:

1. **Polygon mask.** The stored scene rasters are buffered clips (buffer =
   max(10 % of the field's max length, 1 source cell)) so map products can draw
   a halo. Statistics must be masked to the field polygon, never computed over
   the whole window.

2. **BOA offset.** Sentinel-2 L2A products from processing baseline 04.00
   (Jan 2022 onward) store reflectance as ``DN = reflectance * 10000 + 1000``.
   The repository's stored ``*_ndvi.tif`` was computed from the raw DN without
   subtracting the offset, which biases NDVI low by roughly 0.2 (peak corn
   reads ~0.60 instead of ~0.83). This module recomputes NDVI from the stored
   red/NIR bands as ``(DN - 1000) / 10000`` when those bands are present, and
   only falls back to the stored NDVI raster when they are not.

Coverage is reported as valid polygon pixels / polygon pixels, which exposes
cloud-masked interiors instead of silently averaging the remaining pixels.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom

_SCENE_DATE = re.compile(r"sentinel_(\d{8})")
_BOA_OFFSET = 1000.0
_BOA_SCALE = 10000.0
MIN_COVERAGE = 0.35


def scene_date(path: Path) -> date:
    match = _SCENE_DATE.search(Path(path).name)
    if not match:
        raise ValueError(f"cannot parse scene date from {path.name}")
    raw = match.group(1)
    return date(int(raw[:4]), int(raw[4:6]), int(raw[6:8]))


def scene_clouds(field_dir: Path) -> dict[str, float]:
    """Map ISO scene date -> eo:cloud_cover from the sentinel manifest."""

    manifest_path = Path(field_dir) / "satellite" / "sentinel" / "manifest.json"
    if not manifest_path.exists():
        return {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    clouds: dict[str, float] = {}
    for year_block in manifest.get("years", []):
        for scene in year_block.get("scenes", []):
            scene_day = str(scene.get("scene_date", ""))[:10]
            cover = scene.get("cloud_cover")
            if scene_day and cover is not None:
                clouds[scene_day] = float(cover)
    return clouds


def discover_scenes(field_dir: Path, year: int) -> list[Path]:
    return sorted(
        path for path in Path(field_dir).glob(f"satellite/sentinel/{year}/sentinel_*") if path.is_dir()
    )


def _band(scene_dir: Path, band: str) -> Path | None:
    matches = sorted(scene_dir.glob(f"*_{band}_*.tif"))
    return matches[0] if matches else None


def _summarise(values: np.ndarray, expected: int, method: str) -> dict | None:
    if values.size == 0:
        return None
    return {
        "mean": float(values.mean()),
        "p10": float(np.percentile(values, 10)),
        "p90": float(np.percentile(values, 90)),
        "min": float(values.min()),
        "max": float(values.max()),
        "valid_pixels": int(values.size),
        "expected_pixels": int(expected),
        "coverage": float(values.size) / expected,
        "method": method,
    }


def _from_bands(red_path: Path, nir_path: Path, geometry: dict, offset: float) -> dict | None:
    with rasterio.open(red_path) as red_ds, rasterio.open(nir_path) as nir_ds:
        red = red_ds.read(1).astype("float32")
        nir = nir_ds.read(1).astype("float32")
        projected = transform_geom("EPSG:4326", red_ds.crs or "EPSG:4326", geometry)
        inside = ~geometry_mask(
            [projected],
            out_shape=red.shape,
            transform=red_ds.transform,
            all_touched=False,
        )
        expected = int(inside.sum())

        # Nodata is 0 in the stored bands; exclude it before scaling.
        valid_raw = (red > 0) & (nir > 0)

        # Scale detection: DN values are in the thousands; reflectance is 0-1.
        raw_max = float(max(np.nanmax(red), np.nanmax(nir)))
        if raw_max > 2.0:
            red = (red - offset) / _BOA_SCALE
            nir = (nir - offset) / _BOA_SCALE
            method = (
                "red/nir bands, L2A BOA offset -1000 applied"
                if offset
                else "red/nir bands, pre-2022 baseline (no BOA offset)"
            )
        else:
            method = "red/nir bands, already reflectance"

        denominator = nir + red
        usable = (
            inside
            & valid_raw
            & (red > 0)
            & (nir > 0)
            & (denominator > 0.02)
            & np.isfinite(denominator)
        )
        ndvi = np.full(denominator.shape, np.nan, dtype="float32")
        np.divide(nir - red, denominator, out=ndvi, where=usable)
        values = ndvi[np.isfinite(ndvi)]
        return _summarise(values, expected, method)


def _from_stored_ndvi(ndvi_path: Path, geometry: dict) -> dict | None:
    with rasterio.open(ndvi_path) as dataset:
        projected = transform_geom("EPSG:4326", dataset.crs or "EPSG:4326", geometry)
        inside = ~geometry_mask(
            [projected],
            out_shape=(dataset.height, dataset.width),
            transform=dataset.transform,
            all_touched=False,
        )
        expected = int(inside.sum())
        data = dataset.read(1, masked=True).astype("float32")
        values = data.compressed()
        values = values[np.isfinite(values)]
        return _summarise(values, expected, "stored NDVI raster (no BOA offset)")


def scene_stats(scene_dir: Path, geometry: dict) -> dict | None:
    """Masked NDVI statistics for one scene directory, or None when empty."""

    red_path = _band(scene_dir, "red")
    nir_path = _band(scene_dir, "nir")
    year = scene_date(scene_dir).year
    # L2A processing baseline 04.00 (2022-01-25 onward) adds -1000 to BOA
    # reflectance digits; 2021 and earlier scenes carry no offset.
    offset = _BOA_OFFSET if year >= 2022 else 0.0
    if red_path and nir_path:
        stats = _from_bands(red_path, nir_path, geometry, offset)
    else:
        stored = _band(scene_dir, "ndvi")
        stats = _from_stored_ndvi(stored, geometry) if stored else None
    if stats is None:
        return None
    stats["date"] = scene_date(scene_dir)
    stats["scene"] = scene_dir.name
    return stats


def year_series(field_dir: Path, year: int) -> tuple[list[dict], list[dict]]:
    """Return (scenes, skipped) for one year.

    ``skipped`` records scenes that could not be masked (empty/nodata) so the
    QA table can explain a lower scene count instead of hiding it.
    """

    geometry = _field_geometry(field_dir)
    clouds = scene_clouds(field_dir)
    scenes: list[dict] = []
    skipped: list[dict] = []
    for scene_dir in discover_scenes(field_dir, year):
        stats = scene_stats(scene_dir, geometry)
        if stats is None:
            skipped.append(
                {"date": scene_date(scene_dir).isoformat(), "reason": "no valid field pixels"}
            )
            continue
        if stats["coverage"] < MIN_COVERAGE:
            skipped.append(
                {
                    "date": stats["date"].isoformat(),
                    "reason": f"only {stats['coverage']:.1%} of the field polygon usable",
                }
            )
            continue
        stats["cloud_cover"] = clouds.get(stats["date"].isoformat())
        scenes.append(stats)
    scenes.sort(key=lambda item: item["date"])
    return scenes, skipped


def _field_geometry(field_dir: Path) -> dict:
    """Read the field's own boundary GeoJSON."""

    boundary = Path(field_dir) / "boundary" / "field_boundary.geojson"
    if not boundary.exists():
        raise FileNotFoundError(f"missing field boundary: {boundary}")
    document = json.loads(boundary.read_text(encoding="utf-8"))
    if document.get("type") == "FeatureCollection":
        return document["features"][0]["geometry"]
    if document.get("type") == "Feature":
        return document["geometry"]
    return document
