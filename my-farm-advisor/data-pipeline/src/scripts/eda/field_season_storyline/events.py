"""Event detection and caption generation for a field-season storyline.

Events are deliberately simple, threshold-based, and reproducible. Every
threshold is recorded in the events JSON so a reader can see why a callout
appeared. The caption is assembled from measured values only; it never claims
yield, management, or irrigation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from .weather import daily_gdd

DEFAULTS = {
    "heavy_rain_mm": 25.0,
    "hot_day_c": 32.0,
    "frost_c": 0.0,
    "dry_spell_days": 14,
    "dry_spell_mm": 1.0,
    "greenup_delta": 0.08,
    "decline_delta": 0.06,
    "dip_delta": 0.05,
}


def _fmt_temp(value: float) -> str:
    """One decimal, without the cosmetic "-0.0"."""

    text = f"{value:.1f}"
    return "0.0" if text == "-0.0" else text


@dataclass(frozen=True)
class Event:
    type: str
    start: date
    end: date
    value: float
    unit: str
    severity: str
    label: str

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def as_row(self) -> dict:
        return {
            "type": self.type,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "days": self.days,
            "value": round(self.value, 3),
            "unit": self.unit,
            "severity": self.severity,
            "label": self.label,
        }


def _spells(frame: pd.DataFrame, flag_column: str) -> list[tuple[date, date, int]]:
    spells: list[tuple[date, date, int]] = []
    start: date | None = None
    end: date | None = None
    count = 0
    for row in frame.itertuples(index=False):
        if bool(getattr(row, flag_column)):
            if start is None:
                start = row.date
            end = row.date
            count += 1
        elif start is not None:
            spells.append((start, end, count))
            start = end = None
            count = 0
    if start is not None:
        spells.append((start, end, count))
    return spells


def detect_weather_events(frame: pd.DataFrame, params: dict) -> list[Event]:
    heavy_rain_mm = params["heavy_rain_mm"]
    hot_day_c = params["hot_day_c"]
    frost_c = params["frost_c"]

    working = frame.copy()
    working["date"] = pd.to_datetime(working["date"]).dt.date
    working["precip"] = pd.to_numeric(working["PRECTOTCORR"], errors="coerce")
    working["tmax"] = pd.to_numeric(working["T2M_MAX"], errors="coerce")
    working["tmin"] = pd.to_numeric(working["T2M_MIN"], errors="coerce")

    events: list[Event] = []

    for row in working[working["precip"] >= heavy_rain_mm].itertuples(index=False):
        severity = "high" if row.precip >= 40 else "moderate"
        events.append(
            Event(
                "heavy_rain",
                row.date,
                row.date,
                float(row.precip),
                "mm",
                severity,
                f"{row.precip:.0f} mm rain on {row.date:%b %d}",
            )
        )

    working["hot"] = working["tmax"] >= hot_day_c
    for start, end, count in _spells(working, "hot"):
        if count < 2:
            continue
        peak = float(working.loc[working["date"].between(start, end), "tmax"].max())
        events.append(
            Event(
                "hot_spell",
                start,
                end,
                peak,
                "°C",
                "high" if peak >= 38 else "moderate",
                f"{count}-day heat spell from {start:%b %d}, peak {_fmt_temp(peak)} °C",
            )
        )

    hottest = working.loc[working["tmax"].idxmax()]
    events.append(
        Event(
            "hottest_day",
            hottest["date"],
            hottest["date"],
            float(hottest["tmax"]),
            "°C",
            "high" if float(hottest["tmax"]) >= 38 else "moderate",
            f"hottest day {hottest['date']:%b %d} at {_fmt_temp(hottest['tmax'])} °C",
        )
    )

    spring = working[
        (working["tmin"] <= frost_c) & (working["date"] < date(working["date"].iloc[0].year, 5, 15))
    ]
    if not spring.empty:
        row = spring.iloc[-1]
        events.append(
            Event(
                "last_spring_frost",
                row["date"],
                row["date"],
                float(row["tmin"]),
                "°C",
                "info",
                f"last spring frost {row['date']:%b %d} ({_fmt_temp(row['tmin'])} °C)",
            )
        )

    autumn = working[
        (working["tmin"] <= frost_c) & (working["date"] > date(working["date"].iloc[0].year, 9, 1))
    ]
    if not autumn.empty:
        row = autumn.iloc[0]
        events.append(
            Event(
                "first_fall_frost",
                row["date"],
                row["date"],
                float(row["tmin"]),
                "°C",
                "info",
                f"first fall frost {row['date']:%b %d} ({_fmt_temp(row['tmin'])} °C)",
            )
        )

    # Dry spells are only meaningful inside the growing season; a 34-day
    # October-November dry-down would otherwise dominate the caption.
    growing = working[
        (working["date"] >= date(working["date"].iloc[0].year, 5, 1))
        & (working["date"] <= date(working["date"].iloc[0].year, 9, 30))
    ].copy()
    growing["dry"] = growing["precip"] < params["dry_spell_mm"]
    for start, end, count in _spells(growing, "dry"):
        if count < params["dry_spell_days"]:
            continue
        events.append(
            Event(
                "dry_spell",
                start,
                end,
                float(count),
                "days",
                "high" if count >= 21 else "moderate",
                f"{count}-day dry spell from {start:%b %d} to {end:%b %d}",
            )
        )

    return events


def detect_ndvi_events(scenes: list[dict], params: dict) -> list[Event]:
    if not scenes:
        return []

    events: list[Event] = []
    peak = max(scenes, key=lambda scene: scene["mean"])
    events.append(
        Event(
            "ndvi_peak",
            peak["date"],
            peak["date"],
            float(peak["mean"]),
            "NDVI",
            "info",
            f"NDVI peak {peak['mean']:.2f} on {peak['date']:%b %d}",
        )
    )

    greenup: tuple[float, dict, dict] | None = None
    decline: tuple[float, dict, dict] | None = None
    for previous, current in zip(scenes, scenes[1:]):
        span = max((current["date"] - previous["date"]).days, 1)
        rate = (current["mean"] - previous["mean"]) / span
        if rate > 0 and (greenup is None or rate > greenup[0]):
            greenup = (rate, previous, current)
        if rate < 0 and (decline is None or rate < decline[0]):
            decline = (rate, previous, current)

    if greenup is not None:
        rate, previous, current = greenup
        delta = current["mean"] - previous["mean"]
        if delta >= params["greenup_delta"]:
            events.append(
                Event(
                    "ndvi_greenup",
                    current["date"],
                    current["date"],
                    float(delta),
                    "NDVI",
                    "info",
                    f"rapid green-up {previous['mean']:.2f} to {current['mean']:.2f} "
                    f"by {current['date']:%b %d}",
                )
            )

    if decline is not None:
        rate, previous, current = decline
        delta = current["mean"] - previous["mean"]
        if delta <= -params["decline_delta"]:
            events.append(
                Event(
                    "ndvi_decline",
                    current["date"],
                    current["date"],
                    float(delta),
                    "NDVI",
                    "info",
                    f"NDVI fell {previous['mean']:.2f} to {current['mean']:.2f} "
                    f"by {current['date']:%b %d}",
                )
            )

    for before, current, after in zip(scenes, scenes[1:], scenes[2:]):
        floor = min(before["mean"], after["mean"])
        if current["mean"] <= floor - params["dip_delta"]:
            events.append(
                Event(
                    "ndvi_dip",
                    current["date"],
                    current["date"],
                    float(current["mean"]),
                    "NDVI",
                    "info",
                    f"NDVI dip to {current['mean']:.2f} on {current['date']:%b %d}",
                )
            )

    return events


def build_caption(
    year: int,
    crop_name: str,
    metrics: dict,
    may_sep: dict,
    scenes: list[dict],
    events: list[Event],
) -> str:
    """Three to five sentences built only from measured values."""

    sentences: list[str] = []

    heavy = [event for event in events if event.type == "heavy_rain"]
    if heavy:
        heaviest = max(heavy, key=lambda event: event.value)
        sentences.append(
            f"{metrics['precip_mm']:.0f} mm fell from Mar 1 to Nov 30, "
            f"including {len(heavy)} days of 25 mm or more, the heaviest "
            f"{heaviest.value:.0f} mm on {heaviest.start:%b %d}."
        )
    else:
        sentences.append(
            f"{metrics['precip_mm']:.0f} mm fell from Mar 1 to Nov 30; "
            "no day reached 25 mm."
        )

    if metrics["hot_days"]:
        sentences.append(
            f"{metrics['hot_days']} days reached 32 °C or more, peaking at "
            f"{metrics['tmax_max_c']:.1f} °C on {date.fromisoformat(metrics['tmax_max_date']):%b %d}."
        )

    dry = sorted(
        (event for event in events if event.type == "dry_spell"),
        key=lambda event: event.value,
        reverse=True,
    )
    if dry:
        longest = dry[0]
        sentences.append(
            f"The longest dry spell ran {int(longest.value)} days, "
            f"{longest.start:%b %d} to {longest.end:%b %d}."
        )

    if scenes:
        peak = max(scenes, key=lambda scene: scene["mean"])
        last = scenes[-1]
        sentences.append(
            f"NDVI peaked at {peak['mean']:.2f} on {peak['date']:%b %d} and "
            f"was {last['mean']:.2f} at the last scene on {last['date']:%b %d}."
        )

    caption = " ".join(sentences[:4])
    # Keep a number and its unit on one line.
    return caption.replace(" °C", "\u00A0°C")
