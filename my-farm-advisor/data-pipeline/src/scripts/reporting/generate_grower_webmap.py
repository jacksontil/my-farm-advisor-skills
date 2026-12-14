#!/usr/bin/env python3
"""Generate a lightweight interactive HTML field map for each grower.

The map is built from the canonical runtime boundary files written by the farm
pipeline (``growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson``)
and embeds only field geometry plus a small metadata payload. Basemap tiles are
loaded from Esri World Imagery (or OpenStreetMap) at view time, so no imagery,
rasters, or full data bundles are written into the HTML.

Run from the installed runtime source copy::

    python scripts/reporting/generate_grower_webmap.py --all
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

TOOL_VERSION = "1.0.0"
DATA_PIPELINE_DIRNAME = "data-pipeline"
GEOJSON_CRS_WGS84_TOKENS = ("4326", "crs84", "wgs84", "wgs 84")

ESRI_IMAGERY_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "World_Imagery/MapServer/tile/{z}/{y}/{x}"
)
ESRI_LABELS_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"
)
OSM_URL = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"

ESRI_IMAGERY_ATTRIBUTION = (
    "Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, "
    "and the GIS User Community"
)
ESRI_LABELS_ATTRIBUTION = (
    "Labels &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap "
    "contributors, and the GIS user community"
)
OSM_ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'


# --------------------------------------------------------------------------- #
# Small filesystem / JSON helpers
# --------------------------------------------------------------------------- #
def _die(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def _resolve_data_root(raw: str | None) -> Path:
    value = raw or os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not value:
        _die(
            "DATA_PIPELINE_DATA_ROOT is required (or pass --data-root). "
            "Run data-pipeline/scripts/install.sh first."
        )
    root = Path(value).expanduser()
    if not root.is_absolute():
        _die(f"data root must be an absolute path: {root}")
    if not root.is_dir():
        _die(f"data root does not exist or is not a directory: {root}")
    return root


def _data_pipeline_root(data_root: Path) -> Path:
    base = data_root / DATA_PIPELINE_DIRNAME
    if not base.is_dir():
        _die(f"runtime data-pipeline directory not found: {base}")
    return base


def _load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        _die(f"invalid JSON in {path}: {exc}")


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    _write_text_atomic(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _relative_or_absolute(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return str(path)


def _now_utc() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


# --------------------------------------------------------------------------- #
# Boundary loading
# --------------------------------------------------------------------------- #
def _assert_wgs84(document: dict[str, Any], path: Path) -> None:
    """GeoJSON is lon/lat by spec; reject an explicitly non-WGS84 CRS."""
    crs = document.get("crs")
    if not isinstance(crs, dict):
        return
    name = str(crs.get("properties", {}).get("name", "")).lower()
    if not name:
        return
    if any(token in name for token in GEOJSON_CRS_WGS84_TOKENS):
        return
    _die(
        f"{path} declares CRS {name!r}; the grower web map expects "
        "EPSG:4326 / CRS84 lon-lat boundaries."
    )


def _iter_rings(geometry: dict[str, Any]) -> list[list[list[float]]]:
    geom_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if geom_type == "Polygon":
        return [ring for ring in coordinates or [] if isinstance(ring, list)]
    if geom_type == "MultiPolygon":
        rings: list[list[list[float]]] = []
        for polygon in coordinates or []:
            for ring in polygon or []:
                if isinstance(ring, list):
                    rings.append(ring)
        return rings
    return []


def _round_geometry(geometry: dict[str, Any], ndigits: int = 6) -> dict[str, Any]:
    """Round coordinate pairs to keep the embedded GeoJSON compact."""

    def _round_ring(ring: Any) -> Any:
        rounded = []
        for point in ring:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                rounded.append([round(float(point[0]), ndigits), round(float(point[1]), ndigits)])
            else:
                rounded.append(point)
        return rounded

    geom_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if geom_type == "Polygon":
        out = [_round_ring(ring) for ring in coordinates or []]
    elif geom_type == "MultiPolygon":
        out = [[_round_ring(ring) for ring in polygon] for polygon in coordinates or []]
    else:
        out = coordinates
    return {"type": geom_type, "coordinates": out}


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first_text(*values: Any) -> str | None:
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _feature_properties(
    raw: dict[str, Any],
    *,
    grower_slug: str,
    grower_name: str,
    farm_slug: str,
    farm_name: str,
    farm_state: str | None,
    farm_country: str | None,
) -> dict[str, Any]:
    field_id = _first_text(raw.get("field_id"), raw.get("id"), raw.get("slug"))
    if not field_id:
        return {}
    field_name = _first_text(raw.get("name"), raw.get("field_name"), field_id) or field_id
    properties: dict[str, Any] = {
        "grower_slug": grower_slug,
        "grower_name": grower_name,
        "farm_slug": farm_slug,
        "farm_name": farm_name,
        "field_id": field_id,
        "field_name": field_name,
    }
    optional = {
        "crop": _first_text(raw.get("crop"), raw.get("crop_name")),
        "county": _first_text(raw.get("county"), raw.get("county_name")),
        "state": _first_text(raw.get("state"), farm_state),
        "country": _first_text(raw.get("country"), farm_country),
        "source": _first_text(raw.get("source")),
    }
    for key, value in optional.items():
        if value:
            properties[key] = value
    area_acres = _number(raw.get("area_acres"))
    area_ha = _number(raw.get("area_ha_est"))
    if area_ha is None:
        area_ha = _number(raw.get("area_ha"))
    if area_acres is not None:
        properties["area_acres"] = round(area_acres, 1)
    if area_ha is not None:
        properties["area_ha"] = round(area_ha, 1)
    return properties


def _collect_grower(
    grower_dir: Path,
    *,
    data_pipeline_root: Path,
) -> dict[str, Any]:
    grower_slug = grower_dir.name
    grower_meta = _load_json(grower_dir / "grower.json", {}) or {}
    grower_name = _first_text(grower_meta.get("display_name"), grower_slug) or grower_slug

    features: list[dict[str, Any]] = []
    farms: list[dict[str, Any]] = []
    inputs: list[Path] = []
    warnings: list[str] = []

    if (grower_dir / "grower.json").exists():
        inputs.append(grower_dir / "grower.json")

    farms_root = grower_dir / "farms"
    if not farms_root.is_dir():
        _die(f"grower has no farms directory: {farms_root}")

    for farm_dir in sorted(path for path in farms_root.iterdir() if path.is_dir()):
        boundary_path = farm_dir / "boundary" / "field_boundaries.geojson"
        if not boundary_path.exists():
            warnings.append(f"{farm_dir.name}: missing {boundary_path}")
            continue
        document = _load_json(boundary_path, {}) or {}
        _assert_wgs84(document, boundary_path)
        farm_meta = _load_json(farm_dir / "farm.json", {}) or {}
        farm_slug = farm_dir.name
        farm_name = _first_text(farm_meta.get("display_name"), farm_slug) or farm_slug
        farm_state = _first_text(farm_meta.get("state"))
        farm_country = _first_text(farm_meta.get("country"))

        farm_features: list[dict[str, Any]] = []
        for raw_feature in document.get("features", []) or []:
            geometry = raw_feature.get("geometry") or {}
            if geometry.get("type") not in {"Polygon", "MultiPolygon"}:
                continue
            properties = _feature_properties(
                raw_feature.get("properties") or {},
                grower_slug=grower_slug,
                grower_name=grower_name,
                farm_slug=farm_slug,
                farm_name=farm_name,
                farm_state=farm_state,
                farm_country=farm_country,
            )
            if not properties:
                continue
            farm_features.append(
                {
                    "type": "Feature",
                    "geometry": _round_geometry(geometry),
                    "properties": properties,
                }
            )

        farm_features.sort(key=lambda feature: feature["properties"]["field_id"])
        if not farm_features:
            warnings.append(f"{farm_slug}: boundary file has no polygon fields")
            continue

        features.extend(farm_features)
        farms.append(
            {
                "farm_slug": farm_slug,
                "farm_name": farm_name,
                "field_count": len(farm_features),
            }
        )
        inputs.append(boundary_path)
        if (farm_dir / "farm.json").exists():
            inputs.append(farm_dir / "farm.json")

    if not features:
        _die(f"grower {grower_slug!r} has no usable field polygons under {farms_root}")

    for warning in warnings:
        print(f"  warning: {warning}", file=sys.stderr)

    return {
        "grower_slug": grower_slug,
        "grower_name": grower_name,
        "farms": farms,
        "features": features,
        "inputs": inputs,
        "data_pipeline_root": data_pipeline_root,
    }


# --------------------------------------------------------------------------- #
# HTML rendering
# --------------------------------------------------------------------------- #
_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>__TITLE__</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <style>
    :root {
      --ink: #17231c;
      --muted: #5f6f65;
      --line: #d9e2dc;
      --paper: #f7faf8;
      --accent: #2e7d32;
      --sidebar-width: 320px;
    }
    * { box-sizing: border-box; }
    html, body { height: 100%; margin: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      color: var(--ink);
      background: var(--paper);
    }
    #app { display: flex; height: 100vh; overflow: hidden; }
    #sidebar {
      width: var(--sidebar-width);
      min-width: var(--sidebar-width);
      height: 100%;
      display: flex;
      flex-direction: column;
      background: #ffffff;
      border-right: 1px solid var(--line);
      z-index: 1000;
    }
    #sidebar header { padding: 18px 18px 14px; border-bottom: 1px solid var(--line); }
    .eyebrow {
      font-size: 11px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--muted);
      margin-bottom: 6px;
    }
    #sidebar h1 { font-size: 1.25rem; line-height: 1.2; margin: 0 0 6px; }
    .counts { margin: 0; color: var(--muted); font-size: 0.85rem; }
    #farm-list { flex: 1; overflow-y: auto; padding: 12px; }
    .farm-group { margin-bottom: 14px; }
    .farm-heading {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 8px;
      margin: 0 4px 8px;
    }
    .farm-heading h2 { font-size: 0.9rem; margin: 0; }
    .farm-heading span { color: var(--muted); font-size: 0.75rem; white-space: nowrap; }
    .field-list { list-style: none; margin: 0; padding: 0; }
    .field-row {
      display: flex;
      align-items: center;
      gap: 10px;
      width: 100%;
      padding: 9px 10px;
      border: 1px solid transparent;
      border-radius: 8px;
      background: transparent;
      color: inherit;
      text-align: left;
      cursor: pointer;
      font: inherit;
    }
    .field-row:hover, .field-row:focus-visible {
      background: #eef6f0;
      border-color: #cfe3d4;
      outline: none;
    }
    .swatch {
      width: 12px;
      height: 12px;
      border-radius: 3px;
      flex: 0 0 12px;
      background: #6d6d6d;
    }
    .field-copy { min-width: 0; flex: 1; }
    .field-name { display: block; font-weight: 600; font-size: 0.85rem; }
    .field-sub { display: block; color: var(--muted); font-size: 0.75rem; margin-top: 2px; }
    #field-details {
      border-top: 1px solid var(--line);
      padding: 14px 18px;
      font-size: 0.8rem;
      color: var(--muted);
      min-height: 64px;
    }
    #field-details strong { color: var(--ink); }
    #field-details table { width: 100%; border-collapse: collapse; margin-top: 6px; }
    #field-details td { padding: 3px 0; vertical-align: top; }
    #field-details td:first-child { color: var(--muted); width: 38%; }
    #map { flex: 1; height: 100%; }
    #sidebar-toggle {
      display: none;
      position: absolute;
      top: 12px;
      left: 12px;
      z-index: 1100;
      border: 0;
      border-radius: 8px;
      padding: 9px 12px;
      background: #ffffff;
      color: var(--ink);
      font: inherit;
      font-size: 0.8rem;
      font-weight: 600;
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.18);
      cursor: pointer;
    }
    .legend {
      position: absolute;
      right: 12px;
      bottom: 24px;
      z-index: 1000;
      background: rgba(255, 255, 255, 0.94);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px 12px;
      font-size: 0.75rem;
      line-height: 1.5;
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.12);
    }
    .legend h3 { margin: 0 0 6px; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }
    .legend-item { display: flex; align-items: center; gap: 7px; }
    .legend-swatch { width: 11px; height: 11px; border-radius: 3px; }
    .leaflet-popup-content { margin: 12px 14px; }
    .popup h3 { margin: 0 0 8px; font-size: 0.95rem; }
    .popup table { width: 100%; border-collapse: collapse; font-size: 0.8rem; }
    .popup td { padding: 3px 0; vertical-align: top; }
    .popup td:first-child { color: #5f6f65; width: 38%; }
    .map-note {
      position: absolute;
      left: 50%;
      bottom: 10px;
      transform: translateX(-50%);
      z-index: 1000;
      background: rgba(255, 255, 255, 0.9);
      border-radius: 6px;
      padding: 5px 9px;
      font-size: 0.68rem;
      color: var(--muted);
      white-space: nowrap;
    }
    @media (max-width: 760px) {
      #sidebar {
        position: absolute;
        left: 0;
        top: 0;
        transform: translateX(-100%);
        transition: transform 0.2s ease;
        box-shadow: 4px 0 18px rgba(0, 0, 0, 0.2);
      }
      body.sidebar-open #sidebar { transform: translateX(0); }
      #sidebar-toggle { display: block; }
      .legend { bottom: 34px; }
    }
  </style>
</head>
<body>
  <div id="app">
    <aside id="sidebar" aria-label="Grower fields">
      <header>
        <div class="eyebrow">Grower field map</div>
        <h1 id="grower-title"></h1>
        <p class="counts" id="grower-counts"></p>
      </header>
      <div id="farm-list"></div>
      <div id="field-details">Select a field on the map or in the list.</div>
    </aside>
    <main style="position:relative; flex:1; min-width:0;">
      <div id="map"></div>
      <button id="sidebar-toggle" type="button" aria-controls="sidebar">Fields</button>
      <div class="legend" id="legend" hidden>
        <h3>Crop</h3>
        <div id="legend-items"></div>
      </div>
      <div class="map-note">Boundaries: pipeline GeoJSON &middot; Basemap: Esri World Imagery</div>
    </main>
  </div>

  <script id="map-data" type="application/json">__MAP_DATA__</script>
  <script id="map-meta" type="application/json">__MAP_META__</script>
  <script>
    "use strict";

    const MAP_DATA = JSON.parse(document.getElementById("map-data").textContent);
    const MAP_META = JSON.parse(document.getElementById("map-meta").textContent);
    const FEATURES = MAP_DATA.features || [];

    const CROP_COLORS = {
      corn: "#2e7d32",
      soybeans: "#f9a825",
      soybean: "#f9a825",
      wheat: "#e65100",
      cotton: "#1565c0",
      rice: "#00acc1",
      alfalfa: "#6a8e3a",
      pasture: "#8d6e63",
      fallow: "#9e9e9e",
    };

    function cropColor(crop) {
      if (!crop) return "#6d6d6d";
      return CROP_COLORS[String(crop).trim().toLowerCase()] || "#6d6d6d";
    }

    function esc(value) {
      return String(value ?? "").replace(/[&<>"']/g, (char) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
      }[char]));
    }

    function fmtNumber(value, digits) {
      const number = Number(value);
      if (!Number.isFinite(number)) return "";
      return number.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: 0 });
    }

    function areaLabel(props) {
      const acres = fmtNumber(props.area_acres, 1);
      const hectares = fmtNumber(props.area_ha, 1);
      if (acres && hectares) return `${acres} ac (${hectares} ha)`;
      if (acres) return `${acres} ac`;
      if (hectares) return `${hectares} ha`;
      return "";
    }

    function detailRows(props) {
      const rows = [
        ["Grower", props.grower_name || props.grower_slug],
        ["Farm", props.farm_name || props.farm_slug],
        ["Field", props.field_name || props.field_id],
        ["Crop", props.crop],
        ["Area", areaLabel(props)],
        ["County", [props.county, props.state].filter(Boolean).join(", ")],
        ["Source", props.source],
      ];
      return rows.filter((row) => row[1] !== undefined && row[1] !== null && String(row[1]).trim() !== "");
    }

    function popupHtml(props) {
      const rows = detailRows(props).map(([label, value]) =>
        `<tr><td>${esc(label)}</td><td>${esc(value)}</td></tr>`
      ).join("");
      return `<div class="popup"><h3>${esc(props.field_name || props.field_id)}</h3><table>${rows}</table></div>`;
    }

    function renderDetails(props) {
      const rows = detailRows(props).map(([label, value]) =>
        `<tr><td>${esc(label)}</td><td><strong>${esc(value)}</strong></td></tr>`
      ).join("");
      document.getElementById("field-details").innerHTML = `<table>${rows}</table>`;
    }

    document.getElementById("grower-title").textContent = MAP_META.grower_name;
    document.getElementById("grower-counts").textContent =
      `${MAP_META.farm_count} farm${MAP_META.farm_count === 1 ? "" : "s"} · ` +
      `${MAP_META.field_count} field${MAP_META.field_count === 1 ? "" : "s"}`;

    const map = L.map("map", {
      zoomControl: true,
      preferCanvas: true,
      worldCopyJump: true,
      minZoom: 3,
      maxZoom: 19,
    });

    const imagery = L.tileLayer(__ESRI_IMAGERY_URL__, {
      maxZoom: 19,
      attribution: __ESRI_IMAGERY_ATTRIBUTION__,
    }).addTo(map);

    const labels = L.tileLayer(__ESRI_LABELS_URL__, {
      maxZoom: 19,
      attribution: __ESRI_LABELS_ATTRIBUTION__,
    }).addTo(map);

    const osm = L.tileLayer(__OSM_URL__, {
      maxZoom: 19,
      attribution: __OSM_ATTRIBUTION__,
    });

    L.control.layers(
      { "Satellite (Esri World Imagery)": imagery, "Street (OpenStreetMap)": osm },
      { "Places & boundaries (Esri)": labels },
      { collapsed: true, position: "topright" }
    ).addTo(map);

    L.control.scale({ imperial: true, metric: true, position: "bottomleft" }).addTo(map);

    function fieldStyle(feature) {
      const color = cropColor(feature.properties.crop);
      return {
        color,
        weight: 2,
        opacity: 0.95,
        fillColor: color,
        fillOpacity: 0.18,
      };
    }

    const layersById = {};
    const layersByFarm = {};

    const fieldLayer = L.geoJSON(MAP_DATA, {
      style: fieldStyle,
      onEachFeature: (feature, layer) => {
        const props = feature.properties;
        layersById[props.field_id] = layer;
        (layersByFarm[props.farm_slug] ||= []).push(layer);
        layer.bindPopup(popupHtml(props), { maxWidth: 340 });
        layer.on("click", () => renderDetails(props));
        layer.on("mouseover", () => layer.setStyle({ weight: 3, fillOpacity: 0.3 }));
        layer.on("mouseout", () => layer.setStyle(fieldStyle(feature)));
      },
    }).addTo(map);

    const allBounds = fieldLayer.getBounds();
    if (allBounds.isValid()) {
      map.fitBounds(allBounds, { padding: [30, 30] });
    } else {
      map.setView([39.5, -98.35], 4);
    }

    function zoomToField(fieldId) {
      const layer = layersById[fieldId];
      if (!layer) return;
      map.fitBounds(layer.getBounds(), { padding: [40, 40], maxZoom: 17 });
      layer.openPopup();
      renderDetails(layer.feature.properties);
      document.body.classList.remove("sidebar-open");
    }

    function zoomToFarm(farmSlug) {
      const layers = layersByFarm[farmSlug] || [];
      if (!layers.length) return;
      const group = L.featureGroup(layers);
      map.fitBounds(group.getBounds(), { padding: [40, 40] });
      document.body.classList.remove("sidebar-open");
    }

    function renderFieldList() {
      const farmList = document.getElementById("farm-list");
      const farms = MAP_META.farms || [];
      const fragment = document.createDocumentFragment();

      farms.forEach((farm) => {
        const group = document.createElement("section");
        group.className = "farm-group";

        const heading = document.createElement("div");
        heading.className = "farm-heading";
        const title = document.createElement("h2");
        title.textContent = farm.farm_name;
        const zoom = document.createElement("button");
        zoom.type = "button";
        zoom.className = "field-row";
        zoom.style.width = "auto";
        zoom.style.padding = "2px 6px";
        zoom.style.fontSize = "0.72rem";
        zoom.textContent = "Zoom farm";
        zoom.addEventListener("click", () => zoomToFarm(farm.farm_slug));
        heading.append(title, zoom);
        group.append(heading);

        const list = document.createElement("ul");
        list.className = "field-list";
        FEATURES.filter((feature) => feature.properties.farm_slug === farm.farm_slug)
          .forEach((feature) => {
            const props = feature.properties;
            const item = document.createElement("li");
            const button = document.createElement("button");
            button.type = "button";
            button.className = "field-row";
            button.title = `Zoom to ${props.field_name || props.field_id}`;

            const swatch = document.createElement("span");
            swatch.className = "swatch";
            swatch.style.background = cropColor(props.crop);

            const copy = document.createElement("span");
            copy.className = "field-copy";
            const name = document.createElement("span");
            name.className = "field-name";
            name.textContent = props.field_name || props.field_id;
            const sub = document.createElement("span");
            sub.className = "field-sub";
            sub.textContent = [props.crop, areaLabel(props)].filter(Boolean).join(" · ") || "Field";
            copy.append(name, sub);
            button.append(swatch, copy);
            button.addEventListener("click", () => zoomToField(props.field_id));
            item.append(button);
            list.append(item);
          });

        group.append(list);
        fragment.append(group);
      });

      farmList.replaceChildren(fragment);
    }

    function renderLegend() {
      const crops = [...new Set(FEATURES.map((feature) => feature.properties.crop).filter(Boolean))].sort();
      if (!crops.length) return;
      const container = document.getElementById("legend-items");
      const fragment = document.createDocumentFragment();
      crops.forEach((crop) => {
        const row = document.createElement("div");
        row.className = "legend-item";
        const swatch = document.createElement("span");
        swatch.className = "legend-swatch";
        swatch.style.background = cropColor(crop);
        const label = document.createElement("span");
        label.textContent = crop;
        row.append(swatch, label);
        fragment.append(row);
      });
      container.replaceChildren(fragment);
      document.getElementById("legend").hidden = false;
    }

    document.getElementById("sidebar-toggle").addEventListener("click", () => {
      document.body.classList.toggle("sidebar-open");
    });

    renderFieldList();
    renderLegend();
  </script>
</body>
</html>
"""


