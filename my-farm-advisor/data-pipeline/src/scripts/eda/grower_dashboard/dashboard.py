"""Assemble the per-year dashboard payload (KPIs, figures, tables, findings)."""

from __future__ import annotations

import math
import os
import statistics
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from scripts.eda.grower_dashboard import (
    detail,
    findings,
    monthly,
    ndvi,
    risk,
    soil_health,
    weather as weather_mod,
    fieldpixels,
)
from scripts.eda.grower_dashboard.basemap import (
    ATTRIBUTION,
    ESRI_URL,
    FIELD_MAX_PIXELS,
    FIELD_QUALITY,
    fetch_basemap,
)
from scripts.eda.grower_dashboard.curves import grid_offsets, season_start
from scripts.eda.grower_dashboard.load import Grower, crop_for_year

YEARS = (2021, 2022, 2023, 2024, 2025)
MONTH_LABELS = ["Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"]

COLORS = {
    "ndvi": "#2E7D32",
    "rain": "#0072B2",
    "heat": "#D55E00",
    "gdd": "#E69F00",
    "grey": "#9E9E9E",
}

#: One line per field on the monthly NDVI chart. Colours are assigned in field
#: order and reused by nothing else on the page, so a reader can follow a line
#: without hunting for its legend entry.
FIELD_PALETTE = [
    "#2E7D32",
    "#0072B2",
    "#D55E00",
    "#CC79A7",
    "#8C564B",
    "#9467BD",
    "#17BECF",
    "#B8860B",
    "#1F77B4",
    "#6A3D9A",
]


def _median(values):
    clean = [value for value in values if value is not None]
    return statistics.median(clean) if clean else None


def _pearson(pairs: list[tuple[float, float]]) -> dict | None:
    if len(pairs) < 2:
        return None
    x = np.array([pair[0] for pair in pairs], dtype=float)
    y = np.array([pair[1] for pair in pairs], dtype=float)
    if np.std(x) < 1e-9 or np.std(y) < 1e-9:
        return {"r": 0.0, "n": int(len(pairs)), "slope": 0.0, "intercept": float(np.mean(y))}
    r = float(np.corrcoef(x, y)[0, 1])
    slope, intercept = np.polyfit(x, y, 1)
    return {"r": round(r, 3), "n": int(len(pairs)), "slope": float(slope), "intercept": float(intercept)}


def _bbox(grower: Grower) -> tuple[float, float, float, float]:
    xs, ys = [], []
    for item in grower.fields:
        for ring in _rings(item.geometry):
            for lon, lat in ring:
                xs.append(lon)
                ys.append(lat)
    return (min(xs), min(ys), max(xs), max(ys))


MAP_HEIGHT = 780
MAP_ASPECT = 1182 / MAP_HEIGHT
DETAIL_MAP_HEIGHT = 430
DETAIL_MAP_ASPECT = 1.28
#: The within-field panel is a 10 m pixel grid with a tight frame, so its
#: basemap can be smaller than the drill-down's zoom and still be sharp.
WITHIN_BASEMAP_PIXELS = 900
WITHIN_BASEMAP_QUALITY = 70

#: Soil score ramp, red to green. One definition feeds the polygon fills, the
#: colorbar in both map renderings, and the CSS-free month restyle in the page.
SOIL_RAMP = [
    [0.0, "#A50026"],
    [0.25, "#F46D43"],
    [0.50, "#FEE08B"],
    [0.75, "#66BD63"],
    [1.0, "#006837"],
]

#: A MapLibre style object embedded in the figure. The same keyless Esri World
#: Imagery tiles the build-time mosaic is cut from, so the interactive map and
#: the offline fallback show the same imagery family — one sharpens as you zoom,
#: the other is a fixed mosaic. The attribution string is what MapLibre's own
#: attribution control renders, so it cannot drift from the provider's terms.
ESRI_TILE_STYLE = {
    "version": 8,
    "sources": {
        "esri": {
            "type": "raster",
            "tiles": [ESRI_URL],
            "tileSize": 256,
            "maxzoom": 19,
            "attribution": ATTRIBUTION,
        }
    },
    "layers": [{"id": "esri", "type": "raster", "source": "esri"}],
}


def _view_for_geometries(
    geometries: list[dict],
    *,
    aspect: float = MAP_ASPECT,
    pad_frac: float = 0.05,
    min_pad_m: float = 500.0,
) -> dict:
    """Ranges that fill a map box without distorting field shapes.

    With equal axis units, Plotly expands a range to satisfy the box aspect.
    Choosing the x range up front avoids grey letterboxing and keeps the
    satellite mosaic covering the whole plot. The same routine serves the
    whole-farm map and a single-field zoom; only the aspect and padding differ.
    """

    from pyproj import Transformer

    points = [point for geometry in geometries for ring in _project(geometry) for point in ring]
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)

    pad = max((ymax - ymin) * pad_frac, min_pad_m)
    y0, y1 = ymin - pad, ymax + pad
    x_center = (xmin + xmax) / 2
    x_half = max((y1 - y0) * aspect / 2, (xmax - xmin) / 2 + pad)
    x0, x1 = x_center - x_half, x_center + x_half
    # Re-derive the y range from the chosen width so the aspect is exact even
    # when the x span (not the y span) was the binding constraint.
    y_half = (x1 - x0) / aspect / 2
    y_center = (ymin + ymax) / 2
    if y_half > (y1 - y0) / 2:
        y0, y1 = y_center - y_half, y_center + y_half

    to_lonlat = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    west, south = to_lonlat.transform(x0, y0)
    east, north = to_lonlat.transform(x1, y1)
    return {
        "x_range": [x0, x1],
        "y_range": [y0, y1],
        "lonlat_bbox": (west, south, east, north),
    }


