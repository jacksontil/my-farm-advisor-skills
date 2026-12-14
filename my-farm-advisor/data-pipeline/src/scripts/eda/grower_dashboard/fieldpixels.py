"""Inside one field: NDVI at 10 m, relative zones, multi-year consistency, soil.

The farm view answers "which field first" and the drill-down's curves answer
"how did this field do". Neither can say **where** a field was weak, because a
polygon mean is one number. This module builds the within-field layers:

* **Pixel map.** The field's Sentinel-2 NDVI at the source 10 m grid, masked to
  the polygon and cloud-masked per pixel from the scene classification layer,
  on a fixed frame so every scene of every year lands on the same cells.
* **Relative zones.** Each pixel against *that scene's* field median, so a
  field that is uniformly mediocre does not read as half-broken and a field
  that is uniformly strong is not mistaken for uniform.
* **Consistency.** The same weak test applied to each year's peak scene, then
  counted: a spot weak once is weather or a pass artefact; a spot weak in four
  of five years is the thing worth acting on.
* **Soil units.** SSURGO map units clipped to the field, dissolved, and joined
  to their dominant component's drainage and organic matter, so a weak zone can
  be read against a soil boundary instead of guessed at.
* **Notes.** Those three layers compared with each other: zone location, size,
  shortfall, recurrence, and whether the weakness concentrates on one map unit.

Payload discipline
------------------
One image per scene, and it carries everything the page needs:

======  ==========================================================
channel  meaning
======  ==========================================================
red      NDVI level, 0 = no clear data, 1..LEVELS from ``lo`` to ``hi``
green    zone at full precision: 0 no data, 1 below, 2 near, 3 above
alpha    255 clear field pixel, 120 cloud-masked, 0 outside the field
======  ==========================================================

WebP lossless keeps that at a few KB per scene (the zones are computed at full
precision in Python, so the 8-bit level never decides a class), and it decodes
straight into a canvas with no fetch, which is what lets a downloaded page show
the same view offline. Zone boundaries are therefore never quantised by the
display ramp.
"""

from __future__ import annotations

import base64
import io
import math
import statistics
from pathlib import Path

import numpy as np
from scipy import ndimage

from scripts.eda.field_season_storyline.ndvi import (
    _BOA_OFFSET,
    _BOA_SCALE,
    discover_scenes,
    scene_date,
)

#: Source resolution of the Sentinel-2 red/NIR bands, and the ground size of one
#: cell in the fixed frame. The frame is in Web Mercator, so the cell is
#: ``CELL_M / cos(lat)`` Mercator metres — 10 m on the ground, which is what a
#: 10 m pixel means to someone standing in the field.
CELL_M = 10.0
PAD_FRAC = 0.06
MIN_PAD_CELLS = 3.0

#: Display levels for the NDVI channel, stretched over each scene's own 2nd-98th
#: percentile so within-field structure is visible. The relative zones are
#: computed from the raw values, so this only affects how the map is drawn.
LEVELS = 8

#: Sentinel-2 SCL classes treated as cloud for the pixel mask: cloud shadow,
#: medium/high/thin cirrus cloud, and snow. Water (6) and the saturated/defective
#: classes are already excluded by the NDVI validity test or are real ground.
CLOUD_CLASSES = (3, 8, 9, 10, 11)

#: A pixel is "weak" when it is more than 10 % below its scene's field median.
WEAK_FRACTION = 0.9
#: A pixel counts as persistently weak at 3 of the years it had clear data.
WEAK_YEARS = 3
#: Below this many clear years a pixel's count is not evidence, so it is grey.
MIN_CLEAR_YEARS = 3

#: Zones smaller than this are noise at 10 m and are not written as notes.
MIN_ZONE_ACRES = 2.0
#: Below this the soil overlap is coincidence, not evidence.
SMALL_ZONE_ACRES = 6.0
MAX_NOTES = 3
#: Soil units below this size are slivers; they keep their acres in the table
#: but do not get a label on the map.
LABEL_MIN_ACRES = 5.0
MAP_UNIT_MIN_ACRES = 0.5

SQM_PER_ACRE = 4046.8564224
CELL_ACRES = CELL_M * CELL_M / SQM_PER_ACRE

#: Optional SSURGO columns that only some states carry. A California field will
#: have them; an Iowa one will not, and the page simply omits the line.
SALINITY_KEYS = ("ec_r", "ec", "salinity", "salinity_ds_m")
SODIUM_KEYS = ("sodium_r", "sodium", "esp_r", "esp", "sodicity")
SAR_KEYS = ("sar_r", "sar")


# ------------------------------------------------------------------- geometry