def _render_html(
    *,
    grower_name: str,
    grower_slug: str,
    farms: list[dict[str, Any]],
    features: list[dict[str, Any]],
    generated_at: str,
) -> str:
    map_data = {"type": "FeatureCollection", "features": features}
    map_meta = {
        "grower_slug": grower_slug,
        "grower_name": grower_name,
        "farm_count": len(farms),
        "field_count": len(features),
        "farms": farms,
        "generated_at": generated_at,
        "tool_version": TOOL_VERSION,
    }
    map_data_json = json.dumps(map_data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    map_meta_json = json.dumps(map_meta, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")

    replacements = {
        "__TITLE__": html.escape(f"{grower_name} — Field Map"),
        "__MAP_DATA__": map_data_json,
        "__MAP_META__": map_meta_json,
        "__ESRI_IMAGERY_URL__": json.dumps(ESRI_IMAGERY_URL),
        "__ESRI_LABELS_URL__": json.dumps(ESRI_LABELS_URL),
        "__OSM_URL__": json.dumps(OSM_URL),
        "__ESRI_IMAGERY_ATTRIBUTION__": json.dumps(ESRI_IMAGERY_ATTRIBUTION),
        "__ESRI_LABELS_ATTRIBUTION__": json.dumps(ESRI_LABELS_ATTRIBUTION),
        "__OSM_ATTRIBUTION__": json.dumps(OSM_ATTRIBUTION),
    }
    rendered = _HTML_TEMPLATE
    for token, value in replacements.items():
        rendered = rendered.replace(token, value)
    return rendered


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a lightweight interactive HTML field map for each grower "
            "from runtime boundary GeoJSON."
        )
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Absolute runtime data root (defaults to DATA_PIPELINE_DATA_ROOT).",
    )
    parser.add_argument(
        "--grower",
        action="append",
        default=None,
        metavar="SLUG",
        help="Grower slug to map. Repeat for multiple growers. Defaults to all growers.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Map every grower under the runtime growers directory (default).",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Optional output directory. Defaults to "
            "growers/<grower>/derived/maps/. Manifests are written next to the "
            "HTML when this override is used."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned outputs without writing files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    data_root = _resolve_data_root(args.data_root)
    data_pipeline_root = _data_pipeline_root(data_root)
    growers_root = data_pipeline_root / "growers"
    if not growers_root.is_dir():
        _die(f"growers directory not found: {growers_root}")

    available = sorted(
        path.name
        for path in growers_root.iterdir()
        if path.is_dir() and (path / "farms").is_dir()
    )
    if not available:
        _die(f"no growers with farms found under {growers_root}")

    requested = args.grower or []
    if requested:
        missing = sorted(set(requested) - set(available))
        if missing:
            _die(
                "unknown grower slug(s): "
                + ", ".join(missing)
                + f"; available: {', '.join(available)}"
            )
        selected = sorted(set(requested))
    else:
        selected = available

    output_dir = Path(args.output_dir).expanduser() if args.output_dir else None
    if output_dir is not None and not output_dir.is_absolute():
        _die(f"--output-dir must be an absolute path: {output_dir}")

    generated_at = _now_utc()
    print(f"Grower web map — {len(selected)} grower(s) from {growers_root}")
    failures = 0
    for grower_slug in selected:
        grower_dir = growers_root / grower_slug
        try:
            bundle = _collect_grower(grower_dir, data_pipeline_root=data_pipeline_root)
        except SystemExit as exc:
            print(f"  {grower_slug}: {exc}", file=sys.stderr)
            failures += 1
            continue

        farms = bundle["farms"]
        features = bundle["features"]
        grower_name = bundle["grower_name"]

        html_text = _render_html(
            grower_name=grower_name,
            grower_slug=grower_slug,
            farms=farms,
            features=features,
            generated_at=generated_at,
        )
        html_bytes = len(html_text.encode("utf-8"))

        if output_dir is None:
            html_path = grower_dir / "derived" / "maps" / f"{grower_slug}_fields_map.html"
            manifest_path = grower_dir / "manifests" / "grower_webmap.json"
        else:
            html_path = output_dir / f"{grower_slug}_fields_map.html"
            manifest_path = output_dir / f"{grower_slug}_fields_map.manifest.json"

        manifest = {
            "dataset_name": "grower_webmap",
            "tool_version": TOOL_VERSION,
            "generated_at": generated_at,
            "grower_slug": grower_slug,
            "grower_display_name": grower_name,
            "farm_count": len(farms),
            "field_count": len(features),
            "farms": farms,
            "output_html": _relative_or_absolute(html_path, data_pipeline_root),
            "output_html_bytes": html_bytes,
            "inputs": [_relative_or_absolute(path, data_pipeline_root) for path in bundle["inputs"]],
            "basemaps": [
                {
                    "name": "Esri World Imagery",
                    "url": ESRI_IMAGERY_URL,
                    "attribution": "Esri, Maxar, Earthstar Geographics, and the GIS User Community",
                },
                {
                    "name": "Esri World Boundaries and Places",
                    "url": ESRI_LABELS_URL,
                    "attribution": "Esri, HERE, Garmin, OpenStreetMap contributors, and the GIS user community",
                },
                {
                    "name": "OpenStreetMap",
                    "url": OSM_URL,
                    "attribution": "OpenStreetMap contributors",
                },
            ],
            "notes": (
                "Interactive HTML embeds field boundaries and compact metadata only. "
                "Basemap tiles load from Esri or OpenStreetMap at view time; no imagery "
                "or rasters are written into the HTML."
            ),
        }

        if args.dry_run:
            print(
                f"  {grower_slug}: {len(farms)} farm(s), {len(features)} field(s) "
                f"→ would write {html_path} ({html_bytes:,} bytes) and {manifest_path}"
            )
            continue

        _write_text_atomic(html_path, html_text)
        _write_json_atomic(manifest_path, manifest)
        print(
            f"  {grower_slug}: {len(farms)} farm(s), {len(features)} field(s) "
            f"→ {html_path} ({html_bytes / 1024:.1f} KiB)"
        )

    if failures:
        print(f"ERROR: {failures} grower(s) failed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