def _map_view(grower: Grower) -> dict:
    return _view_for_geometries([item.geometry for item in grower.fields])


def _rings(geometry: dict):
    kind = geometry.get("type")
    if kind == "Polygon":
        return geometry.get("coordinates", [])
    if kind == "MultiPolygon":
        return [ring for polygon in geometry.get("coordinates", []) for ring in polygon]
    return []


def _project(geometry: dict) -> list[list[tuple[float, float]]]:
    from pyproj import Transformer

    transformer = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    rings = []
    for ring in _rings(geometry):
        points = [transformer.transform(lon, lat) for lon, lat in ring]
        if points and points[0] != points[-1]:
            points.append(points[0])
        rings.append(points)
    return rings


def _soil_color(score: float | None) -> str:
    if score is None:
        return "#BDBDBD"
    from plotly.colors import sample_colorscale

    return sample_colorscale(SOIL_RAMP, [max(0.0, min(1.0, score / 100.0))])[0]


def _rings_lonlat(geometry: dict) -> list[list[tuple[float, float]]]:
    """Closed lon/lat rings, for a map trace drawn in geographic space."""

    rings: list[list[tuple[float, float]]] = []
    for ring in _rings(geometry):
        points = [(float(lon), float(lat)) for lon, lat in ring]
        if points and points[0] != points[-1]:
            points.append(points[0])
        rings.append(points)
    return rings


def _field_parts(grower: Grower, records: list[dict], crops: dict[str, dict]) -> list[dict]:
    """Everything both map renderings need, field by field.

    The page draws the same fields twice — as a MapLibre tile map when it can
    reach the imagery, and as the embedded mosaic when it cannot. One shared
    description keeps the colours, the hover text, and the trace order
    identical between the two, so falling back changes the imagery and nothing
    else.
    """

    record_by_id = {record["field_id"]: record for record in records}
    parts: list[dict] = []
    for item in grower.fields:
        record = record_by_id.get(item.field_id, {})
        soil = record.get("soil")
        ndvi_record = record.get("ndvi")
        crop = (crops.get(item.field_id) or {}).get("name") or "unknown"
        peak = f"{ndvi_record['value']:.2f}" if ndvi_record else "n/a"
        hover = (
            f"<b>{item.field_id}</b><br>"
            f"{item.acres:,.0f} ac &middot; {crop}<br>"
            f"Peak NDVI: {peak}<br>"
        )
        hover += f"Soil score: {soil['score']:.0f}" if soil else "Soil score: n/a"
        parts.append(
            {
                "field_id": item.field_id,
                "color": _soil_color(soil["score"] if soil else None),
                "hover": hover,
                "rings_3857": _project(item.geometry),
                "rings_lonlat": _rings_lonlat(item.geometry),
            }
        )
    return parts


def _label_points(parts: list[dict], key: str):
    """One label per field, just above the northern edge of its first ring."""

    xs, ys, text = [], [], []
    for part in parts:
        rings = part.get(key) or []
        if not rings or not rings[0]:
            continue
        ring = rings[0]
        ring_x = [point[0] for point in ring]
        ring_y = [point[1] for point in ring]
        xs.append((min(ring_x) + max(ring_x)) / 2)
        ys.append(max(ring_y))
        text.append(part["field_id"])
    return xs, ys, text


def _tile_view(
    lonlat_bbox: tuple[float, float, float, float],
    *,
    width: float = 1120.0,
    height: float = 620.0,
) -> tuple[dict, float]:
    """Centre and zoom that frame the farm in a ``width`` x ``height`` box.

    The browser re-fits with MapLibre's own ``cameraForBounds`` once it knows
    the real size; this is the first-paint guess, so the map is never briefly
    lost at the wrong scale.
    """

    west, south, east, north = lonlat_bbox
    center = {"lon": (west + east) / 2, "lat": (south + north) / 2}
    dlon = max(east - west, 1e-6)
    dlat_mercator = max(
        math.asinh(math.tan(math.radians(north)))
        - math.asinh(math.tan(math.radians(south))),
        1e-6,
    )
    zoom_x = math.log2(360.0 * width / (256.0 * dlon))
    zoom_y = math.log2(2.0 * math.pi * height / (256.0 * dlat_mercator))
    return center, round(min(zoom_x, zoom_y) - 0.12, 2)


