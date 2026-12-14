"""QA gates for one field-year storyline.

Critical failures abort the run; warnings are recorded in the manifest. The
gates are deliberately about the inputs and the derived panel data, not about
whether the season is interesting.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .load import FieldContext, compute_area_acres
from .weather import window_days


@dataclass
class QAResult:
    frame: pd.DataFrame
    critical: list[str]

    @property
    def status(self) -> str:
        if any(row["status"] == "FAIL" for row in self.frame.to_dict("records")):
            return "FAIL"
        if any(row["status"] == "WARN" for row in self.frame.to_dict("records")):
            return "WARN"
        return "PASS"


def run_qa(
    context: FieldContext,
    *,
    year: int,
    weather: pd.DataFrame,
    scenes: list[dict],
    skipped: list[dict],
    crop: dict,
    metrics: dict,
    cumulative: pd.DataFrame,
) -> QAResult:
    rows: list[dict] = []
    critical: list[str] = []

    def add(check: str, status: str, detail: str) -> None:
        rows.append({"check": check, "status": status, "detail": detail})
        if status == "FAIL":
            critical.append(f"{check}: {detail}")

    computed = compute_area_acres(context.geometry)
    delta = abs(computed - context.area_acres)
    add(
        "boundary area cross-check",
        "PASS" if delta <= 1.0 else "FAIL",
        f"stored {context.area_acres:.1f} ac vs computed {computed:.1f} ac (delta {delta:.2f} ac)",
    )

    expected_days = window_days(year)
    observed_days = int(pd.Series(weather["date"]).nunique())
    add(
        "weather window completeness",
        "PASS" if observed_days == expected_days else "FAIL",
        f"{observed_days}/{expected_days} days in {year}-03-01..{year}-11-30",
    )

    add(
        "NDVI scene count",
        "PASS" if len(scenes) >= 7 else ("WARN" if len(scenes) >= 5 else "FAIL"),
        f"{len(scenes)} usable scenes, {len(skipped)} skipped",
    )

    if scenes:
        worst = min(scene["coverage"] for scene in scenes)
        add(
            "NDVI polygon coverage",
            "PASS" if worst >= 0.6 else "WARN",
            f"minimum usable-pixel share {worst:.1%} of the field polygon",
        )
        scenes_outside = [
            scene for scene in scenes if not (date_in_window(scene["date"], year))
        ]
        add(
            "NDVI scene dates inside window",
            "PASS" if not scenes_outside else "WARN",
            f"{len(scenes_outside)} scene(s) outside Mar 1-Nov 30",
        )

    add(
        "crop purity",
        "PASS" if crop["purity_pct"] >= 50 else "WARN",
        f"{crop['name']} {crop['purity_pct']:.1f}% of field pixels ({crop['source']})",
    )

    if not cumulative.empty:
        monotonic = bool((cumulative["gdd_cum"].diff().dropna() >= 0).all())
        add(
            "cumulative GDD monotonic",
            "PASS" if monotonic else "FAIL",
            f"{len(cumulative)} days, total {cumulative['gdd_cum'].iloc[-1]:,.0f} GDD",
        )

    if scenes:
        methods = sorted({scene.get("method", "") for scene in scenes})
        add(
            "NDVI computation",
            "PASS",
            "; ".join(method for method in methods if method),
        )

    add(
        "hot-day count",
        "PASS",
        f"{metrics['hot_days']} days with Tmax >= 32 C",
    )

    return QAResult(pd.DataFrame(rows), critical)


def date_in_window(day, year: int) -> bool:
    return day.year == year and 3 <= day.month and (day.month, day.day) <= (11, 30)
