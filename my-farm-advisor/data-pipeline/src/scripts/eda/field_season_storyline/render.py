"""Four-panel field-season dashboard.

Panel order is fixed so every field-year reads the same way:

A  Sentinel-2 NDVI scene means with the P10-P90 spread;
B  daily precipitation;
C  daily Tmax/Tmin with hot-day and frost shading;
D  cumulative GDD with the Mar-Nov and May-Sep totals.

All panels share a Mar 1 - Nov 30 date axis. The image is static (Agg), with
no basemap, no interaction, and no HTML wrapper.
"""

from __future__ import annotations

import textwrap
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from .events import Event  # noqa: E402
from .weather import WINDOW_END, WINDOW_START, window_dates  # noqa: E402

GREEN = "#2E7D32"
BLUE = "#0072B2"
LIGHT_BLUE = "#56B4E9"
RED = "#D55E00"
ORANGE = "#E69F00"
GREY = "#4D4D4D"

PANEL_TITLES = {
    "ndvi": "A  Sentinel-2 NDVI",
    "precip": "B  Daily precipitation",
    "temp": "C  Temperature and extremes",
    "gdd": "D  Cumulative GDD",
}


def _style() -> None:
    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.titlesize": 10,
            "axes.labelsize": 9,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "legend.fontsize": 7.5,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.color": "#E6E6E6",
            "grid.linewidth": 0.6,
            "figure.facecolor": "white",
            "savefig.facecolor": "white",
        }
    )


def _callout(ax, text: str, x: float, y: float, dx: float = 8, dy: float = 14) -> None:
    ax.annotate(
        text,
        xy=(x, y),
        xytext=(dx, dy),
        textcoords="offset points",
        fontsize=7.2,
        color="#222222",
        ha="left",
        va="bottom",
        bbox={"boxstyle": "round,pad=0.25", "fc": "white", "ec": "#BBBBBB", "lw": 0.6, "alpha": 0.92},
        arrowprops={"arrowstyle": "-", "lw": 0.7, "color": "#666666"},
        zorder=6,
    )


def _pick(events: list[Event], *kinds: str) -> list[Event]:
    return [event for event in events if event.type in kinds]


