"""Static figures for the field-level EDA.

All figures are matplotlib PNGs. No HTML, no interactive layer, and no basemap
tiles: the analysis must render identically offline.
"""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from .stats import format_p
from .load import field_sort_key, state_sort_key

STATE_COLORS = {
    "IL": "#0072B2",
    "IA": "#D55E00",
    "NE": "#009E73",
    "MN": "#CC79A7",
    "IN": "#E69F00",
    "MO": "#56B4E9",
}
_FALLBACK_COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9"]

CROP_COLORS = {
    "Corn": "#F0C808",
    "Soybeans": "#3B7A2A",
    "Winter Wheat": "#C99A2E",
    "Alfalfa": "#8C6BB1",
    "Grass/Pasture": "#8CCF7E",
    "Fallow/Idle": "#BDBDBD",
    "Forest": "#1B5E20",
    "Open Water": "#4A90C2",
    "Unknown": "#E6E6E6",
    "Other": "#D9D9D9",
}
_CROP_INITIALS = {
    "Corn": "C",
    "Soybeans": "S",
    "Winter Wheat": "W",
    "Alfalfa": "A",
    "Grass/Pasture": "G",
    "Fallow/Idle": "F",
    "Forest": "T",
    "Open Water": "O",
    "Unknown": "?",
}


def _style() -> None:
    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.titlesize": 11,
            "axes.labelsize": 9,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "legend.fontsize": 8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": False,
            "figure.facecolor": "white",
            "savefig.facecolor": "white",
        }
    )


def grower_color(state: str, index: int = 0) -> str:
    return STATE_COLORS.get(str(state).upper(), _FALLBACK_COLORS[index % len(_FALLBACK_COLORS)])


def _order_growers(geometry: pd.DataFrame) -> list[tuple[str, str]]:
    pairs = (
        geometry[["grower_slug", "state"]]
        .drop_duplicates()
        .assign(_state_key=lambda frame: frame["state"].map(lambda state: state_sort_key(state)[0]))
        .sort_values(["_state_key", "grower_slug"])
    )
    return list(pairs[["grower_slug", "state"]].itertuples(index=False, name=None))


def _state_order(geometry: pd.DataFrame) -> list[str]:
    return [slug for slug, _ in _order_growers(geometry)]


def _grower_lookup(geometry: pd.DataFrame) -> dict[str, dict]:
    return (
        geometry.drop_duplicates("grower_slug")
        .set_index("grower_slug")[["grower_name", "state", "county"]]
        .to_dict("index")
    )


def _jitter(n: int, width: float = 0.12, seed: int = 7) -> np.ndarray:
    return np.random.default_rng(seed).uniform(-width, width, n)


def _box_strip(
    ax: plt.Axes,
    frame: pd.DataFrame,
    value_col: str,
    group_col: str,
    order: list[str],
    colors: list[str],
    xlabels: list[str],
    ylabel: str,
    title: str,
    p_value: float | None = None,
    fmt: str = "{:,.0f}",
) -> None:
    arrays = [
        frame.loc[frame[group_col] == group, value_col].dropna().to_numpy(dtype=float)
        for group in order
    ]
    positions = np.arange(1, len(order) + 1)
    box = ax.boxplot(
        arrays,
        positions=positions,
        widths=0.45,
        patch_artist=True,
        showfliers=False,
        medianprops={"color": "#222222", "linewidth": 1.4},
        whiskerprops={"color": "#555555", "linewidth": 0.9},
        capprops={"color": "#555555", "linewidth": 0.9},
        boxprops={"linewidth": 0.9},
    )
    for patch, color in zip(box["boxes"], colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.28)
        patch.set_edgecolor(color)
    for position, values, color in zip(positions, arrays, colors):
        if len(values):
            ax.scatter(
                position + _jitter(len(values), 0.10, seed=position),
                values,
                s=20,
                color=color,
                edgecolor="white",
                linewidth=0.4,
                alpha=0.9,
                zorder=3,
            )
            median = float(np.median(values))
            # Keep the label clear of the strip points: jitter is at most
            # +/-0.10 around the position, so anchor just outside the box.
            ax.annotate(
                fmt.format(median),
                (position + 0.265, median),
                ha="left",
                va="center",
                fontsize=7.5,
                color="#222222",
                zorder=6,
                bbox={
                    "boxstyle": "round,pad=0.14",
                    "facecolor": "white",
                    "edgecolor": "none",
                    "alpha": 0.92,
                },
            )
    ax.set_xticks(positions)
    ax.set_xticklabels(xlabels)
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left")
    ax.grid(axis="y", color="#DDDDDD", linewidth=0.5, alpha=0.8)
    ax.set_axisbelow(True)
    if p_value is not None and not (isinstance(p_value, float) and math.isnan(p_value)):
        ax.text(
            0.02,
            0.98,
            f"Kruskal–Wallis {format_p(p_value)}",
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=8,
            bbox={"facecolor": "white", "edgecolor": "#CCCCCC", "pad": 2.5, "alpha": 0.9},
        )