def _frame(geometry: dict) -> dict:
    """A square Web Mercator frame around the field, on a 10 m ground grid.

    Axis-aligned in Mercator rather than rotated to the field's long axis: the
    basemap image, the pixel grid, and the SVG soil layer then share one frame,
    and each export rectangle is a simple lon/lat box. The cost is a few percent
    of padding around a field that is not north-up — much less than a rotation
    would cost in every layer that has to follow it.
    """

    from pyproj import Transformer

    to_mercator = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    points = list(_points(geometry))
    xs, ys = to_mercator.transform([p[0] for p in points], [p[1] for p in points])
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

    lat = math.degrees(2 * math.atan(math.exp(((y0 + y1) / 2) / 6378137.0)) - math.pi / 2)
    px = CELL_M / math.cos(math.radians(lat))
    pad = max(max(x1 - x0, y1 - y0) * PAD_FRAC, MIN_PAD_CELLS * px)
    half = max(x1 - x0, y1 - y0) / 2 + pad
    size = int(math.ceil(2 * half / px))

    west = (x0 + x1) / 2 - size * px / 2
    north = (y0 + y1) / 2 + size * px / 2
    return {
        "n": size,
        "px": px,
        "west": west,
        "north": north,
        "lat": lat,
        "cell_m": CELL_M,
        "cell_acres": round(CELL_ACRES, 6),
        # Every layer the page draws is expressed in these units, so a cell is
        # one pixel in the canvas and one unit in the SVG viewBox.
        "lonlat_bbox": _frame_bbox(west, north, size, px),
    }


def _frame_bbox(west: float, north: float, size: int, px: float) -> list[float]:
    from pyproj import Transformer

    to_lonlat = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    lon_w, lat_n = to_lonlat.transform(west, north)
    lon_e, lat_s = to_lonlat.transform(west + size * px, north - size * px)
    return [lon_w, lat_s, lon_e, lat_n]


def _points(geometry: dict):
    stack = [geometry.get("coordinates")]
    while stack:
        node = stack.pop()
        if not node:
            continue
        if isinstance(node[0], (int, float)):
            yield node
        else:
            stack.extend(node)


def _rings_lonlat(geometry: dict) -> list[list[list[float]]]:
    kind = geometry.get("type")
    if kind == "Polygon":
        return geometry.get("coordinates") or []
    if kind == "MultiPolygon":
        return [ring for polygon in geometry.get("coordinates") or [] for ring in polygon]
    return []


def _geometry_3857(geometry: dict) -> dict:
    from rasterio.warp import transform_geom

    return transform_geom("EPSG:4326", "EPSG:3857", geometry)


def _to_cells(geometry: dict, frame: dict) -> list[list[tuple[float, float]]]:
    """Rings in cell units with y downwards, matching the image and the canvas."""

    from pyproj import Transformer

    to_mercator = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    rings = []
    for ring in _rings_lonlat(geometry):
        points = [
            (
                (x - frame["west"]) / frame["px"],
                (frame["north"] - y) / frame["px"],
            )
            for x, y in (to_mercator.transform(lon, lat) for lon, lat in ring)
        ]
        if points and points[0] != points[-1]:
            points.append(points[0])
        rings.append(points)
    return rings


def _encode_ring(points, scale: float = 10.0) -> list[float]:
    """Flat integer deltas, 0.1-cell resolution: readable, compact, lossless."""

    flat: list[float] = []
    previous = None
    for x, y in points:
        current = (round(x * scale), round(y * scale))
        if previous is None:
            flat.extend(current)
        else:
            flat.append(current[0] - previous[0])
            flat.append(current[1] - previous[1])
        previous = current
    return flat


# ---------------------------------------------------------------------- scenes


def _band(scene_dir: Path, band: str) -> Path | None:
    matches = sorted(scene_dir.glob(f"*_{band}_*.tif"))
    return matches[0] if matches else None


def _read_band(path: Path, *, band_index: int = 1) -> tuple[np.ndarray, object, object]:
    import rasterio

    with rasterio.open(path) as dataset:
        array = dataset.read(band_index).astype("float32")
        return array, dataset.transform, dataset.crs


def _reproject(source: np.ndarray, transform, crs, frame: dict, *, resampling) -> np.ndarray:
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.warp import reproject

    target_transform = from_origin(frame["west"], frame["north"], frame["px"], frame["px"])
    shape = (frame["n"], frame["n"])
    out = np.full(shape, np.nan, dtype="float32")
    reproject(
        source,
        out,
        src_transform=transform,
        src_crs=crs,
        dst_transform=target_transform,
        dst_crs="EPSG:3857",
        resampling=resampling,
    )
    return out