def _map_figure(
    grower: Grower,
    records: list[dict],
    crops: dict[str, dict],
    basemap: dict | None,
    view: dict,
) -> dict:
    """The offline map: field polygons over the mosaic embedded at build time.

    Kept even though the page prefers the tile map, because a downloaded copy
    opened from ``file://`` cannot run MapLibre's vector layers and must still
    show the fields. Axes are free so this map zooms, pans, and resets exactly
    like the interactive one.
    """

    parts = _field_parts(grower, records, crops)
    figure = go.Figure()

    for part in parts:
        for ring in part["rings_3857"]:
            figure.add_trace(
                go.Scatter(
                    x=[point[0] for point in ring],
                    y=[point[1] for point in ring],
                    mode="lines",
                    fill="toself",
                    fillcolor=part["color"],
                    line={"color": "#ffffff", "width": 2.4},
                    opacity=0.8,
                    hovertemplate=part["hover"] + "<extra></extra>",
                    # Without this, only the outline answers a hover or a
                    # click: a scatter trace hovers its points by default, and
                    # the point of clicking a field is clicking its middle.
                    hoveron="fills",
                    showlegend=False,
                    name=part["field_id"],
                    # Click ids let the page turn any polygon into a selection
                    # without a second payload lookup.
                    ids=[part["field_id"]] * len(ring),
                )
            )

    label_x, label_y, label_text = _label_points(parts, "rings_3857")
    figure.add_trace(
        go.Scatter(
            x=label_x,
            y=label_y,
            mode="text",
            text=label_text,
            textposition="top center",
            textfont={"size": 10, "color": "#ffffff"},
            hoverinfo="skip",
            showlegend=False,
        )
    )

    layout: dict = {
        "xaxis": {
            "visible": False,
            "range": view["x_range"],
            "fixedrange": False,
            "showgrid": False,
        },
        "yaxis": {
            "visible": False,
            "range": view["y_range"],
            "scaleanchor": "x",
            "scaleratio": 1,
            "fixedrange": False,
            "showgrid": False,
        },
        # Drag pans, the wheel zooms, shift-drag draws a box, and a double click
        # returns to the designed view — the same gestures as the tile map, so a
        # downloaded copy is not the poor relation.
        "dragmode": "pan",
        "margin": {"l": 0, "r": 0, "t": 0, "b": 0},
        "height": MAP_HEIGHT,
        "plot_bgcolor": "#20261f",
        # The page draws its own tooltip (the tile map has no Plotly hover at
        # all, so both maps share one). Plotly's label would sit underneath it.
        "hovermode": False,
        "annotations": [
            {
                "text": "Imagery (c) Esri, Maxar, Earthstar Geographics",
                "xref": "paper",
                "yref": "paper",
                "x": 0.995,
                "y": 0.012,
                "xanchor": "right",
                "showarrow": False,
                "font": {"size": 10, "color": "#ffffff"},
                "bgcolor": "rgba(0,0,0,0.45)",
            },
            {
                "text": f"Regional view: {len(grower.fields)} fields across "
                f"{grower.fields[0].county} County",
                "xref": "paper",
                "yref": "paper",
                "x": 0.005,
                "y": 0.012,
                "xanchor": "left",
                "showarrow": False,
                "font": {"size": 10, "color": "#ffffff"},
                "bgcolor": "rgba(0,0,0,0.45)",
            },
        ],
    }

    if not basemap:
        layout["annotations"][0]["text"] = "Basemap unavailable; field boundaries only"

    figure.update_layout(**layout)
    return figure.to_plotly_json()


def _tile_map_figure(
    grower: Grower,
    records: list[dict],
    crops: dict[str, dict],
    view: dict,
) -> dict:
    """The interactive map: Esri World Imagery tiles with the fields on top.

    Tiles are fetched by MapLibre at view time, so the imagery sharpens as the
    user zooms instead of being fixed at build-time resolution. Nothing is
    embedded here: this figure costs a few KB, and when the tiles cannot be
    reached the page draws :func:`_map_figure` instead.
    """

    parts = _field_parts(grower, records, crops)
    center, zoom = _tile_view(view["lonlat_bbox"])
    figure = go.Figure()

    for part in parts:
        for ring in part["rings_lonlat"]:
            figure.add_trace(
                go.Scattermap(
                    lon=[point[0] for point in ring],
                    lat=[point[1] for point in ring],
                    mode="lines",
                    fill="toself",
                    fillcolor=part["color"],
                    # Imagery has to stay readable through the fill: this is the
                    # map whose whole point is that it gets sharper as you zoom.
                    opacity=0.72,
                    line={"color": "#ffffff", "width": 2.4},
                    hovertemplate=part["hover"] + "<extra></extra>",
                    showlegend=False,
                    name=part["field_id"],
                    ids=[part["field_id"]] * len(ring),
                )
            )

    figure.update_layout(
        map={
            "style": ESRI_TILE_STYLE,
            "center": center,
            "zoom": zoom,
            # The camera belongs to the user: a crop-year change redraws the
            # polygons and must not throw away their zoom.
            "uirevision": "farm-map",
        },
        margin={"l": 0, "r": 0, "t": 0, "b": 0},
        height=MAP_HEIGHT,
        showlegend=False,
        hovermode=False,
    )
    return figure.to_plotly_json()