def _footnote(fig: plt.Figure, text: str, y: float = 0.01) -> None:
    fig.text(0.01, y, text, ha="left", va="bottom", fontsize=7.2, color="#444444")


def plot_acreage(
    geometry: pd.DataFrame,
    summary: pd.DataFrame,
    p_value: float,
    path: Path,
) -> None:
    _style()
    order = _state_order(geometry)
    lookup = _grower_lookup(geometry)
    summary_lookup = summary.set_index("grower_slug").to_dict("index")
    colors = [grower_color(lookup[slug]["state"], i) for i, slug in enumerate(order)]
    xlabels = [
        f"{lookup[slug]['grower_name']}\n"
        f"{int(summary_lookup[slug]['n_fields'])} fields · "
        f"{summary_lookup[slug]['total_acres']:,.0f} ac"
        for slug in order
    ]
    fig, ax = plt.subplots(figsize=(8.6, 5.2))
    _box_strip(
        ax,
        geometry,
        "area_acres",
        "grower_slug",
        order,
        colors,
        xlabels,
        "Field area (acres)",
        "Field acreage distribution by grower",
        p_value=p_value,
        fmt="{:,.0f}",
    )
    _footnote(
        fig,
        "Box = IQR and median; points = individual fields. "
        "Area computed in local UTM; stored area cross-checked within 1 ac.",
    )
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def plot_compactness(
    geometry: pd.DataFrame,
    p_polsby: float,
    p_pa: float,
    path: Path,
) -> None:
    _style()
    order = _state_order(geometry)
    lookup = _grower_lookup(geometry)
    colors = [grower_color(lookup[slug]["state"], i) for i, slug in enumerate(order)]
    xlabels = [lookup[slug]["grower_name"] for slug in order]
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 5.0))
    _box_strip(
        axes[0],
        geometry,
        "polsby_popper",
        "grower_slug",
        order,
        colors,
        xlabels,
        "Polsby–Popper compactness (1 = circle)",
        "Polsby–Popper (primary)",
        p_value=p_polsby,
        fmt="{:.3f}",
    )
    _box_strip(
        axes[1],
        geometry,
        "perimeter_area_m_per_ha",
        "grower_slug",
        order,
        colors,
        xlabels,
        "Perimeter / area (m per ha)",
        "Perimeter-to-area (secondary; size-dependent)",
        p_value=p_pa,
        fmt="{:.1f}",
    )
    fig.suptitle("Field shape compactness by grower", x=0.01, ha="left", fontsize=13)
    _footnote(
        fig,
        "Polsby–Popper = 4πA/P². Perimeter/area is shown because it is the familiar "
        "metric, but it rises as fields get smaller; read it with the acreage panel.",
    )
    fig.tight_layout(rect=(0, 0.05, 1, 0.94))
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def plot_crop_heatmap(
    dominant: pd.DataFrame,
    geometry: pd.DataFrame,
    path: Path,
) -> None:
    _style()
    order = _state_order(geometry)
    lookup = _grower_lookup(geometry)
    present = set(dominant["dominant_crop"].dropna().astype(str))
    preferred = [
        "Corn",
        "Soybeans",
        "Winter Wheat",
        "Alfalfa",
        "Grass/Pasture",
        "Fallow/Idle",
        "Forest",
        "Open Water",
        "Unknown",
    ]
    crops = [crop for crop in preferred if crop in present]
    crops += sorted(present - set(crops))
    if not crops:
        crops = ["Unknown"]
    crop_index = {crop: idx for idx, crop in enumerate(crops)}
    cmap = matplotlib.colors.ListedColormap(
        [CROP_COLORS.get(crop, "#D9D9D9") for crop in crops]
    )
    cmap.set_bad("white")
    all_years = sorted(int(year) for year in dominant["year"].unique())

    fig, axes = plt.subplots(1, len(order), figsize=(4.7 * len(order), 6.0))
    if len(order) == 1:
        axes = [axes]
    for ax, slug in zip(axes, order):
        sub = dominant[dominant["grower_slug"] == slug]
        fields = sorted(sub["field_id"].unique(), key=field_sort_key)
        years = sorted(int(year) for year in sub["year"].unique())
        grid = np.full((len(fields), len(years)), np.nan)
        meta: dict[tuple[str, int], tuple[str, float]] = {}
        for row in sub.itertuples(index=False):
            row_index = fields.index(row.field_id)
            col_index = years.index(int(row.year))
            grid[row_index, col_index] = crop_index.get(row.dominant_crop, np.nan)
            meta[(row.field_id, int(row.year))] = (
                row.dominant_crop,
                float(row.dominant_pct),
            )
        ax.imshow(
            grid,
            cmap=cmap,
            vmin=-0.5,
            vmax=len(crops) - 0.5,
            aspect="auto",
            interpolation="nearest",
        )
        for row_index, field in enumerate(fields):
            for col_index, year in enumerate(years):
                crop, purity = meta.get((field, year), ("", float("nan")))
                if not crop:
                    continue
                text_color = "white" if crop in {"Soybeans", "Forest", "Open Water"} else "#1A1A1A"
                marker = "*" if purity < 80 else ""
                ax.text(
                    col_index,
                    row_index,
                    f"{_CROP_INITIALS.get(crop, '?')}{marker} {purity:.0f}",
                    ha="center",
                    va="center",
                    fontsize=7.2,
                    color=text_color,
                )
        ax.set_xticks(range(len(years)))
        ax.set_xticklabels(years)
        ax.set_yticks(range(len(fields)))
        ax.set_yticklabels(fields)
        ax.set_xticks(np.arange(-0.5, len(years), 1), minor=True)
        ax.set_yticks(np.arange(-0.5, len(fields), 1), minor=True)
        ax.grid(which="minor", color="white", linewidth=1.2)
        ax.tick_params(which="both", length=0)
        ax.set_title(
            f"{lookup[slug]['grower_name']} — {lookup[slug]['county']} County\n"
            f"{len(fields)} fields",
            loc="left",
        )
        for spine in ax.spines.values():
            spine.set_visible(False)

    handles = [
        Patch(facecolor=CROP_COLORS.get(crop, "#D9D9D9"), edgecolor="#777777", label=crop)
        for crop in crops
    ]
    fig.legend(
        handles=handles,
        loc="lower center",
        ncol=min(5, len(handles)),
        frameon=False,
        bbox_to_anchor=(0.5, 0.015),
    )
    fig.suptitle(
        f"Dominant CDL crop by field and year ({all_years[0]}–{all_years[-1]})",
        x=0.01,
        ha="left",
        fontsize=13,
    )
    _footnote(
        fig,
        "Cell = dominant crop initial + share of field pixels. "
        "C=Corn, S=Soybeans, W=Winter Wheat, A=Alfalfa, G=Grass/Pasture, "
        "F=Fallow/Idle, T=Forest, O=Open Water. * = dominant class <80%.",
        y=0.085,
    )
    fig.tight_layout(rect=(0, 0.14, 1, 0.93))
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def plot_crop_share(
    share: pd.DataFrame,
    geometry: pd.DataFrame,
    years: list[int],
    path: Path,
) -> None:
    _style()
    order = _state_order(geometry)
    lookup = _grower_lookup(geometry)
    pivot = (
        share.pivot_table(
            index="grower_slug",
            columns="crop_group",
            values="share_pct",
            aggfunc="sum",
            fill_value=0.0,
        )
        .reindex(order)
        .fillna(0.0)
    )
    groups = ["Corn", "Soybeans", "Other"]
    colors = [CROP_COLORS[group] for group in groups]
    fig, ax = plt.subplots(figsize=(8.4, 5.2))
    x = np.arange(len(order))
    bottom = np.zeros(len(order))
    for group, color in zip(groups, colors):
        values = pivot.get(group, pd.Series(0.0, index=order)).to_numpy(dtype=float)
        ax.bar(
            x,
            values,
            bottom=bottom,
            width=0.58,
            color=color,
            edgecolor="white",
            linewidth=0.8,
            label=group,
        )
        for index, value in enumerate(values):
            if value >= 3.0:
                ax.text(
                    x[index],
                    bottom[index] + value / 2.0,
                    f"{value:.1f}%",
                    ha="center",
                    va="center",
                    fontsize=8,
                    color="white" if group != "Corn" else "#1A1A1A",
                )
        bottom += values
    ax.set_xticks(x)
    ax.set_xticklabels([lookup[slug]["grower_name"] for slug in order])
    ax.set_ylim(0, 100)
    ax.set_ylabel("Share of CDL pixels (%)")
    ax.set_title(
        f"Crop-class share by grower, {years[0]}–{years[-1]}", loc="left"
    )
    handles = [
        Patch(facecolor=CROP_COLORS[group], edgecolor="#777777", linewidth=0.6, label=group)
        for group in groups
    ]
    ax.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.085),
        ncol=3,
        frameon=False,
        handlelength=1.6,
        columnspacing=1.8,
    )
    ax.grid(axis="y", color="#DDDDDD", linewidth=0.5)
    ax.set_axisbelow(True)
    _footnote(
        fig,
        "Pixel-weighted across all field-years. Other = every CDL class outside "
        "Corn and Soybeans (each below 1% here). Shares sum to 100% per grower.",
        y=0.008,
    )
    fig.tight_layout(rect=(0, 0.15, 1, 1))
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def plot_diversity(
    diversity: pd.DataFrame,
    geometry: pd.DataFrame,
    years: list[int],
    rho_distinct: float,
    p_distinct: float,
    rho_entropy: float,
    p_entropy: float,
    path: Path,
) -> None:
    _style()
    order = _state_order(geometry)
    lookup = _grower_lookup(geometry)
    colors = {slug: grower_color(lookup[slug]["state"], i) for i, slug in enumerate(order)}
    fig, axes = plt.subplots(1, 2, figsize=(10.6, 5.0))

    for slug in order:
        sub = diversity[diversity["grower_slug"] == slug]
        axes[0].scatter(
            sub["area_acres"],
            sub["distinct_dominant"] + _jitter(len(sub), 0.09, seed=len(slug)),
            s=55,
            color=colors[slug],
            edgecolor="white",
            linewidth=0.6,
            alpha=0.9,
            label=lookup[slug]["grower_name"],
        )
        axes[1].scatter(
            sub["area_acres"],
            sub["entropy_bits"],
            s=55,
            color=colors[slug],
            edgecolor="white",
            linewidth=0.6,
            alpha=0.9,
        )

    axes[0].set_yticks([1, 2])
    axes[0].set_ylim(0.6, 2.4)
    axes[0].set_xlabel("Field area (acres)")
    axes[0].set_ylabel("Distinct dominant crops")
    axes[0].set_title("Distinct dominant crops vs field size", loc="left")
    axes[0].text(
        0.03,
        0.97,
        f"Spearman ρ = {rho_distinct:.2f}\n{format_p(p_distinct)}",
        transform=axes[0].transAxes,
        va="top",
        ha="left",
        fontsize=8.5,
        bbox={"facecolor": "white", "edgecolor": "#CCCCCC", "pad": 3, "alpha": 1.0},
    )

    axes[1].set_xlabel("Field area (acres)")
    axes[1].set_ylabel("Shannon entropy (bits)")
    axes[1].set_title("Crop-mix entropy vs field size", loc="left")
    axes[1].text(
        0.97,
        0.06,
        f"Spearman ρ = {rho_entropy:.2f}\n{format_p(p_entropy)}",
        transform=axes[1].transAxes,
        va="bottom",
        ha="right",
        fontsize=8.5,
        bbox={"facecolor": "white", "edgecolor": "#CCCCCC", "pad": 3, "alpha": 1.0},
    )

    handles = [
        Line2D(
            [0],
            [0],
            marker="o",
            color="none",
            markerfacecolor=colors[slug],
            markeredgecolor="white",
            markersize=7,
            label=lookup[slug]["grower_name"],
        )
        for slug in order
    ]
    axes[0].legend(handles=handles, frameon=False, loc="lower right")
    fig.suptitle("Crop diversity vs field size", x=0.01, ha="left", fontsize=13)
    _footnote(
        fig,
        "Distinct dominant crops counts the classes that dominate each field-year "
        "(1–2 values, so the left panel is intentionally discrete). Entropy uses "
        f"pooled {years[0]}–{years[-1]} CDL pixel counts and is the better-resolved "
        "measure.",
    )
    fig.tight_layout(rect=(0, 0.05, 1, 0.94))
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def plot_selected_field_precip(
    field_year: pd.DataFrame,
    geometry: pd.DataFrame,
    path: Path,
) -> None:
    _style()
    order = _state_order(geometry)
    lookup = _grower_lookup(geometry)
    fig, axes = plt.subplots(1, len(order), figsize=(4.6 * len(order), 4.8), sharey=True)
    if len(order) == 1:
        axes = [axes]
    years = sorted(int(year) for year in field_year["year"].unique())
    y_min = float(field_year["precip_mm"].min())
    y_max = float(field_year["precip_mm"].max())
    y_pad = max(40.0, 0.08 * (y_max - y_min))
    handles = []
    for ax, slug in zip(axes, order):
        sub = field_year[field_year["grower_slug"] == slug]
        areas = (
            geometry[geometry["grower_slug"] == slug]
            .set_index("field_id")["area_acres"]
            .sort_index()
        )
        median_area = float(areas.median())
        selected = sorted(areas.index, key=lambda field: (abs(areas[field] - median_area), field))[0]
        pivot = sub.pivot_table(
            index="year", columns="field_id", values="precip_mm", aggfunc="mean"
        ).sort_index()
        for field in sorted(pivot.columns):
            if field == selected:
                continue
            ax.plot(
                pivot.index,
                pivot[field],
                color="#BDBDBD",
                linewidth=0.8,
                alpha=0.8,
                zorder=1,
            )
        color = grower_color(lookup[slug]["state"], order.index(slug))
        ax.plot(
            pivot.index,
            pivot[selected],
            color=color,
            marker="o",
            markersize=5,
            linewidth=2.2,
            zorder=3,
            label="Selected field",
        )
        ax.plot(
            pivot.index,
            pivot.median(axis=1),
            color="#222222",
            linestyle="--",
            linewidth=1.3,
            zorder=2,
            label="Grower median",
        )
        ax.set_xticks(years)
        ax.set_xlabel("Year")
        ax.set_title(
            f"{lookup[slug]['grower_name']} — {selected}\n"
            f"{areas[selected]:,.0f} ac (median field)",
            loc="left",
        )
        ax.grid(axis="y", color="#DDDDDD", linewidth=0.5)
        ax.set_axisbelow(True)
        ax.set_ylim(y_min - y_pad, y_max + y_pad)
        if ax is axes[0]:
            ax.set_ylabel("May–Sep precipitation (mm)")
        if not handles:
            handles = [
                Line2D(
                    [0],
                    [0],
                    color="#444444",
                    marker="o",
                    linewidth=2.2,
                    label="Selected field (panel color)",
                ),
                Line2D([0], [0], color="#222222", linestyle="--", linewidth=1.3, label="Grower median"),
                Line2D([0], [0], color="#BDBDBD", linewidth=0.8, label="Other fields"),
            ]
    axes[0].legend(handles=handles, frameon=False, loc="upper left")
    fig.suptitle(
        "Growing-season precipitation for one representative field per grower",
        x=0.01,
        ha="left",
        fontsize=13,
    )
    _footnote(
        fig,
        "Selected field = median acreage within the grower (tie-break by field ID). "
        f"Thin gray lines are the other {len(areas) - 1} fields. "
        f"May 1–Sep 30, {years[0]}–{years[-1]}.",
    )
    fig.tight_layout(rect=(0, 0.05, 1, 0.93))
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)


