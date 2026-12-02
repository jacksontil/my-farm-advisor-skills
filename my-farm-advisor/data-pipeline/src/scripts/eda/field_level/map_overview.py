"""Static farm-overview map: one north-up panel per grower plus a state locator."""

from __future__ import annotations

import math
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.patheffects as path_effects
import geopandas as gpd
from matplotlib.colors import to_rgba
from matplotlib.patches import Patch
from matplotlib.transforms import Bbox
from shapely import affinity

from .boundaries import farm_utm_epsg
from .load import FarmInfo
from .plots import grower_color

ACRES_PER_HECTARE = 2.471053814671653


def _panel_geometry(
    frame: gpd.GeoDataFrame,
    epsg: int,
    minx: float,
    miny: float,
) -> gpd.GeoDataFrame:
    projected = frame.to_crs(epsg)
    matrix = [0.001, 0.0, 0.0, 0.001, -minx * 0.001, -miny * 0.001]
    out = projected.copy()
    out["geometry"] = projected.geometry.apply(
        lambda geometry: affinity.affine_transform(geometry, matrix)
    )
    return out


def _add_north_arrow(ax: plt.Axes) -> None:
    ax.annotate(
        "",
        xy=(0.92, 0.92),
        xytext=(0.92, 0.81),
        xycoords="axes fraction",
        textcoords="axes fraction",
        arrowprops={"arrowstyle": "-|>", "linewidth": 2.4, "color": "#222222"},
        zorder=20,
    )
    ax.text(
        0.92,
        0.945,
        "N",
        transform=ax.transAxes,
        ha="center",
        va="center",
        fontsize=12,
        fontweight="bold",
        bbox={"boxstyle": "round,pad=0.16", "facecolor": "white", "edgecolor": "#999999"},
        zorder=21,
    )


def _county_outline(
    counties: gpd.GeoDataFrame,
    farm: FarmInfo,
) -> gpd.GeoDataFrame:
    if counties.empty or "state_fips" not in counties.columns:
        return counties.iloc[0:0]
    mask = counties["state_fips"].astype(str).str.zfill(2) == farm.state_fips
    names = counties["county_name"].astype(str).str.lower()
    full = (
        counties["county_name_full"].astype(str).str.lower()
        if "county_name_full" in counties.columns
        else names
    )
    wanted = farm.county.lower()
    return counties[mask & (names.eq(wanted) | full.eq(f"{wanted} county"))]


def _label_parts(field_ids: list[str]) -> tuple[str, list[str]]:
    """Return a shared prefix and short labels for a panel of field IDs."""

    matches = [re.match(r"^(.*?)(\d+)$", field_id) for field_id in field_ids]
    if all(matches) and len({match.group(1) for match in matches}) == 1:
        return matches[0].group(1), [match.group(2) for match in matches]
    return "", list(field_ids)


def _place_field_labels(ax: plt.Axes, panel: gpd.GeoDataFrame) -> tuple[str, list[str]]:
    """Annotate short field labels, nudging and drawing leaders when needed."""

    field_ids = [str(value) for value in panel["field_id"].tolist()]
    prefix, short_labels = _label_parts(field_ids)

    evidence: list[tuple[object, tuple[float, float], object]] = []
    for row, label in zip(panel.itertuples(index=False), short_labels):
        point = row.geometry.centroid
        annotation = ax.annotate(
            label,
            (point.x, point.y),
            xytext=(0, 0),
            textcoords="offset points",
            ha="center",
            va="center",
            fontsize=7.6,
            color="#111111",
            path_effects=[
                path_effects.withStroke(linewidth=2.2, foreground="white")
            ],
            zorder=8,
        )
        evidence.append((annotation, (point.x, point.y), row.geometry))

    figure = ax.figure
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    scale = figure.dpi / 72.0
    accepted: list[Bbox] = []
    offsets: list[tuple[float, float]] = [(0, 0)]
    for radius in (14, 24, 34):
        for dx, dy in (
            (0, 1),
            (0, -1),
            (1, 0),
            (-1, 0),
            (0.72, 0.72),
            (-0.72, 0.72),
            (0.72, -0.72),
            (-0.72, -0.72),
        ):
            offsets.append((dx * radius, dy * radius))
    padding = 7.0 * scale
    axes_extent = ax.get_window_extent(renderer)
    for annotation, xy, geometry in evidence:
        base = annotation.get_window_extent(renderer)
        chosen: tuple[float, float] | None = None
        for dx, dy in offsets:
            candidate = Bbox.from_bounds(
                base.x0 + dx * scale,
                base.y0 + dy * scale,
                base.width,
                base.height,
            ).padded(padding)
            if not axes_extent.contains(candidate.x0, candidate.y0) or not axes_extent.contains(
                candidate.x1, candidate.y1
            ):
                continue
            if not any(candidate.overlaps(other) for other in accepted):
                chosen = (dx, dy)
                accepted.append(candidate)
                break
        if chosen is None:
            accepted.append(base.padded(padding))
            continue
        annotation.set_position(chosen)
        if chosen != (0, 0):
            ax.annotate(
                "",
                xy=(geometry.centroid.x, geometry.centroid.y),
                xytext=chosen,
                textcoords="offset points",
                arrowprops={"arrowstyle": "-", "color": "#777777", "linewidth": 0.55},
                zorder=7,
            )
    return prefix, short_labels