def scene_grid(scene_dir: Path, geometry: dict, frame: dict) -> dict | None:
    """One scene's NDVI on the frame grid, with the cloud and polygon masks.

    The BOA offset, the reflectance scaling, and the nodata rule are imported
    from the field-season storyline rather than re-derived: the field's drill
    down and its peak NDVI must never disagree about the same scene.
    """

    import rasterio
    from rasterio.enums import Resampling
    from rasterio.features import geometry_mask
    from rasterio.transform import from_origin

    red_path = _band(scene_dir, "red")
    nir_path = _band(scene_dir, "nir")
    if red_path is None or nir_path is None:
        return None

    red, transform, crs = _read_band(red_path)
    nir, _, _ = _read_band(nir_path)

    scale = _BOA_OFFSET if scene_date(scene_dir).year >= 2022 else 0.0
    valid = (red > 0) & (nir > 0)
    red = (red - scale) / _BOA_SCALE
    nir = (nir - scale) / _BOA_SCALE
    denominator = nir + red
    usable = valid & (red > 0) & (nir > 0) & (denominator > 0.02) & np.isfinite(denominator)
    ndvi = np.full(denominator.shape, np.nan, dtype="float32")
    np.divide(nir - red, denominator, out=ndvi, where=usable)

    # The polygon mask is rasterised straight onto the frame grid: no resampling
    # of a mask, so the field edge is exact rather than nearest-neighbour ragged.
    target_transform = from_origin(frame["west"], frame["north"], frame["px"], frame["px"])
    inside = ~geometry_mask(
        [_geometry_3857(geometry)],
        out_shape=(frame["n"], frame["n"]),
        transform=target_transform,
        all_touched=False,
    )

    grid = _reproject(ndvi, transform, crs, frame, resampling=Resampling.nearest)
    grid[~inside] = np.nan
    # Drop the outermost cell ring. A 10 m cell that straddles the boundary is
    # a mixture of the field and its headland, so it reads low every year and
    # would ring the field in the persistent layer with an artefact. The ring
    # is still counted in the field's acres; it is simply not judged.
    core = ndimage.binary_erosion(inside, iterations=1)

    cloud = np.zeros((frame["n"], frame["n"]), dtype=bool)
    scl_path = _band(scene_dir, "scl")
    if scl_path is not None:
        with rasterio.open(scl_path) as dataset:
            classes = _reproject(
                dataset.read(1).astype("float32"), dataset.transform, dataset.crs,
                frame, resampling=Resampling.nearest,
            )
        cloud = np.isin(classes, CLOUD_CLASSES)
        grid[cloud] = np.nan

    if not np.isfinite(grid[core]).any():
        return None
    return {"ndvi": grid, "inside": inside, "core": core, "cloud": cloud & inside}


def _encode_rgba(red: np.ndarray, green: np.ndarray, alpha: np.ndarray) -> str:
    from PIL import Image

    stack = np.zeros((*red.shape, 4), dtype="uint8")
    stack[..., 0] = np.clip(red, 0, 255).astype("uint8")
    stack[..., 1] = np.clip(green, 0, 255).astype("uint8")
    stack[..., 3] = np.clip(alpha, 0, 255).astype("uint8")
    buffer = io.BytesIO()
    # Lossless: the channels are already quantised on purpose (levels, classes),
    # and a lossy codec would blur a zone edge into a gradient that is not in
    # the data. method=4 keeps a 405-scene build under a minute.
    Image.fromarray(stack, mode="RGBA").save(
        buffer, format="WEBP", lossless=True, quality=100, method=4
    )
    return "data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _encode_levels(ndvi: np.ndarray, mask: np.ndarray, lo: float, hi: float) -> np.ndarray:
    levels = np.zeros(ndvi.shape, dtype="uint8")
    if hi <= lo:
        levels[mask] = 1
        return levels
    scaled = (ndvi[mask] - lo) / (hi - lo)
    levels[mask] = 1 + np.clip((scaled * (LEVELS - 1)).astype(int), 0, LEVELS - 1)
    return levels


def _zone_classes(ndvi: np.ndarray, mask: np.ndarray, median: float) -> np.ndarray:
    zones = np.zeros(ndvi.shape, dtype="uint8")
    below = mask & (ndvi < median * WEAK_FRACTION)
    near = mask & (ndvi >= median * WEAK_FRACTION) & (ndvi <= median / WEAK_FRACTION)
    above = mask & (ndvi > median / WEAK_FRACTION)
    zones[below] = 1
    zones[near] = 2
    zones[above] = 3
    return zones


def _acres(cells: int) -> float:
    return round(float(cells) * CELL_ACRES, 1)


