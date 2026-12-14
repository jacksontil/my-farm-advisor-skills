"""Artifact writers for the field-season storyline.

Committed outputs must be portable: no absolute runtime paths are written.
Source paths are stored relative to ``${DATA_PIPELINE_DATA_ROOT}/data-pipeline``.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pandas as pd

from .events import Event


def _write_json(path: Path, payload: dict) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def write_events(
    json_path: Path,
    csv_path: Path,
    *,
    context,
    year: int,
    crop: dict,
    params: dict,
    summary: dict,
    events: list[Event],
    caption: str,
    sources: dict,
) -> tuple[Path, Path]:
    payload = {
        "field_id": context.field_id,
        "year": year,
        "grower": {"slug": context.grower_slug, "name": context.grower_name},
        "farm": {"slug": context.farm_slug, "name": context.farm_name},
        "location": {"state": context.state, "county": context.county, "state_fips": context.state_fips},
        "area_acres": round(context.area_acres, 1),
        "crop": crop,
        "window": {
            "start": f"{year}-03-01",
            "end": f"{year}-11-30",
            "days": summary["days"],
            "reconciliation_window": {"start": f"{year}-05-01", "end": f"{year}-09-30"},
        },
        "params": params,
        "summary": summary,
        "events": [event.as_row() for event in events],
        "caption": caption,
        "sources": sources,
    }
    _write_json(json_path, payload)

    csv_path = Path(csv_path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    rows = [event.as_row() for event in events]
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["type", "start", "end", "days", "value", "unit", "severity", "label"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)
    return json_path, csv_path


def write_manifest(path: Path, payload: dict) -> Path:
    return _write_json(path, payload)


def write_readme(path: Path, entries: list[dict], field: dict) -> Path:
    lines = [
        "# Assignment 3 - field-season storylines",
        "",
        f"Field: `{field['field_id']}` ({field['location']}, {field['area_acres']:,.1f} ac).",
        "One dashboard per field-year, Mar 1 - Nov 30, with Sentinel-2 NDVI,",
        "daily precipitation, temperature extremes, and cumulative GDD.",
        "",
        "| Year | Crop | CDL purity | NDVI scenes | Dashboard | Events |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for entry in entries:
        lines.append(
            f"| {entry['year']} | {entry['crop']} | {entry['purity']:.1f}% | "
            f"{entry['scenes']} | [`{entry['png']}`]({entry['png']}) | "
            f"[`json`]({entry['events_json']}) · [`csv`]({entry['events_csv']}) |"
        )
    lines += [
        "",
        "The events JSON records the thresholds used for each callout. NDVI is",
        "masked to the field polygon; the stored raster itself is a buffered clip.",
        "",
    ]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def events_frame(events: list[Event]) -> pd.DataFrame:
    return pd.DataFrame([event.as_row() for event in events])