def _field_map_figure(item, soil: dict | None, basemap: dict | None, view: dict) -> dict:
    """A single-field zoom on the same imagery family as the farm map.

    Same projection and aspect rule as :func:`_map_figure`, one polygon, a
    north arrow, and its own embedded mosaic so the panel works offline. The
    hover deliberately carries only year-invariant facts (acres, soil score):
    the panel is built once, while the crop and NDVI change with the year
    dropdown.
    """

    hover = (
        f"<b>{item.field_id}</b><br>"
        f"{item.acres:,.1f} ac<br>"
        + (f"Soil score: {soil['score']:.0f} ({soil['band']})" if soil else "Soil score: n/a")
    )

    figure = go.Figure()
    for ring in _project(item.geometry):
        x = [point[0] for point in ring]
        y = [point[1] for point in ring]
        figure.add_trace(
            go.Scatter(
                x=x,
                y=y,
                mode="lines",
                # No fill: at field scale the imagery inside the boundary is the
                # evidence, and a solid soil-colour wash would hide it. The score
                # travels in the annotation instead.
                fill="none",
                line={"color": "#FFFFFF", "width": 3.2},
                opacity=1.0,
                hovertemplate=hover + "<extra></extra>",
                showlegend=False,
                name=item.field_id,
                ids=[item.field_id] * len(x),
            )
        )

    layout: dict = {
        "xaxis": {"visible": False, "range": view["x_range"], "fixedrange": True},
        "yaxis": {
            "visible": False,
            "range": view["y_range"],
            "scaleanchor": "x",
            "scaleratio": 1,
            "fixedrange": True,
        },
        "margin": {"l": 0, "r": 0, "t": 0, "b": 0},
        "height": DETAIL_MAP_HEIGHT,
        "plot_bgcolor": "#20261f",
        "hovermode": "closest",
        "annotations": [
            {
                "text": "Imagery (c) Esri, Maxar, Earthstar Geographics",
                "xref": "paper",
                "yref": "paper",
                "x": 0.995,
                "y": 0.012,
                "xanchor": "right",
                "showarrow": False,
                "font": {"size": 9, "color": "#ffffff"},
                "bgcolor": "rgba(0,0,0,0.45)",
            },
            {
                "text": f"{item.field_id} · {item.acres:,.0f} ac"
                + (f" · soil {soil['score']:.0f} ({soil['band']})" if soil else ""),
                "xref": "paper",
                "yref": "paper",
                "x": 0.012,
                "y": 0.012,
                "xanchor": "left",
                "showarrow": False,
                "font": {"size": 10, "color": "#ffffff"},
                "bgcolor": "rgba(0,0,0,0.5)",
            },
            {
                "text": "N",
                "xref": "paper",
                "yref": "paper",
                "x": 0.045,
                "y": 0.965,
                "xanchor": "center",
                "yanchor": "top",
                "showarrow": True,
                "ax": 0.045,
                "ay": 0.885,
                "arrowhead": 2,
                "arrowsize": 1.1,
                "arrowwidth": 1.6,
                "arrowcolor": "#ffffff",
                "font": {"size": 12, "color": "#ffffff"},
                "bgcolor": "rgba(0,0,0,0.45)",
            },
        ],
    }

    if basemap:
        layout["images"] = [
            {
                "source": basemap["data_uri"],
                "xref": "x",
                "yref": "y",
                "x": basemap["extent"][0],
                "y": basemap["extent"][3],
                "sizex": basemap["extent"][1] - basemap["extent"][0],
                "sizey": basemap["extent"][3] - basemap["extent"][2],
                "xanchor": "left",
                "yanchor": "top",
                "sizing": "stretch",
                "layer": "below",
                "opacity": 1.0,
            }
        ]
    else:
        layout["annotations"][0]["text"] = "Basemap unavailable; field boundary only"

    figure.update_layout(**layout)
    return figure.to_plotly_json()


def _ndvi_figure(records: list[dict], crops: dict[str, dict]) -> dict:
    rows = [record for record in records if record.get("ndvi")]
    rows.sort(key=lambda record: record["ndvi"]["value"])
    figure = go.Figure(
        go.Bar(
            x=[record["ndvi"]["value"] for record in rows],
            y=[record["field_id"] for record in rows],
            orientation="h",
            marker_color=COLORS["ndvi"],
            text=[f"{record['ndvi']['value']:.2f}" for record in rows],
            textposition="outside",
            cliponaxis=False,
            customdata=[[
                (crops.get(record["field_id"]) or {}).get("name") or "unknown",
                record["ndvi"]["date"],
            ] for record in rows],
            ids=[record["field_id"] for record in rows],
            hovertemplate="<b>%{y}</b> %{customdata[0]}<br>Peak NDVI %{x:.2f} on %{customdata[1]}<extra></extra>",
        )
    )
    figure.update_layout(
        title={"text": "Peak-season NDVI (Jun 1 - Aug 31)", "x": 0.02, "xanchor": "left"},
        xaxis={"title": "NDVI (unitless)", "range": [0, 1.05]},
        yaxis={"title": ""},
        margin={"l": 80, "r": 45, "t": 50, "b": 50},
        height=320,
        plot_bgcolor="white",
        showlegend=False,
    )
    figure.update_xaxes(gridcolor="#e6e6e6")
    return figure.to_plotly_json()


def _marker_size(record: dict) -> float:
    """Marker diameter in px, scaled by acres and capped for legibility."""

    return max(10.0, min(26.0, float(record["acres"]) / 30.0))


LABEL_OFFSETS = (
    "top center",
    "bottom center",
    "middle right",
    "middle left",
    "top right",
    "bottom right",
    "top left",
    "bottom left",
)


def _label_rect(position: str, cx: float, cy: float, radius: float, width: float, height: float):
    """Label box in pixel coordinates (y grows downwards)."""

    half_w, half_h = width / 2.0, height / 2.0
    if position == "top center":
        return (cx - half_w, cy - radius - height, cx + half_w, cy - radius)
    if position == "bottom center":
        return (cx - half_w, cy + radius, cx + half_w, cy + radius + height)
    if position == "middle right":
        return (cx + radius, cy - half_h, cx + radius + width, cy + half_h)
    if position == "middle left":
        return (cx - radius - width, cy - half_h, cx - radius, cy + half_h)
    if position == "top right":
        return (cx + radius * 0.7, cy - radius * 0.7 - height,
                cx + radius * 0.7 + width, cy - radius * 0.7)
    if position == "bottom right":
        return (cx + radius * 0.7, cy + radius * 0.7,
                cx + radius * 0.7 + width, cy + radius * 0.7 + height)
    if position == "top left":
        return (cx - radius * 0.7 - width, cy - radius * 0.7 - height,
                cx - radius * 0.7, cy - radius * 0.7)
    return (cx - radius * 0.7 - width, cy + radius * 0.7,
            cx - radius * 0.7, cy + radius * 0.7 + height)


def _overlap(first, second) -> float:
    width = min(first[2], second[2]) - max(first[0], second[0])
    height = min(first[3], second[3]) - max(first[1], second[1])
    return width * height if width > 0 and height > 0 else 0.0