def _scene_record(scene_dir: Path, grid: dict, frame: dict, *, peak: bool) -> dict:
    ndvi, inside, cloud = grid["ndvi"], grid["inside"], grid["cloud"]
    mask = grid["core"] & np.isfinite(ndvi)
    values = ndvi[mask]
    median = float(np.median(values))
    lo = float(np.percentile(values, 2))
    hi = float(np.percentile(values, 98))
    zones = _zone_classes(ndvi, mask, median)
    # Alpha names three states: measured (255), inside the field but without a
    # usable pixel this scene (120: cloud, or a gap in the source raster), and
    # outside the field (0). The page paints the middle one as a veil.
    overlay = _encode_rgba(
        _encode_levels(ndvi, mask, lo, hi),
        zones,
        np.where(mask, 255, np.where(inside, 120, 0)),
    )
    total = int(inside.sum())
    return {
        "date": scene_date(scene_dir).isoformat(),
        "peak": bool(peak),
        "overlay": overlay,
        "median": round(median, 3),
        "p10": round(float(np.percentile(values, 10)), 3),
        "p90": round(float(np.percentile(values, 90)), 3),
        "p2": round(lo, 3),
        "p98": round(hi, 3),
        "lo": round(lo, 3),
        "hi": round(hi, 3),
        "acres": {
            "below": _acres(int((zones == 1).sum())),
            "near": _acres(int((zones == 2).sum())),
            "above": _acres(int((zones == 3).sum())),
            "clear": _acres(int(mask.sum())),
            "cloud": _acres(int(cloud.sum())),
            "field": _acres(total),
        },
        "weak_pct": round(100.0 * float((zones == 1).sum()) / max(1, mask.sum()), 1),
        "cloud_pct": round(100.0 * float(cloud.sum()) / max(1, total), 1),
        # Zone means answer "how far below" without the reader doing arithmetic
        # on a colour: the table prints them next to the acres.
        "means": {
            "below": round(float(np.mean(ndvi[zones == 1])), 3) if (zones == 1).any() else None,
            "near": round(float(np.mean(ndvi[zones == 2])), 3) if (zones == 2).any() else None,
            "above": round(float(np.mean(ndvi[zones == 3])), 3) if (zones == 3).any() else None,
        },
    }


# ------------------------------------------------------------------------ soil


def _component_attributes(field_dir: Path) -> dict[str, dict]:
    """Dominant component per map unit: name, drainage, organic matter, salts."""

    path = Path(field_dir) / "soil" / "ssurgo_full.csv"
    if not path.exists():
        return {}
    import csv

    by_unit: dict[str, list[dict]] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            mukey = str(row.get("mukey") or "")
            if mukey:
                by_unit.setdefault(mukey, []).append(row)

    attributes: dict[str, dict] = {}
    for mukey, rows in by_unit.items():
        components: dict[str, list[dict]] = {}
        for row in rows:
            components.setdefault(str(row.get("compname") or ""), []).append(row)
        # The unit is named for the component that covers most of it.
        name, horizons = max(
            components.items(),
            key=lambda item: _float(item[1][0].get("comppct_r")) or 0.0,
        )
        top = [row for row in horizons if (_float(row.get("hzdept_r")) or 999.0) <= 30.0] or horizons
        record = {
            "name": name.title() if name.isupper() else name,
            "component_pct": _float(horizons[0].get("comppct_r")),
            "drainage": (horizons[0].get("drainagecl") or "").strip() or None,
            "om_pct": _mean(top, "om_r"),
            "ph": _mean(top, "ph1to1h2o_r"),
            "clay_pct": _mean(top, "claytotal_r"),
        }
        for key in ("salinity", "sodium", "sar"):
            keys = {"salinity": SALINITY_KEYS, "sodium": SODIUM_KEYS, "sar": SAR_KEYS}[key]
            for candidate in keys:
                value = _mean(top, candidate)
                if value is not None:
                    record[key] = value
                    break
        attributes[mukey] = record
    return attributes


def _float(value) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _mean(rows: list[dict], key: str) -> float | None:
    values = [value for row in rows if (value := _float(row.get(key))) is not None]
    return round(statistics.fmean(values), 2) if values else None


def _ground_acres(geometry) -> float:
    """Area on the ellipsoid, not on the Mercator plane.

    Web Mercator inflates area by 1/cos^2(lat) — 88 % at 43 degrees — so a soil
    unit measured straight off the projected geometry would claim nearly twice
    the acres it has. The pixel grid does not have this problem (its cells are
    sized in ground metres), which is exactly why the two must be measured the
    same way before the note compares them.
    """

    import shapely
    from pyproj import Geod, Transformer

    if geometry is None or geometry.is_empty:
        return 0.0
    to_lonlat = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)

    def project(coords):
        lon, lat = to_lonlat.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([lon, lat])

    geodesic = shapely.transform(geometry, project)
    area, _ = Geod(ellps="WGS84").geometry_area_perimeter(geodesic)
    return abs(area) / SQM_PER_ACRE