def plot_weather_by_grower(
    field_year: pd.DataFrame,
    geometry: pd.DataFrame,
    p_values: dict[str, float],
    path: Path,
) -> None:
    _style()
    order = _state_order(geometry)
    lookup = _grower_lookup(geometry)
    colors = [grower_color(lookup[slug]["state"], i) for i, slug in enumerate(order)]
    xlabels = [lookup[slug]["grower_name"] for slug in order]
    specs = [
        ("precip_mm", "Growing-season precipitation (mm)", "Precipitation", "{:,.0f}"),
        ("gdd", "Growing-season GDD (°C·day)", "Corn GDD (base 10 °C, cap 30 °C)", "{:,.0f}"),
        ("tmean_c", "Mean temperature (°C)", "Mean daily temperature", "{:.1f}"),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(13.2, 5.0))
    for ax, (column, ylabel, title, fmt) in zip(axes, specs):
        _box_strip(
            ax,
            field_year,
            column,
            "grower_slug",
            order,
            colors,
            xlabels,
            ylabel,
            title,
            p_value=p_values.get(column),
            fmt=fmt,
        )
    fig.suptitle(
        f"Growing-season weather across fields, grouped by grower "
        f"({int(field_year['year'].min())}–{int(field_year['year'].max())})",
        x=0.01,
        ha="left",
        fontsize=13,
    )
    _footnote(
        fig,
        "Each point is one field-year. May 1–Sep 30. Box = IQR and median; "
        "labels are medians. Fields can share a NASA POWER grid cell, so points "
        "stack within a year; pseudo-replication is addressed in the "
        "weather_summary and field-mean sensitivity tables.",
    )
    fig.tight_layout(rect=(0, 0.05, 1, 0.93))
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)
