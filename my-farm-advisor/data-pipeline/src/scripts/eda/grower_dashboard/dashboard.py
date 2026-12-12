"""Assemble the per-year dashboard payload (KPIs, figures, tables, findings)."""

from __future__ import annotations

import os
import statistics
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from scripts.eda.grower_dashboard import findings, ndvi, risk, soil_health, weather as weather_mod
from scripts.eda.grower_dashboard.basemap import fetch_basemap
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


def _map_view(grower: Grower) -> dict:
    """Ranges that fill a wide map box without distorting field shapes.

    With equal axis units, Plotly expands a range to satisfy the box aspect.
    Choosing the x range up front avoids grey letterboxing and keeps the
    satellite mosaic covering the whole plot.
    """

    from pyproj import Transformer

    points = [point for item in grower.fields for ring in _project(item.geometry) for point in ring]
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)

    y_pad = (ymax - ymin) * 0.05 or 500.0
    y0, y1 = ymin - y_pad, ymax + y_pad
    x_center = (xmin + xmax) / 2
    x_half = (y1 - y0) * MAP_ASPECT / 2
    x0, x1 = x_center - x_half, x_center + x_half

    to_lonlat = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    west, south = to_lonlat.transform(x0, y0)
    east, north = to_lonlat.transform(x1, y1)
    return {
        "x_range": [x0, x1],
        "y_range": [y0, y1],
        "lonlat_bbox": (west, south, east, north),
    }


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

    scale = [
        [0.0, "#A50026"],
        [0.25, "#F46D43"],
        [0.50, "#FEE08B"],
        [0.75, "#66BD63"],
        [1.0, "#006837"],
    ]
    return sample_colorscale(scale, [max(0.0, min(1.0, score / 100.0))])[0]


def _map_figure(
    grower: Grower,
    records: list[dict],
    crops: dict[str, dict],
    basemap: dict | None,
    view: dict,
) -> dict:
    record_by_id = {record["field_id"]: record for record in records}
    figure = go.Figure()
    traces = []

    for item in grower.fields:
        record = record_by_id.get(item.field_id, {})
        soil = record.get("soil")
        ndvi_record = record.get("ndvi")
        color = _soil_color(soil["score"] if soil else None)
        hover = (
            f"<b>{item.field_id}</b><br>"
            f"{item.acres:,.0f} ac &middot; {(crops.get(item.field_id) or {}).get('name') or 'unknown'}<br>"
            f"Peak NDVI: {ndvi_record['value']:.2f}<br>" if ndvi_record else
            f"<b>{item.field_id}</b><br>"
            f"{item.acres:,.0f} ac &middot; {(crops.get(item.field_id) or {}).get('name') or 'unknown'}<br>"
            "Peak NDVI: n/a<br>"
        )
        hover += f"Soil score: {soil['score']:.0f}" if soil else "Soil score: n/a"
        for ring in _project(item.geometry):
            x = [point[0] for point in ring]
            y = [point[1] for point in ring]
            traces.append(
                go.Scatter(
                    x=x,
                    y=y,
                    mode="lines",
                    fill="toself",
                    fillcolor=color,
                    line={"color": "#ffffff", "width": 2.4},
                    opacity=0.8,
                    hovertemplate=hover + "<extra></extra>",
                    showlegend=False,
                )
            )

    for trace in traces:
        figure.add_trace(trace)

    # Hidden marker trace exists only to draw the soil-score colorbar.
    figure.add_trace(
        go.Scatter(
            x=[None],
            y=[None],
            mode="markers",
            marker={
                "size": 0.1,
                "opacity": 0,
                "cmin": 0,
                "cmax": 100,
                "colorscale": [
                    [0.0, "#A50026"],
                    [0.25, "#F46D43"],
                    [0.50, "#FEE08B"],
                    [0.75, "#66BD63"],
                    [1.0, "#006837"],
                ],
                "showscale": True,
                "colorbar": {
                    "title": {"text": "Soil score"},
                    "tickvals": [0, 20, 40, 60, 80, 100],
                    "thickness": 12,
                    "len": 0.85,
                },
            },
            hoverinfo="skip",
            showlegend=False,
        )
    )

    # Field labels at polygon centroids; fields are far apart at county scale,
    # so labels stay legible without overlapping the small polygons.
    label_x, label_y, label_text = [], [], []
    for item in grower.fields:
        ring = _project(item.geometry)[0]
        xs_item = [point[0] for point in ring]
        ys_item = [point[1] for point in ring]
        label_x.append((min(xs_item) + max(xs_item)) / 2)
        label_y.append(max(ys_item))
        label_text.append(item.field_id)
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
            "fixedrange": True,
        },
        "yaxis": {
            "visible": False,
            "range": view["y_range"],
            "scaleanchor": "x",
            "scaleratio": 1,
            "fixedrange": True,
        },
        "margin": {"l": 0, "r": 0, "t": 0, "b": 0},
        "height": MAP_HEIGHT,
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


def _scatter_figure(records: list[dict], correlation: dict | None) -> dict:
    rows = [record for record in records if record.get("ndvi") and record.get("soil")]
    figure = go.Figure()
    if rows:
        figure.add_trace(
            go.Scatter(
                x=[record["soil"]["score"] for record in rows],
                y=[record["ndvi"]["value"] for record in rows],
                mode="markers",
                marker={
                    "size": [max(10, min(26, record["acres"] / 30)) for record in rows],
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
                hovertemplate=(
                    "<b>%{customdata[3]}</b> %{customdata[1]}<br>"
                    "%{customdata[0]:,.0f} ac<br>"
                    "Soil %{x:.0f} (%{customdata[2]}) &middot; NDVI %{y:.2f}"
                    "<extra></extra>"
                ),
            )
        )
        if correlation and correlation["n"] >= 2:
            xs = [min(record["soil"]["score"] for record in rows), max(record["soil"]["score"] for record in rows)]
            figure.add_trace(
                go.Scatter(
                    x=xs,
                    y=[correlation["intercept"] + correlation["slope"] * x for x in xs],
                    mode="lines",
                    line={"dash": "dash", "color": "#616161"},
                    hoverinfo="skip",
                    showlegend=False,
                )
            )
    figure.update_layout(
        title={
            "text": (
                "Soil score vs peak NDVI"
                + (f"  (r = {correlation['r']:.2f}, n = {correlation['n']})" if correlation else "")
            ),
            "x": 0.02,
            "xanchor": "left",
        },
        xaxis={"title": "Soil health score (0-100)", "range": [0, 105]},
        yaxis={"title": "Peak NDVI", "range": [0, 1.05]},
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
    crops_by_year = {year: crop_for_year(grower, year) for year in years}
    ndvi_by_year = {
        year: {
            item.field_id: ndvi.field_peak_ndvi(item.field_dir, year)
            for item in grower.fields
        }
        for year in years
    }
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
        correlation = _pearson(
            [
                (record["soil"]["score"], record["ndvi"]["value"])
                for record in records
                if record.get("soil") and record.get("ndvi")
            ]
        )
        risk_rows = risk.build_risk_rows(records, weather_by_year[year])
        gaps = risk.gap_rows(records)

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
                "ndvi": _ndvi_figure(records, crops),
                "scatter": _scatter_figure(records, correlation),
                "weather": _weather_figure(grower_weather[year], base, anomaly, year),
            },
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
            "soil_table": _soil_table(records),
            "risk_table": risk_rows,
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
                "Sentinel-2 L2A red/NIR (Planetary Computer), polygon-masked",
                "NASA POWER daily weather (field centroid)",
                "USDA SSURGO soil summaries",
                "USDA CDL crop class per year",
            ],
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