def _plot_panel(
    ax: plt.Axes,
    farm: FarmInfo,
    boundary: gpd.GeoDataFrame,
    counties: gpd.GeoDataFrame,
    color: str,
) -> None:
    epsg = farm_utm_epsg(boundary)
    projected = boundary.to_crs(epsg)
    minx, miny, maxx, maxy = projected.total_bounds
    panel = _panel_geometry(boundary, epsg, minx, miny)

    county_match = _county_outline(counties, farm)
    if not county_match.empty:
        county_panel = _panel_geometry(county_match, epsg, minx, miny)
        county_panel.boundary.plot(ax=ax, color="#8A8A8A", linewidth=0.9, zorder=1)

    panel.plot(
        ax=ax,
        facecolor=to_rgba(color, 0.42),
        edgecolor=color,
        linewidth=1.25,
        zorder=2,
    )

    width = (maxx - minx) / 1000.0
    height = (maxy - miny) / 1000.0
    pad = max(0.25, 0.07 * max(width, height))
    ax.set_xlim(-pad, width + pad)
    ax.set_ylim(-pad, height + pad)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("km E from farm SW corner")
    ax.set_ylabel("km N")
    ax.tick_params(labelsize=7.5)
    ax.grid(color="#E5E5E5", linewidth=0.45, zorder=0)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color("#BBBBBB")

    prefix, _ = _place_field_labels(ax, panel)

    total_acres = (
        float(projected.geometry.area.sum()) / 10_000.0 * ACRES_PER_HECTARE
    )
    label_note = f" · labels = {prefix}N" if prefix else ""
    ax.set_title(
        f"{farm.short_name} — {farm.county} County\n"
        f"{farm.field_count} fields · {total_acres:,.0f} ac{label_note}",
        loc="left",
        fontsize=9.5,
    )
    _add_north_arrow(ax)