def _label_positions(
    rows: list[dict],
    x_range: list[float],
    y_range: list[float],
    width: float = 520.0,
    height: float = 250.0,
    font_px: float = 9.0,
) -> list[str]:
    """Greedy per-point label placement so field names do not collide.

    Plotly exposes no automatic label de-confliction for scatter text, so label
    boxes and marker discs are laid out in an approximate pixel frame (the
    panel's plot area) and each point takes the first candidate position that
    overlaps nothing already placed.
    """

    x0, x1 = x_range
    y0, y1 = y_range
    scale_x = width / max(1e-9, x1 - x0)
    scale_y = height / max(1e-9, y1 - y0)
    char_width = font_px * 0.58
    text_height = font_px * 1.35

    centres = [
        (
            (record["soil"]["score"] - x0) * scale_x,
            height - (record["ndvi"]["value"] - y0) * scale_y,
            _marker_size(record) / 2.0,
        )
        for record in rows
    ]
    marker_boxes = [
        (cx - radius, cy - radius, cx + radius, cy + radius)
        for cx, cy, radius in centres
    ]

    placed: list[tuple[float, float, float, float]] = []
    positions: list[str | None] = [None] * len(rows)
    # Large markers first: they have the least free space around them.
    for index in sorted(range(len(rows)), key=lambda item: -centres[item][2]):
        cx, cy, radius = centres[index]
        label_width = char_width * len(rows[index]["field_id"]) + 2.0
        best, best_cost = None, None
        best_rect = None
        for offset in LABEL_OFFSETS:
            rect = _label_rect(offset, cx, cy, radius, label_width, text_height)
            cost = sum(_overlap(rect, box) for box in placed)
            cost += sum(
                _overlap(rect, box)
                for position, box in enumerate(marker_boxes)
                if position != index
            )
            # Keep the label inside the panel even if that means a small overlap.
            outside = (
                max(0.0, -rect[0]) + max(0.0, rect[2] - width)
                + max(0.0, -rect[1]) + max(0.0, rect[3] - height)
            )
            cost += outside * 40.0
            if cost <= 0.0:
                best, best_rect = offset, rect
                break
            if best_cost is None or cost < best_cost:
                best, best_cost, best_rect = offset, cost, rect
        positions[index] = best or "top center"
        placed.append(best_rect)

    return [position or "top center" for position in positions]