def _soil_layer(field_dir: Path, geometry: dict, frame: dict) -> tuple[dict | None, np.ndarray | None]:
    """Map-unit boundaries, labels, and a per-cell unit raster for the join."""

    path = Path(field_dir) / "soil" / "ssurgo_soil_types.geojson"
    if not path.exists():
        return None, None
    try:
        import geopandas as gpd
        import shapely
        from rasterio.features import rasterize
        from rasterio.transform import from_origin
    except ImportError:
        return None, None

    try:
        units = gpd.read_file(path)
        units = units[units.geometry.notna()]
        if units.empty:
            return None, None
        units = units.to_crs("EPSG:3857")
        field_shape = shapely.geometry.shape(_geometry_3857(geometry))
        units = units.assign(geometry=units.geometry.intersection(field_shape))
        units = units[~units.geometry.is_empty]
        if units.empty:
            return None, None
        dissolved = units.dissolve(by="mukey", aggfunc="first")
    except Exception:  # unreadable or unprojectable soil: the view still works
        return None, None

    attributes = _component_attributes(field_dir)
    target_transform = from_origin(frame["west"], frame["north"], frame["px"], frame["px"])
    shape = (frame["n"], frame["n"])

    # One ordered list drives the table, the labels, and the raster, so a unit's
    # raster id is always its position in ``units`` — the join cannot slip.
    kept = []
    for mukey, row in dissolved.iterrows():
        acres = _ground_acres(row.geometry)
        if acres >= MAP_UNIT_MIN_ACRES:
            kept.append((str(mukey), row.geometry, acres))

    entries: list[dict] = []
    for mukey, _, acres in kept:
        info = attributes.get(mukey, {})
        entries.append(
            {
                "mukey": mukey,
                "name": info.get("name") or f"unit {mukey}",
                "acres": round(acres, 1),
                "share": 0.0,  # filled below against the field total
                "drainage": info.get("drainage"),
                "om_pct": info.get("om_pct"),
                "ph": info.get("ph"),
                "clay_pct": info.get("clay_pct"),
                "salinity": info.get("salinity"),
                "sodium": info.get("sodium"),
                "sar": info.get("sar"),
                "label": _soil_label(info, mukey, acres),
            }
        )

    total_acres = sum(entry["acres"] for entry in entries) or 1.0
    for entry in entries:
        entry["share"] = round(entry["acres"] / total_acres, 3)

    # Unit raster for the notes: value 1..n in ``entries`` order, 0 outside.
    raster = rasterize(
        [(shapely.geometry.mapping(part), index + 1)
         for index, (_, part, _) in enumerate(kept)],
        out_shape=shape,
        transform=target_transform,
        fill=0,
        dtype="uint8",
    )

    # Boundaries as merged lines: shared edges are stroked once, so a unit
    # boundary is one line rather than two nearly-overlapping ones.
    line_parts = []
    for _, part_geometry, _ in kept:
        for polygon in shapely.get_parts(part_geometry):
            if polygon.geom_type != "Polygon":
                continue
            if float(polygon.area) / SQM_PER_ACRE < 0.25:
                continue  # a sliver at 10 m resolution is a visual artefact
            line_parts.append(polygon.exterior)
            line_parts.extend(polygon.interiors)
    lines: list[list[float]] = []
    if line_parts:
        merged = shapely.line_merge(shapely.unary_union(line_parts))
        for part in shapely.get_parts(merged):
            if part.geom_type != "LineString" or len(part.coords) < 2:
                continue
            simplified = part.simplify(6.0, preserve_topology=True)
            cells = [
                ((x - frame["west"]) / frame["px"], (frame["north"] - y) / frame["px"])
                for x, y in simplified.coords
            ]
            lines.append(_encode_ring(cells))

    labels = []
    for index, (_, part_geometry, acres) in enumerate(kept):
        if acres < LABEL_MIN_ACRES:
            continue
        point = part_geometry.representative_point()
        labels.append(
            {
                "index": index,
                "at": [
                    round((point.x - frame["west"]) / frame["px"], 1),
                    round((frame["north"] - point.y) / frame["px"], 1),
                ],
                "text": entries[index]["label"],
            }
        )

    return {"units": entries, "lines": lines, "labels": labels}, raster


def _soil_label(info: dict, mukey: str, acres: float) -> str:
    name = info.get("name") or f"unit {mukey}"
    parts = [name]
    if info.get("drainage"):
        parts.append(_short_drainage(info["drainage"]))
    if info.get("om_pct") is not None:
        parts.append(f"{info['om_pct']:.1f}% OM")
    return " \u00b7 ".join(parts)


def _short_drainage(text: str) -> str:
    """Keep the full drainage class: "Poorly" alone reads like a verdict."""

    return text.strip()


def _encode_mask_png(raster: np.ndarray) -> str:
    """A unit-id raster as a palette PNG; flat regions compress to a few KB."""

    from PIL import Image

    image = Image.fromarray(np.clip(raster, 0, 255).astype("uint8"), mode="L")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


# ---------------------------------------------------------------- consistency