def _plot_locator(
    ax: plt.Axes,
    states: gpd.GeoDataFrame,
    farms: list[FarmInfo],
    colors: dict[str, str],
) -> None:
    projected = states.to_crs("EPSG:5070")
    excluded = {"AK", "HI", "PR", "VI", "GU", "AS", "MP"}
    lower48 = projected[
        ~projected["state_code"].astype(str).isin(excluded)
    ]
    lower48.plot(ax=ax, facecolor="#F1F1F1", edgecolor="#CFCFCF", linewidth=0.45, zorder=1)

    state_colors: dict[str, str] = {}
    for farm in farms:
        state_colors.setdefault(farm.state, colors[farm.farm_slug])
    for state_code, color in state_colors.items():
        selected = projected[projected["state_code"].astype(str) == state_code]
        if selected.empty:
            continue
        selected.plot(
            ax=ax,
            color=color,
            alpha=0.30,
            edgecolor=color,
            linewidth=0.9,
            zorder=2,
        )

    for farm in farms:
        centroid = (
            gpd.GeoSeries(
                [states[states["state_code"].astype(str) == farm.state].geometry.union_all().centroid],
                crs="EPSG:4326",
            )
            .to_crs("EPSG:5070")
            .iloc[0]
        )
        ax.scatter(
            centroid.x,
            centroid.y,
            marker="*",
            s=95,
            color=colors[farm.farm_slug],
            edgecolor="white",
            linewidth=0.7,
            zorder=5,
        )
        ax.annotate(
            farm.state,
            (centroid.x, centroid.y),
            xytext=(5, 4),
            textcoords="offset points",
            fontsize=8,
            fontweight="bold",
            color="#222222",
            zorder=6,
        )

    selected_all = projected[
        projected["state_code"].astype(str).isin(set(state_colors))
    ]
    if selected_all.empty:
        selected_all = lower48
    bounds = selected_all.total_bounds
    pad = 260_000
    ax.set_xlim(bounds[0] - pad, bounds[2] + pad)
    ax.set_ylim(bounds[1] - pad, bounds[3] + pad)
    ax.set_aspect("equal", adjustable="box")
    ax.set_title("Farm locations", loc="left", fontsize=9.5)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("")
    ax.set_ylabel("")
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.text(
        0.01,
        0.02,
        "Albers Equal Area (EPSG:5070)",
        transform=ax.transAxes,
        fontsize=6.8,
        color="#666666",
        ha="left",
        va="bottom",
    )


def plot_overview_map(
    farms: list[FarmInfo],
    boundaries: dict[str, gpd.GeoDataFrame],
    states: gpd.GeoDataFrame,
    counties: gpd.GeoDataFrame,
    path: Path,
) -> None:
    n = len(farms)
    ncols = min(3, n)
    nrows = int(math.ceil(n / ncols))
    fig = plt.figure(figsize=(5.2 * ncols, 5.2 * nrows + 2.5))
    grid = fig.add_gridspec(
        nrows,
        ncols,
        left=0.045,
        right=0.98,
        top=0.90,
        bottom=0.31,
        wspace=0.18,
        hspace=0.30,
    )

    colors = {
        farm.farm_slug: grower_color(farm.state, index)
        for index, farm in enumerate(farms)
    }
    for index, farm in enumerate(farms):
        ax = fig.add_subplot(grid[index // ncols, index % ncols])
        _plot_panel(
            ax,
            farm,
            boundaries[farm.farm_slug],
            counties,
            colors[farm.farm_slug],
        )

    locator = fig.add_axes([0.06, 0.035, 0.38, 0.20])
    _plot_locator(locator, states, farms, colors)

    legend_ax = fig.add_axes([0.50, 0.04, 0.46, 0.18])
    legend_ax.axis("off")
    handles = [
        Patch(
            facecolor=to_rgba(colors[farm.farm_slug], 0.42),
            edgecolor=colors[farm.farm_slug],
            label=farm.short_name,
        )
        for farm in farms
    ]
    legend_ax.legend(
        handles=handles,
        loc="upper left",
        frameon=False,
        title="Grower",
        title_fontsize=9,
        ncol=1,
    )
    legend_ax.text(
        0.0,
        0.10,
        "Panels are north-up farm overviews in each local UTM zone.\n"
        "Axes show km from each farm's SW corner; field labels are numeric suffixes.",
        transform=legend_ax.transAxes,
        fontsize=8,
        color="#444444",
        va="bottom",
    )

    total_fields = sum(farm.field_count for farm in farms)
    grower_names = ", ".join(farm.short_name for farm in farms)
    fig.suptitle(
        f"All {total_fields} field boundaries by grower — {grower_names}",
        x=0.01,
        ha="left",
        fontsize=14,
    )
    fig.text(
        0.01,
        0.004,
        "Colors identify growers and repeat across panels. Field labels are numeric "
        "suffixes (e.g., 7 = il-csb-7); panel titles give the prefix. County outlines "
        "in gray; locator stars mark farm centroids.",
        ha="left",
        va="bottom",
        fontsize=7.2,
        color="#444444",
    )
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)