def render_dashboard(
    output_path: Path,
    *,
    year: int,
    field_id: str,
    location: str,
    area_acres: float,
    crop: dict,
    window: pd.DataFrame,
    cumulative: pd.DataFrame,
    scenes: list[dict],
    metrics: dict,
    may_sep: dict,
    events: list[Event],
    caption: str,
    base_c: float,
    cap_c: float,
    heavy_rain_mm: float,
    hot_day_c: float,
) -> Path:
    """Render one field-year dashboard PNG and return its path."""

    _style()
    start, end = window_dates(year, WINDOW_START, WINDOW_END)
    x_window = [mdates.date2num(start), mdates.date2num(end)]

    frame = window.copy()
    frame["date"] = pd.to_datetime(frame["date"])
    x_daily = mdates.date2num(frame["date"])

    fig = plt.figure(figsize=(11.5, 14.4), dpi=160)
    grid = fig.add_gridspec(
        5,
        1,
        height_ratios=[2.45, 1.25, 1.65, 1.65, 0.98],
        hspace=0.17,
        left=0.085,
        right=0.975,
        top=0.925,
        bottom=0.035,
    )
    ax_ndvi = fig.add_subplot(grid[0])
    ax_precip = fig.add_subplot(grid[1], sharex=ax_ndvi)
    ax_temp = fig.add_subplot(grid[2], sharex=ax_ndvi)
    ax_gdd = fig.add_subplot(grid[3], sharex=ax_ndvi)
    ax_caption = fig.add_subplot(grid[4])
    panels = [ax_ndvi, ax_precip, ax_temp, ax_gdd]

    fig.suptitle(
        f"{field_id}  |  {year}  |  {crop['name']}",
        x=0.085,
        y=0.978,
        ha="left",
        fontsize=16,
        fontweight="bold",
        color="#1A1A1A",
    )
    fig.text(
        0.085,
        0.953,
        f"{location}  ·  {area_acres:,.1f} ac  ·  CDL dominant class "
        f"{crop['purity_pct']:.1f}% ({crop['source']})  ·  Mar 1 - Nov 30",
        ha="left",
        fontsize=9,
        color=GREY,
    )

    # A - NDVI ---------------------------------------------------------------
    if scenes:
        scene_dates = mdates.date2num([pd.Timestamp(scene["date"]) for scene in scenes])
        means = np.array([scene["mean"] for scene in scenes], dtype=float)
        p10 = np.array([scene["p10"] for scene in scenes], dtype=float)
        p90 = np.array([scene["p90"] for scene in scenes], dtype=float)

        ax_ndvi.fill_between(scene_dates, p10, p90, color=GREEN, alpha=0.17, linewidth=0, label="P10-P90")
        ax_ndvi.plot(scene_dates, means, color=GREEN, linewidth=1.9, marker="o", markersize=4.2, label="Scene mean")
        ax_ndvi.set_ylim(0.0, 1.0)
        ax_ndvi.set_yticks(np.arange(0.0, 1.01, 0.2))
        ax_ndvi.set_ylabel("NDVI (unitless)")

        peak = max(scenes, key=lambda scene: scene["mean"])
        _callout(
            ax_ndvi,
            f"peak {peak['mean']:.2f} on {peak['date']:%b %d}",
            mdates.date2num(pd.Timestamp(peak["date"])),
            peak["mean"],
        )
        decline = _pick(events, "ndvi_decline")
        if decline:
            event = decline[0]
            _callout(
                ax_ndvi,
                event.label.replace("NDVI fell ", "fell "),
                mdates.date2num(pd.Timestamp(event.start)),
                _scene_value(scenes, event.start),
                dx=-152,
                dy=8,
            )
        ax_ndvi.legend(loc="upper left", frameon=False, ncol=2)
    else:
        ax_ndvi.text(
            0.5,
            0.5,
            "No usable Sentinel-2 NDVI scenes for this year",
            transform=ax_ndvi.transAxes,
            ha="center",
            va="center",
            fontsize=9,
            color="#8A4B00",
        )
        ax_ndvi.set_ylim(0.0, 1.0)
        ax_ndvi.set_ylabel("NDVI (unitless)")

    # B - precipitation ------------------------------------------------------
    precip = frame["PRECTOTCORR"].to_numpy(dtype=float)
    ax_precip.bar(x_daily, precip, width=1.1, color=BLUE, alpha=0.85, linewidth=0)
    ax_precip.set_ylabel("Precipitation\n(mm/day)")
    ax_precip.set_ylim(0, max(precip.max() * 1.28, 5))

    heavy = sorted(_pick(events, "heavy_rain"), key=lambda event: event.value, reverse=True)[:2]
    for index, event in enumerate(heavy):
        row = frame.loc[frame["date"].dt.date == event.start]
        if row.empty:
            continue
        _callout(
            ax_precip,
            f"{event.value:.0f} mm {event.start:%b %d}",
            mdates.date2num(row["date"].iloc[0]),
            float(row["PRECTOTCORR"].iloc[0]),
            dx=8 if index == 0 else -88,
            dy=6 + index * 14,
        )
    ax_precip.legend(
        handles=[Patch(facecolor=BLUE, alpha=0.85, label=f"daily total (heavy >= {heavy_rain_mm:.0f} mm)")],
        loc="upper left",
        frameon=False,
    )

    # C - temperature --------------------------------------------------------
    tmax = frame["T2M_MAX"].to_numpy(dtype=float)
    tmin = frame["T2M_MIN"].to_numpy(dtype=float)
    ax_temp.plot(x_daily, tmax, color=RED, linewidth=1.3, label="Tmax")
    ax_temp.plot(x_daily, tmin, color=LIGHT_BLUE, linewidth=1.3, label="Tmin")
    ax_temp.fill_between(
        x_daily, hot_day_c, tmax, where=tmax >= hot_day_c, color=RED, alpha=0.22, linewidth=0, label=f"Tmax >= {hot_day_c:.0f} °C"
    )
    ax_temp.fill_between(
        x_daily, tmin, 0.0, where=tmin <= 0.0, color=LIGHT_BLUE, alpha=0.22, linewidth=0, label="frost (Tmin <= 0 °C)"
    )
    ax_temp.axhline(0.0, color="#9E9E9E", linewidth=0.7, linestyle="--")
    ax_temp.axhline(hot_day_c, color=RED, linewidth=0.7, linestyle=":", alpha=0.8)
    ax_temp.set_ylabel("Temperature (°C)")
    low = min(float(np.nanmin(tmin)), 0.0)
    high = float(np.nanmax(tmax))
    ax_temp.set_ylim(low - 4, high + 4)
    ax_temp.legend(loc="upper left", frameon=False, ncol=2)

    hottest = _pick(events, "hottest_day")
    if hottest:
        event = hottest[0]
        row = frame.loc[frame["date"].dt.date == event.start]
        if not row.empty:
            _callout(
                ax_temp,
                f"{event.value:.1f} °C {event.start:%b %d}",
                mdates.date2num(row["date"].iloc[0]),
                float(row["T2M_MAX"].iloc[0]),
                dx=-46,
                dy=12,
            )
    frost_events = []
    for kind, dx, dy in (("last_spring_frost", 8, -30), ("first_fall_frost", -150, -34)):
        found = _pick(events, kind)
        if not found:
            continue
        event = found[0]
        row = frame.loc[frame["date"].dt.date == event.start]
        if not row.empty:
            _callout(
                ax_temp,
                event.label,
                mdates.date2num(row["date"].iloc[0]),
                float(row["T2M_MIN"].iloc[0]),
                dx=dx,
                dy=dy,
            )

    # D - cumulative GDD -----------------------------------------------------
    cum = cumulative.copy()
    cum["date"] = pd.to_datetime(cum["date"])
    x_cum = mdates.date2num(cum["date"])
    ax_gdd.plot(x_cum, cum["gdd_cum"], color=ORANGE, linewidth=2.0, drawstyle="steps-post", label="cumulative GDD")
    ax_gdd.set_ylabel("Cumulative GDD\n(°C·day)")

    sep_30 = pd.Timestamp(date(year, 9, 30))
    window_total = float(cum["gdd_cum"].iloc[-1]) if not cum.empty else float("nan")

    may_1 = pd.Timestamp(date(year, 5, 1))
    ax_gdd.axvspan(
        mdates.date2num(may_1),
        mdates.date2num(sep_30),
        color=ORANGE,
        alpha=0.07,
        linewidth=0,
    )
    ax_gdd.axvline(mdates.date2num(sep_30), color="#7A7A7A", linewidth=0.9, linestyle="--")
    mid_window = cum.loc[cum["date"] <= pd.Timestamp(date(year, 7, 15))]
    y_mid = float(mid_window["gdd_cum"].iloc[-1]) if not mid_window.empty else 0.0
    _callout(
        ax_gdd,
        f"May 1-Sep 30 window: {may_sep['gdd']:,.0f} GDD",
        mdates.date2num(pd.Timestamp(date(year, 7, 15))),
        y_mid,
        dx=-56,
        dy=24,
    )
    ax_gdd.text(
        0.995,
        0.06,
        f"Mar 1-Nov 30 total: {window_total:,.0f} GDD",
        transform=ax_gdd.transAxes,
        ha="right",
        va="bottom",
        fontsize=7.4,
        color="#5A3D00",
        bbox={"boxstyle": "round,pad=0.3", "fc": "white", "ec": "#D9B36A", "lw": 0.7, "alpha": 0.95},
    )
    ax_gdd.set_ylim(0, window_total * 1.20 if np.isfinite(window_total) else None)
    ax_gdd.legend(loc="upper left", frameon=False)

    # shared x axis ----------------------------------------------------------
    for axis in panels:
        axis.set_xlim(x_window)
        axis.xaxis.set_major_locator(mdates.MonthLocator())
        axis.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        axis.grid(axis="x", visible=False)

    for axis in panels[:-1]:
        axis.tick_params(labelbottom=False)
    ax_gdd.set_xlabel(f"Date ({year})")

    # caption ----------------------------------------------------------------
    ax_caption.axis("off")
    ax_caption.text(
        0.0,
        0.98,
        "Season notes",
        fontsize=9.5,
        fontweight="bold",
        color="#1A1A1A",
        va="top",
    )
    ax_caption.text(
        0.0,
        0.66,
        textwrap.fill(caption, width=116),
        fontsize=8.4,
        color="#333333",
        va="top",
        linespacing=1.45,
    )
    ax_caption.text(
        0.0,
        0.02,
        f"Sources: Sentinel-2 L2A NDVI (Planetary Computer) · NASA POWER daily weather at the field centroid · "
        f"USDA NASS CDL {year}. GDD base {base_c:.0f} °C / cap {cap_c:.0f} °C, capped-average method. "
        "NDVI is a scene mean inside the field polygon, recomputed from the red/NIR bands with the L2A BOA offset; gaps are cloud-masked pixels, not missing dates.",
        fontsize=6.8,
        color="#6B6B6B",
        va="bottom",
    )

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=160, bbox_inches="tight", pad_inches=0.18)
    plt.close(fig)
    return output_path


def _scene_value(scenes: list[dict], day: date) -> float:
    for scene in scenes:
        if scene["date"] == day:
            return float(scene["mean"])
    return float(scenes[-1]["mean"])