def _consistency(
    counts: np.ndarray,
    clear: np.ndarray,
    inside: np.ndarray,
    years: list[int],
) -> dict:
    known = inside & (clear >= MIN_CLEAR_YEARS)
    persistent = known & (counts >= WEAK_YEARS)
    image = _encode_rgba(
        np.clip(counts, 0, 255),
        np.clip(clear, 0, 255),
        np.where(known, 255, np.where(inside, 120, 0)),
    )
    return {
        "overlay": image,
        "years": int(clear.max()) if clear.size else 0,
        # The years that could contribute. A pixel can have fewer clear years
        # than this; the span is what the export file names.
        "span": [min(years), max(years)] if years else [],
        "span_years": list(years),
        "acres": {
            "known": _acres(int(known.sum())),
            "weak_1": _acres(int((known & (counts == 1)).sum())),
            "weak_2": _acres(int((known & (counts == 2)).sum())),
            "weak_3": _acres(int((known & (counts == 3)).sum())),
            "weak_4": _acres(int((known & (counts == 4)).sum())),
            "weak_5": _acres(int((known & (counts >= 5)).sum())),
            "persistent": _acres(int(persistent.sum())),
            "once": _acres(int((known & (counts == 1)).sum())),
            "unknown": _acres(int((inside & ~known).sum())),
        },
        "persistent_pct": round(100.0 * float(persistent.sum()) / max(1, known.sum()), 1),
    }


# ---------------------------------------------------------------------- notes


def _compass(cx: float, cy: float, frame: dict, bbox: tuple[float, float, float, float]) -> str:
    """Where a zone sits inside the field, in the reader's words."""

    x0, y0, x1, y1 = bbox
    half_w = max((x1 - x0) / 2, 1e-6)
    half_h = max((y1 - y0) / 2, 1e-6)
    dx = (cx - (x0 + x1) / 2) / half_w
    dy = ((y0 + y1) / 2 - cy) / half_h  # north positive
    if math.hypot(dx, dy) < 0.24:
        return "Central"
    angle = math.degrees(math.atan2(dy, dx)) % 360
    names = [
        (22.5, "east"), (67.5, "north-east"), (112.5, "north"), (157.5, "north-west"),
        (202.5, "west"), (247.5, "south-west"), (292.5, "south"), (337.5, "south-east"),
        (360.0, "east"),
    ]
    for limit, name in names:
        if angle < limit:
            return name.capitalize()
    return "Central"


def _field_bbox_cells(geometry: dict, frame: dict) -> tuple[float, float, float, float]:
    points = [
        (
            (x - frame["west"]) / frame["px"],
            (frame["north"] - y) / frame["px"],
        )
        for ring in _to_cells(geometry, frame)
        for x, y in ring
    ]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _notes(
    counts: np.ndarray,
    clear: np.ndarray,
    inside: np.ndarray,
    shortfall: np.ndarray,
    unit_raster: np.ndarray | None,
    units: list[dict] | None,
    geometry: dict,
    frame: dict,
) -> list[dict]:
    """Turn the layers into sentences a grower can act on."""

    known = inside & (clear >= MIN_CLEAR_YEARS)
    persistent = known & (counts >= WEAK_YEARS)
    if not persistent.any():
        return []

    labelled, total = ndimage.label(persistent, structure=np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]]))
    bbox = _field_bbox_cells(geometry, frame)
    field_weak = float(persistent.sum())
    field_known = max(1, int(known.sum()))

    zones = []
    for index in range(1, total + 1):
        zone = labelled == index
        cells = int(zone.sum())
        acres = _acres(cells)
        if acres < MIN_ZONE_ACRES:
            continue
        ys, xs = np.nonzero(zone)
        zones.append(
            {
                "acres": acres,
                "cx": float(xs.mean()),
                "cy": float(ys.mean()),
                "cells": cells,
                "mask": zone,
            }
        )
    zones.sort(key=lambda item: -item["acres"])

    notes = []
    for zone in zones[:MAX_NOTES]:
        mask = zone["mask"]
        years_weak = int(round(float(np.median(counts[mask]))))
        years_known = int(round(float(np.median(clear[mask]))))
        deficit = float(np.mean(shortfall[mask]))
        percent = int(round(deficit * 100))
        compass = _compass(zone["cx"], zone["cy"], frame, bbox)

        sentence = (
            f"<b>{compass}</b> ~{zone['acres']:.0f} ac was "
            f"{percent}% below the field median in {years_weak} of {years_known} years."
        )
        soil_sentence, suggestion, soil = _soil_attribution(
            mask, unit_raster, units, field_weak / field_known, zone["acres"]
        )
        notes.append(
            {
                "acres": zone["acres"],
                "compass": compass.lower(),
                "years_weak": years_weak,
                "years_known": years_known,
                "shortfall_pct": percent,
                "soil": soil,
                "text": sentence + " " + soil_sentence,
                "suggestion": suggestion,
            }
        )

    if notes:
        return notes

    # No single contiguous zone qualifies. Say so with numbers rather than
    # going silent: "scattered, none large enough to map" is an answer, and a
    # silent panel would read as "nothing found".
    total_acres = _acres(int(persistent.sum()))
    if total_acres < MIN_ZONE_ACRES:
        return []
    weakest = float(np.max(shortfall[persistent]))
    return [
        {
            "acres": total_acres,
            "compass": "scattered",
            "years_weak": int(round(float(np.median(counts[persistent])))),
            "years_known": int(round(float(np.median(clear[persistent])))),
            "shortfall_pct": int(round(float(np.mean(shortfall[persistent])) * 100)),
            "soil": None,
            "text": (
                f"Weakness recurs in only ~{total_acres:.0f} ac of this field, in "
                f"spots too small to map as zones (largest well under "
                f"{MIN_ZONE_ACRES:.0f} ac), so there is no single weak area to treat; "
                f"the worst spots run up to {int(round(weakest * 100))}% below the field median."
            ),
            "suggestion": (
                "scout the marked spots in the multi-year view before spending on a "
                "variable-rate prescription."
            ),
        }
    ]


