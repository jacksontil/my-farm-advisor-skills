"""Command-line entry point for the field-season storyline subskill.

Run from the installed runtime source copy::

    cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
        -m scripts.eda.field_season_storyline --field-id ia-csb-3 --years 2021-2025
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from scripts.lib.paths import DATA_ROOT

from . import __version__
from .events import DEFAULTS, Event, build_caption, detect_ndvi_events, detect_weather_events
from .load import (
    DataContractError,
    discover_field,
    load_weather,
    crop_for_year,
    ndvi_for_year,
)
from .outputs import write_events, write_manifest, write_readme
from .qa import QAResult, run_qa
from .render import render_dashboard
from .weather import (
    GDD_BASE_C,
    GDD_CAP_C,
    cumulative_gdd,
    season_frame,
    window_metrics,
    MAY_SEP_END,
    MAY_SEP_START,
    WINDOW_END,
    WINDOW_START,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build one field-season dashboard per field-year."
    )
    parser.add_argument("--field-id", required=True, help="Field id, e.g. ia-csb-3")
    parser.add_argument(
        "--years",
        default="2021-2025",
        help="Year range or comma list, e.g. 2021-2025 or 2023,2025 (default: 2021-2025).",
    )
    parser.add_argument(
        "--base-temp-f",
        type=float,
        default=50.0,
        help="GDD base temperature in Fahrenheit (default: 50, corn/soy).",
    )
    parser.add_argument(
        "--cap-temp-f",
        type=float,
        default=86.0,
        help="GDD upper cap in Fahrenheit (default: 86).",
    )
    parser.add_argument("--hot-day-c", type=float, default=32.0)
    parser.add_argument("--heavy-rain-mm", type=float, default=DEFAULTS["heavy_rain_mm"])
    parser.add_argument("--frost-c", type=float, default=DEFAULTS["frost_c"])
    parser.add_argument("--dry-spell-days", type=int, default=DEFAULTS["dry_spell_days"])
    parser.add_argument("--dry-spell-mm", type=float, default=DEFAULTS["dry_spell_mm"])
    parser.add_argument(
        "--output-dir",
        default="",
        help="Output root (default: $DATA_PIPELINE_DATA_ROOT/data-pipeline/shared/eda/assignment3/<field>).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs only.")
    return parser


def _parse_years(raw: str) -> list[int]:
    raw = raw.strip()
    if "-" in raw:
        start, end = raw.split("-", 1)
        first, last = int(start), int(end)
        if last < first:
            raise SystemExit(f"invalid year range: {raw}")
        return list(range(first, last + 1))
    years = sorted({int(part) for part in raw.split(",") if part.strip()})
    if not years:
        raise SystemExit("at least one year is required")
    return years


def _f_to_c(value: float) -> float:
    return (value - 32.0) * 5.0 / 9.0


def _relative(path: Path, root: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(root.resolve()))
    except ValueError:
        return Path(path).name


def _collect_year(context, weather, year: int, params: dict, base_c: float, cap_c: float):
    window = season_frame(weather, year, WINDOW_START, WINDOW_END)
    if window.empty:
        raise DataContractError(f"no weather rows for {context.field_id} in {year}")

    may_sep = season_frame(weather, year, MAY_SEP_START, MAY_SEP_END)
    metrics = window_metrics(
        window,
        base_c,
        cap_c,
        params["heavy_rain_mm"],
        params["hot_day_c"],
        params["frost_c"],
    )
    reconciliation = window_metrics(
        may_sep,
        base_c,
        cap_c,
        params["heavy_rain_mm"],
        params["hot_day_c"],
        params["frost_c"],
    )
    cumulative = cumulative_gdd(weather, year, base_c, cap_c)
    crop = crop_for_year(context, year)
    scenes, skipped = ndvi_for_year(context, year)

    events: list[Event] = detect_weather_events(window, params)
    events += detect_ndvi_events(scenes, params)
    caption = build_caption(year, crop["name"], metrics, reconciliation, scenes, events)

    qa = run_qa(
        context,
        year=year,
        weather=window,
        scenes=scenes,
        skipped=skipped,
        crop=crop,
        metrics=metrics,
        cumulative=cumulative,
    )

    summary = {
        "days": metrics["days"],
        "precip_mm": int(round(metrics["precip_mm"])),
        "gdd": int(round(metrics["gdd"])),
        "gdd_may_sep": int(round(reconciliation["gdd"])),
        "precip_may_sep_mm": int(round(reconciliation["precip_mm"])),
        "tmean_c": round(metrics["tmean_c"], 1),
        "tmax_max_c": round(metrics["tmax_max_c"], 1),
        "tmax_max_date": metrics["tmax_max_date"],
        "tmin_min_c": 0.0 if abs(metrics["tmin_min_c"]) < 0.05 else round(metrics["tmin_min_c"], 1),
        "tmin_min_date": metrics["tmin_min_date"],
        "hot_days": metrics["hot_days"],
        "frost_days": metrics["frost_days"],
        "heavy_rain_days": metrics["heavy_rain_days"],
        "ndvi_scenes": len(scenes),
        "ndvi_peak": round(max(scene["mean"] for scene in scenes), 3) if scenes else None,
        "ndvi_peak_date": max(scenes, key=lambda scene: scene["mean"])["date"].isoformat()
        if scenes
        else None,
    }

    return {
        "year": year,
        "window": window,
        "metrics": metrics,
        "reconciliation": reconciliation,
        "cumulative": cumulative,
        "crop": crop,
        "scenes": scenes,
        "skipped": skipped,
        "events": events,
        "caption": caption,
        "qa": qa,
        "summary": summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    years = _parse_years(args.years)
    base_c = _f_to_c(args.base_temp_f)
    cap_c = _f_to_c(args.cap_temp_f)

    output_dir = (
        Path(args.output_dir)
        if args.output_dir
        else Path(DATA_ROOT) / "shared" / "eda" / "assignment3" / args.field_id
    )

    try:
        context = discover_field(args.field_id)
        weather = load_weather(context)
    except (DataContractError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print("Field-season storyline")
    print(f"  field:    {context.field_id} ({context.grower_slug}/{context.farm_slug})")
    print(f"  location: {context.label}, {context.area_acres:,.1f} ac")
    print(f"  years:    {', '.join(str(year) for year in years)}")
    print(f"  GDD:      base {base_c:.1f} C / cap {cap_c:.1f} C")

    params = {
        "gdd_base_c": round(base_c, 2),
        "gdd_cap_c": round(cap_c, 2),
        "gdd_base_f": args.base_temp_f,
        "gdd_cap_f": args.cap_temp_f,
        "heavy_rain_mm": args.heavy_rain_mm,
        "hot_day_c": args.hot_day_c,
        "frost_c": args.frost_c,
        "dry_spell_days": args.dry_spell_days,
        "dry_spell_mm": args.dry_spell_mm,
        "greenup_delta": DEFAULTS["greenup_delta"],
        "decline_delta": DEFAULTS["decline_delta"],
        "dip_delta": DEFAULTS["dip_delta"],
    }

    collected = []
    for year in years:
        try:
            collected.append(_collect_year(context, weather, year, params, base_c, cap_c))
        except (DataContractError, FileNotFoundError, ValueError) as exc:
            print(f"ERROR ({year}): {exc}", file=sys.stderr)
            return 2

        record = collected[-1]
        print(
            f"  {year}: {record['crop']['name']:<12} {record['crop']['purity_pct']:5.1f}%  "
            f"NDVI {len(record['scenes']):2d} scenes  "
            f"precip {record['summary']['precip_mm']:6d} mm  "
            f"GDD {record['summary']['gdd']:5.0f}  "
            f"QA {record['qa'].status}"
        )
        if record["qa"].critical:
            for item in record["qa"].critical:
                print(f"    FAIL {item}", file=sys.stderr)

    failed = [record for record in collected if record["qa"].critical]
    if failed:
        print("ERROR: QA failed; no outputs written.", file=sys.stderr)
        return 2

    if args.dry_run:
        print("Dry run: inputs validated; no outputs written.")
        return 0

    output_dir.mkdir(parents=True, exist_ok=True)
    figure_dir = output_dir
    events_dir = output_dir / "events"
    entries: list[dict] = []
    manifest_years: list[dict] = []

    for record in collected:
        year = record["year"]
        png_name = f"{context.field_id}_{year}_season.png"
        png_path = figure_dir / png_name
        render_dashboard(
            png_path,
            year=year,
            field_id=context.field_id,
            location=context.label,
            area_acres=context.area_acres,
            crop=record["crop"],
            window=record["window"],
            cumulative=record["cumulative"],
            scenes=record["scenes"],
            metrics=record["metrics"],
            may_sep=record["reconciliation"],
            events=record["events"],
            caption=record["caption"],
            base_c=base_c,
            cap_c=cap_c,
            heavy_rain_mm=args.heavy_rain_mm,
            hot_day_c=args.hot_day_c,
        )

        json_name = f"{context.field_id}_{year}_events.json"
        csv_name = f"{context.field_id}_{year}_events.csv"
        sources = {
            "boundary": _relative(context.boundary_path, Path(DATA_ROOT)),
            "weather": _relative(context.weather_path, Path(DATA_ROOT)),
            "ndvi_dir": _relative(context.field_dir / "satellite" / "sentinel" / str(year), Path(DATA_ROOT)),
            "crop": record["crop"]["source"],
        }
        json_path, csv_path = write_events(
            events_dir / json_name,
            events_dir / csv_name,
            context=context,
            year=year,
            crop=record["crop"],
            params=params,
            summary=record["summary"],
            events=record["events"],
            caption=record["caption"],
            sources=sources,
        )

        entries.append(
            {
                "year": year,
                "crop": record["crop"]["name"],
                "purity": record["crop"]["purity_pct"],
                "scenes": len(record["scenes"]),
                "png": png_name,
                "events_json": f"events/{json_name}",
                "events_csv": f"events/{csv_name}",
            }
        )
        manifest_years.append(
            {
                "year": year,
                "crop": record["crop"],
                "summary": record["summary"],
                "qa": record["qa"].frame.to_dict("records"),
                "outputs": {
                    "png": png_name,
                    "events_json": f"events/{json_name}",
                    "events_csv": f"events/{csv_name}",
                },
            }
        )
        print(f"  wrote {png_path}")

    manifest = {
        "skill": "field-season-storyline",
        "version": __version__,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "command": (
            "python -m scripts.eda.field_season_storyline "
            + " ".join(sys.argv[1:] if argv is None else argv)
        ).replace(str(output_dir), "${OUTPUT_DIR}"),
        "data_root": "${DATA_PIPELINE_DATA_ROOT}/data-pipeline",
        "field": {
            "field_id": context.field_id,
            "grower_slug": context.grower_slug,
            "farm_slug": context.farm_slug,
            "state": context.state,
            "state_fips": context.state_fips,
            "county": context.county,
            "area_acres": round(context.area_acres, 1),
            "location": context.label,
        },
        "params": params,
        "years": sorted(manifest_years, key=lambda item: item["year"]),
    }
    write_manifest(output_dir / "manifest.json", manifest)
    write_readme(
        output_dir / "README.md",
        entries,
        {
            "field_id": context.field_id,
            "location": context.label,
            "area_acres": context.area_acres,
        },
    )

    print(f"Wrote {len(entries)} dashboards to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