def _scatter_figure(records: list[dict], correlation: dict | None) -> dict:
    rows = [record for record in records if record.get("ndvi") and record.get("soil")]
    figure = go.Figure()
    x_range = [0.0, 105.0]
    y_range = [0.0, 1.05]
    if rows:
        soils = [record["soil"]["score"] for record in rows]
        peaks = [record["ndvi"]["value"] for record in rows]
        # Zoom to the data, with a minimum span so a single field or a tight
        # cluster does not collapse the axes.
        x_pad = max(2.0, 0.10 * (max(soils) - min(soils)))
        y_pad = max(0.015, 0.12 * (max(peaks) - min(peaks)))
        x_range = [max(0.0, min(soils) - x_pad), min(100.0, max(soils) + x_pad)]
        y_range = [max(0.0, min(peaks) - y_pad), min(1.0, max(peaks) + y_pad)]

        positions = _label_positions(rows, x_range, y_range)
        figure.add_trace(
            go.Scatter(
                x=soils,
                y=peaks,
                mode="markers+text",
                text=[record["field_id"] for record in rows],
                textposition=positions,
                textfont={"size": 9, "color": "#37474F"},
                cliponaxis=False,
                marker={
                    "size": [_marker_size(record) for record in rows],
                    "color": COLORS["ndvi"],
                    "line": {"width": 1, "color": "#ffffff"},
                },
                customdata=[
                    [
                        record["acres"],
                        (record.get("crop") or {}).get("name") or "unknown",
                        record["soil"]["band"],
                        record["field_id"],
                    ]
                    for record in rows
                ],
                ids=[record["field_id"] for record in rows],
                hovertemplate=(
                    "<b>%{customdata[3]}</b> %{customdata[1]}<br>"
                    "%{customdata[0]:,.0f} ac<br>"
                    "Soil %{x:.0f} (%{customdata[2]}) &middot; NDVI %{y:.2f}"
                    "<extra></extra>"
                ),
            )
        )
        if findings.relationship_is_meaningful(correlation):
            figure.add_trace(
                go.Scatter(
                    x=x_range,
                    y=[correlation["intercept"] + correlation["slope"] * x for x in x_range],
                    mode="lines",
                    line={"dash": "dash", "color": "#616161"},
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
    figure.update_layout(
        title={
            "text": "Soil score vs peak NDVI"
            + (f": {findings.relationship_text(correlation)}" if correlation else ""),
            "x": 0.02,
            "xanchor": "left",
        },
        xaxis={"title": "Soil health score (0-100)", "range": x_range},
        yaxis={"title": "Peak NDVI", "range": y_range},
        margin={"l": 70, "r": 30, "t": 50, "b": 55},
        height=340,
        plot_bgcolor="white",
        showlegend=False,
    )
    figure.update_xaxes(gridcolor="#e6e6e6")
    figure.update_yaxes(gridcolor="#e6e6e6")
    return figure.to_plotly_json()


def _weather_figure(grower_year: dict, base: dict, anomaly: dict, year: int) -> dict:
    months = list(range(3, 12))
    rain = [grower_year["monthly_rain"].get(month, 0.0) for month in months]
    rain_mean = [base["monthly_rain_mean"].get(month, 0.0) for month in months]
    rain_anom = [anomaly["monthly_rain"].get(month, 0.0) for month in months]
    gdd = [grower_year["cumulative_gdd_by_month"].get(month, 0.0) for month in months]
    gdd_mean = [base["cumulative_gdd_mean"].get(month, 0.0) for month in months]

    figure = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.09,
        row_heights=[0.38, 0.22, 0.40],
        subplot_titles=(
            "Monthly rainfall",
            "Rainfall anomaly vs multi-year mean",
            "Cumulative GDD (base 10 C / cap 30 C)",
        ),
    )
    figure.add_trace(
        go.Bar(
            x=MONTH_LABELS,
            y=rain,
            name=f"{year}",
            marker_color=COLORS["rain"],
            hovertemplate="%{x}: %{y:.0f} mm<extra></extra>",
        ),
        row=1,
        col=1,
    )
    figure.add_trace(
        go.Scatter(
            x=MONTH_LABELS,
            y=rain_mean,
            name="Multi-year mean",
            mode="lines+markers",
            line={"color": "#333333", "dash": "dot"},
            hovertemplate="%{x} mean: %{y:.0f} mm<extra></extra>",
        ),
        row=1,
        col=1,
    )
    figure.add_trace(
        go.Bar(
            x=MONTH_LABELS,
            y=rain_anom,
            name="Anomaly",
            marker_color=["#0072B2" if value >= 0 else "#D55E00" for value in rain_anom],
            text=[f"{value:+.0f}" if abs(value) >= 0.5 else "" for value in rain_anom],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{x}: %{y:+.0f} mm<extra></extra>",
            showlegend=False,
        ),
        row=2,
        col=1,
    )
    figure.add_trace(
        go.Scatter(
            x=MONTH_LABELS,
            y=gdd,
            name=f"{year} GDD",
            mode="lines+markers",
            line={"color": COLORS["gdd"], "width": 3},
            hovertemplate="%{x}: %{y:,.0f} GDD<extra></extra>",
        ),
        row=3,
        col=1,
    )
    figure.add_trace(
        go.Scatter(
            x=MONTH_LABELS,
            y=gdd_mean,
            name="Multi-year mean GDD",
            mode="lines",
            line={"color": "#333333", "dash": "dot"},
            hovertemplate="%{x} mean: %{y:,.0f} GDD<extra></extra>",
        ),
        row=3,
        col=1,
    )
    figure.update_layout(
        height=620,
        margin={"l": 70, "r": 30, "t": 50, "b": 40},
        plot_bgcolor="white",
        legend={"orientation": "h", "y": 1.10, "x": 0.0},
        bargap=0.25,
    )
    for row in (1, 2, 3):
        figure.update_yaxes(gridcolor="#e6e6e6", row=row, col=1)
    figure.update_yaxes(title_text="mm", row=1, col=1)
    figure.update_yaxes(title_text="mm", row=2, col=1)
    figure.update_yaxes(title_text="GDD", row=3, col=1)
    figure.update_xaxes(title_text="", row=1, col=1)
    figure.update_xaxes(title_text="", row=2, col=1)
    return figure.to_plotly_json()


def _monthly_ndvi_figure(months: dict[str, dict], crops: dict[str, dict]) -> dict:
    """One line per field, one point per month, gaps left as gaps.

    ``connectgaps: False`` is the whole point of this chart: a month with no
    cloud-free pass is missing evidence, and a line drawn through it would be a
    claim the satellite did not make.
    """

    labels = [MONTH_LABELS[month - 3] for month in monthly.MONTHS]
    figure = go.Figure()
    for index, field_id in enumerate(sorted(months["3"]["ndvi"]) if months else []):
        values = [
            (months[str(month)]["ndvi"].get(field_id) or {}).get("value")
            for month in monthly.MONTHS
        ]
        if all(value is None for value in values):
            continue
        color = FIELD_PALETTE[index % len(FIELD_PALETTE)]
        figure.add_trace(
            go.Scatter(
                x=labels,
                y=values,
                mode="lines+markers",
                connectgaps=False,
                name=field_id,
                ids=[field_id] * len(labels),
                line={"color": color, "width": 1.5},
                marker={"size": 6, "color": color},
                opacity=0.55,
                customdata=[[(crops.get(field_id) or {}).get("name") or "unknown"] * len(labels)],
                hovertemplate=(
                    "<b>%{text}</b> %{customdata[0]}<br>%{x}: %{y:.2f}"
                    "<extra></extra>"
                ),
                text=[field_id] * len(labels),
            )
        )

    figure.update_layout(
        height=380,
        margin={"l": 60, "r": 10, "t": 20, "b": 45},
        plot_bgcolor="white",
        hovermode="closest",
        legend={"orientation": "h", "y": -0.18, "x": 0, "font": {"size": 10}},
        yaxis={"title": "Monthly mean NDVI", "range": [0, 1]},
        xaxis={"title": ""},
        showlegend=True,
    )
    figure.update_xaxes(gridcolor="#eeeeee")
    figure.update_yaxes(gridcolor="#e6e6e6")
    return figure.to_plotly_json()


def _grower_weather_year(per_field: dict[str, dict]) -> dict:
    """Field-mean weather for one year (fields share a gridded product)."""

    months = range(3, 12)
    return {
        "rain_mm": round(statistics.fmean(item["rain_mm"] for item in per_field.values()), 1),
        "gdd_total": round(statistics.fmean(item["gdd_total"] for item in per_field.values()), 0),
        "monthly_rain": {
            month: round(statistics.fmean(item["monthly_rain"].get(month, 0.0) for item in per_field.values()), 1)
            for month in months
        },
        "cumulative_gdd_by_month": {
            month: round(statistics.fmean(item["cumulative_gdd_by_month"].get(month, 0.0) for item in per_field.values()), 0)
            for month in months
        },
        "hot_days": round(statistics.fmean(item["hot_days"] for item in per_field.values())),
        "heavy_rain_days": round(statistics.fmean(item["heavy_rain_days"] for item in per_field.values())),
        "monthly_hot_days": {
            month: round(
                statistics.fmean(item["monthly_hot_days"].get(month, 0) for item in per_field.values())
            )
            for month in months
        },
        "longest_dry_spell_days": max(item["longest_dry_spell_days"] for item in per_field.values()),
    }


def build_payload(grower: Grower, years=YEARS) -> dict:
    weather_frames = {
        item.field_id: weather_mod.load_weather(item.weather_path)
        for item in grower.fields
        if item.weather_path.exists()
    }

    view = _map_view(grower)
    basemap = (
        None
        if os.environ.get("GROWER_DASHBOARD_SKIP_BASEMAP") == "1"
        else fetch_basemap(view["lonlat_bbox"])
    )
    crops_by_year = {candidate: crop_for_year(grower, candidate) for candidate in YEARS}
    # NDVI history is needed for every supported year: the risk ranking compares
    # a field with its own multi-year mean, not just with its neighbours, and
    # the drill-down draws the same scenes as an interpolated curve.
    ndvi_all_years = {
        year: {
            item.field_id: ndvi.field_peak_ndvi(item.field_dir, year)
            for item in grower.fields
        }
        for year in YEARS
    }
    # One zoomed map per field, built once: the geometry and soil colour do not
    # depend on the crop year, and ten small mosaics cost far less than refetching
    # the farm mosaic at field scale on every render.
    field_maps: dict[str, dict] = {}
    for item in grower.fields:
        field_view = _view_for_geometries(
            [item.geometry],
            aspect=DETAIL_MAP_ASPECT,
            pad_frac=0.12,
            min_pad_m=120.0,
        )
        field_basemap = (
            fetch_basemap(
                field_view["lonlat_bbox"],
                max_pixels=FIELD_MAX_PIXELS,
                quality=FIELD_QUALITY,
            )
            if basemap
            else None
        )
        field_maps[item.field_id] = _field_map_figure(
            item,
            soil_health.score_soil(item.soil),
            field_basemap,
            field_view,
        )
    ndvi_series = {
        item.field_id: {
            year: (ndvi_all_years[year].get(item.field_id) or {}).get("value")
            for year in YEARS
        }
        for item in grower.fields
    }
    # Full records (not just the peak) for the month view: the monthly mean and
    # the through-month maximum both come from the same scene list.
    ndvi_scene_records = {
        item.field_id: {
            candidate: ndvi_all_years[candidate].get(item.field_id) for candidate in YEARS
        }
        for item in grower.fields
    }
    field_soil = {item.field_id: soil_health.score_soil(item.soil) for item in grower.fields}
    # Inside each field: 10 m NDVI scenes, relative zones, the multi-year
    # consistency layer, soil units, and the notes those three imply. Built
    # once here because the scenes do not change with the year dropdown — the
    # picker chooses the scene, and the year block only chooses the default.
    within = fieldpixels.build_within_field(
        grower,
        ndvi_all_years,
        years=years,
        mosaic=(
            lambda bbox: fetch_basemap(
                bbox,
                max_pixels=WITHIN_BASEMAP_PIXELS,
                quality=WITHIN_BASEMAP_QUALITY,
            )
            if basemap
            else None
        ),
    )
    ndvi_by_year = {year: ndvi_all_years[year] for year in years}
    # The climatology baseline always uses every complete year on disk, not
    # only the years being rendered, so a single-year run still compares
    # against the multi-year mean.
    all_metrics = {}
    for candidate in YEARS:
        metrics = {
            field_id: weather_mod.season_metrics(frame, candidate)
            for field_id, frame in weather_frames.items()
        }
        if metrics and all(metrics.values()):
            all_metrics[candidate] = metrics
    grower_weather = {
        year: _grower_weather_year(metrics) for year, metrics in all_metrics.items()
    }
    base = weather_mod.climatology(grower_weather)
    month_base = monthly.month_baseline(grower_weather)
    weather_by_year = {year: all_metrics[year] for year in years if year in all_metrics}

    year_payloads = {}
    for year in years:
        crops = crops_by_year[year]
        records = []
        for item in grower.fields:
            peak = ndvi_by_year[year].get(item.field_id)
            soil = soil_health.score_soil(item.soil)
            missing = []
            if peak is None:
                missing.append("Sentinel scenes")
            if soil is None:
                missing.append("SSURGO soil")
            records.append(
                {
                    "field_id": item.field_id,
                    "acres": item.acres,
                    "crop": crops.get(item.field_id),
                    "ndvi": peak,
                    "soil": soil,
                    "missing": missing,
                }
            )

        anomaly = weather_mod.anomalies(grower_weather, year)
        wet_year = risk.is_wet_year(anomaly["rain_mm"])
        baselines = risk.ndvi_baselines(ndvi_series, year)
        correlation = _pearson(
            [
                (record["soil"]["score"], record["ndvi"]["value"])
                for record in records
                if record.get("soil") and record.get("ndvi")
            ]
        )
        risk_rows = risk.build_risk_rows(records, baselines, wet_year=wet_year)
        gaps = risk.gap_rows(records)
        note = findings.soil_note(records)
        soil_rows = _soil_table(records)
        months = monthly.build_months(
            grower,
            year=year,
            years=YEARS,
            crops=crops,
            ndvi_scenes=ndvi_scene_records,
            soil_by_field=field_soil,
            grower_weather=grower_weather,
            baseline=month_base,
        )

        ndvi_values = [record["ndvi"]["value"] for record in records if record.get("ndvi")]
        soil_values = [record["soil"]["score"] for record in records if record.get("soil")]

        year_payloads[str(year)] = {
            "year": year,
            "kpis": {
                "field_count": len(grower.fields),
                "acres": grower.total_acres,
                "avg_ndvi": round(statistics.fmean(ndvi_values), 3) if ndvi_values else None,
                "ndvi_n": len(ndvi_values),
                "avg_rain_mm": grower_weather[year]["rain_mm"],
                "rain_n": len(weather_by_year[year]),
                "avg_soil": round(statistics.fmean(soil_values), 1) if soil_values else None,
                "soil_n": len(soil_values),
                "rain_anomaly_mm": anomaly["rain_mm"],
                "gdd_total": grower_weather[year]["gdd_total"],
                "gdd_anomaly": anomaly["gdd_total"],
                "hot_days": grower_weather[year]["hot_days"],
            },
            "figures": {
                "map": _map_figure(grower, records, crops, basemap, view),
                "map_tiles": _tile_map_figure(grower, records, crops, view),
                "ndvi": _ndvi_figure(records, crops),
                "scatter": _scatter_figure(records, correlation),
                "weather": _weather_figure(grower_weather[year], base, anomaly, year),
                "monthly_ndvi": _monthly_ndvi_figure(months, crops) if months else None,
            },
            "months": months,
            "correlation": correlation,
            "crops": crops,
            "field_weather": weather_by_year[year],
            "field_summary": [
                {
                    "field_id": record["field_id"],
                    "acres": record["acres"],
                    "crop": (record.get("crop") or {}).get("name"),
                    "peak_ndvi": record["ndvi"]["value"] if record.get("ndvi") else None,
                    "peak_date": record["ndvi"]["date"] if record.get("ndvi") else None,
                    "soil_score": record["soil"]["score"] if record.get("soil") else None,
                    "soil_band": record["soil"]["band"] if record.get("soil") else None,
                    "missing": record["missing"],
                }
                for record in records
            ],
            "soil_table": soil_rows,
            "soil_note": note,
            "soil_farm_average": detail.soil_farm_average(soil_rows),
            "field_detail": detail.build_field_detail(
                grower,
                year=year,
                years=YEARS,
                rendered_years=years,
                crops_by_year=crops_by_year,
                ndvi_all_years=ndvi_all_years,
                weather_frames=weather_frames,
            ),
            "season": {
                "start": season_start(year).isoformat(),
                "offsets": grid_offsets(year),
            },
            "risk_table": risk_rows,
            "risk_note": risk.risk_note(wet_year),
            "wet_year": wet_year,
            "gap_table": gaps,
            "findings": findings.build_findings(
                grower_name=f"{grower.slug.split('-')[0].upper()} grower",
                year=year,
                field_count=len(grower.fields),
                acres=grower.total_acres,
                crops=crops,
                records=records,
                correlation=correlation,
                weather=weather_by_year[year],
                anomaly=anomaly,
                risk_rows=risk_rows,
                ndvi_baselines=baselines,
                soil_note_text=note,
                wet_year=wet_year,
            ),
        }

    return {
        "meta": {
            "grower": grower.slug,
            "farm": grower.farm_name,
            "farm_slug": grower.farm_slug,
            "field_count": len(grower.fields),
            "years": list(years),
            "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "basemap_images": (
                [
                    {
                        "source": basemap["data_uri"],
                        "xref": "x",
                        "yref": "y",
                        "x": basemap["extent"][0],
                        "y": basemap["extent"][3],
                        "sizex": basemap["extent"][1] - basemap["extent"][0],
                        "sizey": basemap["extent"][3] - basemap["extent"][2],
                        "xanchor": "left",
                        "yanchor": "top",
                        "sizing": "stretch",
                        "layer": "below",
                        "opacity": 1.0,
                    }
                ]
                if basemap
                else []
            ),
            "sources": [
                "Sentinel-2 L2A red/NIR and scene classification (Planetary Computer), polygon- and cloud-masked",
                "NASA POWER daily weather (field centroid)",
                "USDA SSURGO soil summaries and map units",
                "USDA CDL crop class per year",
            ],
            "field_maps": field_maps,
            "fieldpixels": within,
            "month_labels": {str(month): label for month, label in monthly.MONTH_LABELS.items()},
            "month_baseline": month_base,
        },
        "years": year_payloads,
    }


def _soil_table(records: list[dict]) -> list[dict]:
    rows = []
    for record in records:
        soil = record.get("soil")
        if not soil:
            rows.append(
                {
                    "field_id": record["field_id"],
                    "acres": record["acres"],
                    "score": None,
                    "band": "no data",
                    "components": {},
                    "dominant_soil": None,
                }
            )
            continue
        rows.append(
            {
                "field_id": record["field_id"],
                "acres": record["acres"],
                "score": soil["score"],
                "band": soil["band"],
                "components": {
                    name: {
                        "label": item["label"],
                        "raw": (
                            round(item["raw"], 2)
                            if isinstance(item["raw"], float)
                            else item["raw"]
                        ),
                        "unit": item["unit"],
                        "score": round(item["score"], 1) if item["score"] is not None else None,
                        "weight": round(item["weight"] * 100, 0),
                        "contribution": round(item["contribution"], 1),
                    }
                    for name, item in soil["components"].items()
                },
                "dominant_soil": soil["dominant_soil"],
            }
        )
    rows.sort(key=lambda row: (-(row["score"] or -1), row["field_id"]))
    return rows