def _soil_attribution(
    mask: np.ndarray,
    unit_raster: np.ndarray | None,
    units: list[dict] | None,
    field_weak_fraction: float,
    zone_acres: float,
) -> tuple[str, str, dict | None]:
    """Does this weak zone follow a soil boundary, or not?

    A comparison, not an overlap: a big map unit will always cover a big zone,
    so the question is whether *that unit* is more persistently weak than the
    field as a whole.
    """

    default = (
        "No soil map unit covers enough of it to attribute the weakness.",
        "soil-test this zone before treating it.",
        None,
    )
    if unit_raster is None or not units:
        return default

    ids, counts = np.unique(unit_raster[mask], return_counts=True)
    shares = [
        (int(unit_id), int(count))
        for unit_id, count in zip(ids, counts)
        if unit_id > 0
    ]
    if not shares:
        return default
    unit_id, cells = max(shares, key=lambda item: item[1])
    unit = units[unit_id - 1] if unit_id - 1 < len(units) else None
    if unit is None:
        return default

    share = cells / max(1, int(mask.sum()))
    unit_cells = unit_raster == unit_id
    unit_weak = float(np.sum(unit_cells & mask))
    unit_known = float(np.sum(unit_cells))
    unit_fraction = unit_weak / unit_known if unit_known else 0.0
    ratio = unit_fraction / field_weak_fraction if field_weak_fraction > 0 else 0.0

    description = _describe_unit(unit)
    if zone_acres < SMALL_ZONE_ACRES:
        # A four-acre zone will overlap any map unit by chance; claiming a soil
        # pattern from it would be reading noise.
        text = (
            f"{share:.0%} of it is on {description}, but the zone is small enough "
            "that the overlap says little."
        )
        suggestion = "soil-test this spot and scout it before treating it."
        return text, suggestion, {
            "name": unit["name"],
            "share": round(share, 2),
            "unit_weak_pct": round(unit_fraction * 100, 1),
            "field_weak_pct": round(field_weak_fraction * 100, 1),
            "ratio": round(ratio, 2),
        }
    if share >= 0.4 and ratio >= 1.3:
        text = (
            f"{share:.0%} of it is on {description}, and "
            f"{unit_fraction:.0%} of that unit is persistently weak against "
            f"{field_weak_fraction:.0%} of the field, so a soil change plausibly contributes."
        )
        suggestion = (
            "soil-test this zone before varying seed or nitrogen; the map-unit "
            "boundary is the place to start."
        )
    elif share >= 0.4 and ratio >= 1.15:
        text = (
            f"{share:.0%} of it is on {description}, where {unit_fraction:.0%} is "
            f"persistently weak against {field_weak_fraction:.0%} of the field."
        )
        suggestion = "soil-test this zone and check drainage and planting history."
    else:
        text = (
            f"{share:.0%} of it is on {description}, but the weakness does not "
            f"concentrate there: {unit_fraction:.0%} of that unit is persistently weak "
            f"against {field_weak_fraction:.0%} of the field, so management is as likely "
            "a cause as a soil boundary."
        )
        suggestion = (
            "soil-test the zone, then compare traffic, drainage, and planting history "
            "across the boundary before treating."
        )
    return text, suggestion, {
        "name": unit["name"],
        "share": round(share, 2),
        "unit_weak_pct": round(unit_fraction * 100, 1),
        "field_weak_pct": round(field_weak_fraction * 100, 1),
        "ratio": round(ratio, 2),
    }


def _describe_unit(unit: dict) -> str:
    parts = [unit["name"]]
    extras = []
    if unit.get("drainage"):
        extras.append(f"{unit['drainage'].lower()}")
    if unit.get("om_pct") is not None:
        extras.append(f"{unit['om_pct']:.1f}% OM")
    if extras:
        parts.append(f"({', '.join(extras)})")
    return " ".join(parts)


# ----------------------------------------------------------------------- build


