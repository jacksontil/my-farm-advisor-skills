"""Command line entry point for the grower dashboard.

    python -m scripts.eda.grower_dashboard --grower ia-grower

Writes one self-contained HTML dashboard plus a manifest and a tidy year
summary to the runtime tree. Nothing is written inside the repository.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from scripts.eda.grower_dashboard.dashboard import YEARS, build_payload
from scripts.eda.grower_dashboard.load import discover_grower
from scripts.eda.grower_dashboard.qa import check_payload
from scripts.eda.grower_dashboard.render import write_dashboard
from scripts.lib.paths import DATA_ROOT, runtime_relative


def _parse_years(raw: str) -> list[int]:
    years: list[int] = []
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start, end = chunk.split("-", 1)
            years.extend(range(int(start), int(end) + 1))
        else:
            years.append(int(chunk))
    return sorted(set(years))


def _client_url(path: Path) -> str:
    """A browser-friendly location, never an absolute filesystem path."""

    try:
        return runtime_relative(path)
    except ValueError:
        return path.name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grower", required=True, help="grower slug, e.g. ia-grower")
    parser.add_argument(
        "--years",
        default="2021-2025",
        help="comma list or range, default 2021-2025",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="default: $DATA_PIPELINE_DATA_ROOT/data-pipeline/shared/eda/grower-dashboard/<grower>",
    )
    args = parser.parse_args(argv)

    years = _parse_years(args.years)
    unknown = [year for year in years if year not in YEARS]
    if unknown:
        print(f"ERROR: unsupported years {unknown}; supported: {list(YEARS)}", file=sys.stderr)
        return 2

    grower = discover_grower(args.grower)
    payload = build_payload(grower, tuple(years))
    qa = check_payload(payload)
    if qa["status"] != "pass":
        for item in qa["checks"]:
            if item["status"] == "fail":
                print(f"FAIL  {item['check']}: {item['detail']}", file=sys.stderr)
        return 1

    output_dir = (
        Path(args.output_dir)
        if args.output_dir
        else Path(DATA_ROOT) / "shared" / "eda" / "grower-dashboard" / args.grower
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{args.grower}_dashboard"
    html_path = output_dir / f"{stem}.html"
    title = f"{args.grower} - field health, soil, and season weather"
    write_dashboard(payload, html_path, title)

    summary_path = output_dir / f"{stem}_fields.csv"
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            [
                "year", "field_id", "crop", "acres", "peak_ndvi", "peak_date",
                "soil_score", "soil_band", "risk", "dominant_driver", "rain_mm", "gdd_total",
            ]
        )
        for year in years:
            block = payload["years"][str(year)]
            risk_by_field = {row["field_id"]: row for row in block["risk_table"]}
            for field in block["field_summary"]:
                risk = risk_by_field.get(field["field_id"], {})
                field_weather = block["field_weather"].get(field["field_id"], {})
                writer.writerow(
                    [
                        year,
                        field["field_id"],
                        field["crop"],
                        round(field["acres"], 1),
                        field["peak_ndvi"],
                        field["peak_date"],
                        field["soil_score"],
                        field["soil_band"],
                        risk.get("risk"),
                        risk.get("dominant_driver"),
                        field_weather.get("rain_mm"),
                        field_weather.get("gdd_total"),
                    ]
                )

    manifest = {
        "dataset_name": "grower_dashboard",
        "grower": args.grower,
        "farm": grower.farm_slug,
        "years": years,
        "field_count": len(grower.fields),
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "html": _client_url(html_path),
        "summary_csv": _client_url(summary_path),
        "command": "python -m scripts.eda.grower_dashboard --grower "
        + args.grower
        + " --years "
        + ",".join(str(year) for year in years),
        "qa": qa,
    }
    (output_dir / f"{stem}_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )

    print(f"{args.grower}: {len(grower.fields)} fields, {grower.total_acres} ac")
    for year in years:
        kpis = payload["years"][str(year)]["kpis"]
        print(
            f"  {year}: NDVI {kpis['avg_ndvi']} ({kpis['ndvi_n']} fields) | "
            f"rain {kpis['avg_rain_mm']} mm | soil {kpis['avg_soil']} ({kpis['soil_n']} fields) | "
            f"GDD {kpis['gdd_total']}"
        )
    for item in qa["warnings"]:
        print(f"  WARN  {item['check']}: {item['detail']}")
    print(f"Wrote {html_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