def build_within_field(
    grower,
    ndvi_all_years: dict[int, dict[str, dict]],
    *,
    years,
    mosaic=None,
) -> dict[str, dict]:
    """One record per field, shared by every crop-year block of the page.

    The overlays do not change with the year dropdown — the picker chooses the
    scene — so they are built once and stored under ``meta`` instead of being
    repeated inside each year's payload.
    """

    records: dict[str, dict] = {}
    for item in grower.fields:
        frame = _frame(item.geometry)
        scene_dirs = {
            year: {scene_date(path).isoformat(): path for path in discover_scenes(item.field_dir, year)}
            # Every year on disk, not only the rendered ones: the consistency
            # layer is the whole point of the panel and it spans all of them.
            for year in sorted(set(years) | set(ndvi_all_years))
        }
        peak_dates = {
            year: ((ndvi_all_years.get(year) or {}).get(item.field_id) or {}).get("date")
            for year in ndvi_all_years
        }

        scenes: dict[str, list[dict]] = {}
        peaks: dict[int, dict] = {}
        for year in sorted(ndvi_all_years):
            date = peak_dates.get(year)
            path = scene_dirs.get(year, {}).get(date) if date else None
            if path is None:
                continue
            grid = scene_grid(path, item.geometry, frame)
            if grid is None:
                continue
            peaks[year] = grid
            if year in years:
                scenes[str(year)] = []
                for scene_day, scene_path in sorted(scene_dirs.get(year, {}).items()):
                    scene = grid if scene_day == date else scene_grid(scene_path, item.geometry, frame)
                    if scene is None:
                        continue
                    scenes[str(year)].append(
                        _scene_record(scene_path, scene, frame, peak=scene_day == date)
                    )

        if not peaks:
            records[item.field_id] = {"available": False, "reason": "no clear scenes"}
            continue

        shape = (frame["n"], frame["n"])
        counts = np.zeros(shape, dtype="float32")
        clear = np.zeros(shape, dtype="float32")
        shortfall_sum = np.zeros(shape, dtype="float32")
        shortfall_n = np.zeros(shape, dtype="float32")
        inside = np.zeros(shape, dtype=bool)
        for grid in peaks.values():
            ndvi = grid["ndvi"]
            mask = grid["core"] & np.isfinite(ndvi)
            median = float(np.median(ndvi[mask]))
            # The recurrence test uses a 3x3 median of the same scene. Each
            # year's scene comes from a different Sentinel tile alignment, so a
            # genuinely weak 30 m patch lands up to one cell off between years;
            # without this, a real zone is shredded into single-cell confetti
            # and "weak in 3 of 5 years" undercounts it. The scene map itself is
            # never smoothed — the pixels shown are the pixels measured.
            smoothed = ndimage.median_filter(
                np.where(mask, ndvi, median), size=3, mode="nearest"
            )
            weak = mask & (smoothed < median * WEAK_FRACTION)
            counts[weak] += 1
            clear[mask] += 1
            shortfall_sum[weak] += 1.0 - ndvi[weak] / median
            shortfall_n[weak] += 1
            inside |= grid["inside"]

        shortfall = np.divide(
            shortfall_sum, np.maximum(shortfall_n, 1), out=np.zeros(shape, dtype="float32"),
            where=shortfall_n > 0,
        )
        consistency = _consistency(counts, clear, inside, sorted(peaks))
        soil, unit_raster = _soil_layer(item.field_dir, item.geometry, frame)

        notes = _notes(
            counts, clear, inside, shortfall,
            unit_raster,
            soil["units"] if soil else None,
            item.geometry,
            frame,
        )

        record = {
            "available": True,
            "frame": {key: frame[key] for key in ("n", "px", "west", "north", "lat", "cell_m", "cell_acres")},
            "levels": LEVELS,
            "scenes": scenes,
            "consistency": consistency,
            "soil": soil,
            "notes": notes,
            "boundary": [_encode_ring(ring) for ring in _to_cells(item.geometry, frame)],
            "caveat": (
                "10 m pixels, cloud-masked per scene. Weakness is per-pixel against that "
                "scene's field median, so a whole-field effect cancels out. Recurrence is "
                "counted only over years with clear data, and at least "
                f"{MIN_CLEAR_YEARS} clear years are required before a pixel is judged. "
                "Association with a soil unit is not a cause."
            ),
        }
        if soil is not None:
            # The unit raster rides along for the hover: "which map unit is
            # under this pixel" is the question the overlay is meant to answer.
            soil["raster"] = _encode_mask_png(unit_raster)
        if mosaic is not None:
            mosaic_image = mosaic(frame["lonlat_bbox"])
            if mosaic_image:
                # Named, not positional: contextily returns (left, right, bottom,
                # top), and a positional extent in the payload is one reordering
                # away from drawing the imagery somewhere else entirely.
                left, right, bottom, top = mosaic_image["extent"]
                record["basemap"] = {
                    "source": mosaic_image["data_uri"],
                    "west": float(left),
                    "east": float(right),
                    "south": float(bottom),
                    "north": float(top),
                }
        records[item.field_id] = record
    return records
