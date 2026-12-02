"""Command-line entry point for the field-level EDA subskill.

Run from the installed runtime source copy::

    cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"
    "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
        -m scripts.eda.field_level --all
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import pandas as pd

from scripts.lib.paths import DATA_ROOT

from .boundaries import compute_geometry_metrics, geometry_summary
from .cropland import (
    crop_share,
    dominant_crop_table,
    grouped_crop_share,
    rotation_summary,
    rotation_table,
)
from .load import (
    DataContractError,
    cdl_years_from_args,
    discover_farms,
    load_boundaries,
    load_cdl,
    load_counties,
    load_states,
    load_weather,
    output_root_default,
)
from .map_overview import plot_overview_map
from .outputs import (
    write_csv,
    write_manifest,
    write_markdown_table,
    write_readme,
)
from .plots import (
    plot_acreage,
    plot_compactness,
    plot_crop_heatmap,
    plot_crop_share,
    plot_diversity,
    plot_selected_field_precip,
    plot_weather_by_grower,
)
from .qa import run_qa
from .stats import (
    holm_adjust,
    kruskal_test,
    pairwise_mannwhitney,
    spearman_test,
)
from .weather import (
    field_mean_sensitivity,
    seasonal_weather,
    weather_by_year,
    weather_summary,
)

ALL_SECTIONS = ("boundaries", "crops", "weather", "map")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build static field-level EDA artifacts across growers."
    )
    parser.add_argument(
        "--sections",
        default=",".join(ALL_SECTIONS),
        help="Comma-separated subset of boundaries,crops,weather,map (default: all).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run all sections (same as the default --sections).",
    )
    parser.add_argument(
        "--growers",
        default="",
        help="Comma-separated grower slugs; default discovers all growers.",
    )
    parser.add_argument("--cdl-start-year", type=int, default=2019)
    parser.add_argument("--cdl-end-year", type=int, default=2023)
    parser.add_argument("--weather-start-year", type=int, default=2021)
    parser.add_argument("--weather-end-year", type=int, default=2025)
    parser.add_argument(
        "--output-dir",
        default="",
        help="Output root (default: $DATA_PIPELINE_DATA_ROOT/data-pipeline/shared/eda/assignment2).",
    )
    parser.add_argument("--force", action="store_true", help="Replace an existing output folder.")
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs and print a plan only.")
    parser.add_argument("--strict", action="store_true", help="Treat QA warnings as failures.")
    return parser


def _parse_sections(raw: str) -> list[str]:
    sections = [part.strip() for part in raw.split(",") if part.strip()]
    unknown = sorted(set(sections) - set(ALL_SECTIONS))
    if unknown:
        raise SystemExit(f"unknown section(s): {', '.join(unknown)}")
    if not sections:
        raise SystemExit("at least one section is required")
    return sections


def _parse_slugs(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _finalize_tests(rows: list[dict], families: list[str]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    frame["family"] = families
    frame["p_holm"] = float("nan")
    for family, index in frame.groupby("family").groups.items():
        adjusted = holm_adjust(frame.loc[index, "p_value"].astype(float).tolist())
        frame.loc[index, "p_holm"] = adjusted
    ordered = [
        "family",
        "test",
        "metric",
        "n",
        "n_groups",
        "group_a",
        "group_b",
        "n_a",
        "n_b",
        "statistic",
        "p_value",
        "p_holm",
        "effect_size",
        "effect_size_name",
    ]
    for column in ordered:
        if column not in frame.columns:
            frame[column] = ""
    return frame[ordered]


def _build_story_checks(
    farms: list,
    geometry_summary: pd.DataFrame,
    rotation_summary: pd.DataFrame,
    weather_summary: pd.DataFrame,
    tests: pd.DataFrame,
    diversity: pd.DataFrame,
    cdl_years: list[int],
    weather_years: tuple[int, int],
) -> pd.DataFrame:
    by_state = {
        row.state: row
        for row in geometry_summary.itertuples(index=False)
        if hasattr(row, "state")
    }
    weather_state = {
        farm.state: weather_summary[weather_summary["grower_slug"] == farm.grower_slug].iloc[0]
        for farm in farms
        if not weather_summary[weather_summary["grower_slug"] == farm.grower_slug].empty
    }
    rotation_state = {
        farm.state: rotation_summary[rotation_summary["grower_slug"] == farm.grower_slug].iloc[0]
        for farm in farms
        if not rotation_summary[rotation_summary["grower_slug"] == farm.grower_slug].empty
    }
    rows: list[dict] = []

    def add(claim: str, metric: str, finding: str, verdict: str, caveat: str) -> None:
        rows.append(
            {
                "claim": claim,
                "metric": metric,
                "finding": finding,
                "verdict": verdict,
                "caveat": caveat,
            }
        )

    if {"IL", "IA", "NE"}.issubset(weather_state):
        il = weather_state["IL"]
        ia = weather_state["IA"]
        ne = weather_state["NE"]
        add(
            "Nebraska is drier than Illinois and Iowa",
            f"May-Sep precipitation, {weather_years[0]}-{weather_years[1]}",
            f"NE {ne['precip_mean_mm']:.0f} mm vs IL {il['precip_mean_mm']:.0f} mm "
            f"and IA {ia['precip_mean_mm']:.0f} mm (field-year means)",
            "supported on average",
            "Year-to-year variation is large; in 2025 NE was wetter than IL. "
            "NASA POWER grid values, not on-farm gauges.",
        )
        add(
            "Nebraska is warmer / accumulates more GDD",
            f"May-Sep GDD and mean temperature, {weather_years[0]}-{weather_years[1]}",
            f"NE {ne['gdd_mean']:.0f} GDD and {ne['tmean_mean_c']:.1f} C vs "
            f"IL {il['gdd_mean']:.0f} GDD / {il['tmean_mean_c']:.1f} C and "
            f"IA {ia['gdd_mean']:.0f} GDD / {ia['tmean_mean_c']:.1f} C",
            "supported",
            "GDD uses base 10 C and a 30 C cap over May-Sep.",
        )

    if {"IL", "IA", "NE"}.issubset(rotation_state):
        il = rotation_state["IL"]
        ia = rotation_state["IA"]
        ne = rotation_state["NE"]
        add(
            "Nebraska has more continuous corn than Illinois/Iowa",
            f"Fields whose dominant crop is Corn in all {len(cdl_years)} CDL years",
            f"NE {int(ne['continuous_corn_fields'])}/10, IL "
            f"{int(il['continuous_corn_fields'])}/10, IA "
            f"{int(ia['continuous_corn_fields'])}/10",
            "supported descriptively",
            f"{len(cdl_years)} years of 30 m CDL; dominant-class simplification. "
            "Counts are small and not a random sample.",
        )
        add(
            "Illinois and Iowa are corn-soybean rotations",
            f"Fields with both Corn and Soybeans as dominant crops in "
            f"{cdl_years[0]}-{cdl_years[-1]}",
            f"IL {int(il['corn_soy_fields'])}/10, IA {int(ia['corn_soy_fields'])}/10, "
            f"NE {int(ne['corn_soy_fields'])}/10",
            "supported descriptively",
            "Rotation is inferred from dominant CDL classes, not management records.",
        )

    if {"IL", "IA", "NE"}.issubset(by_state):
        il = by_state["IL"]
        ia = by_state["IA"]
        ne = by_state["NE"]
        add(
            "Field sizes differ by grower",
            "Mean field area (acres)",
            f"IL {il.mean_acres:.0f} ac, IA {ia.mean_acres:.0f} ac, "
            f"NE {ne.mean_acres:.0f} ac",
            "supported in this sample",
            "CSB selection used a bbox, minimum area, and maximum field count; "
            "the difference is sample-construction-sensitive and should not be "
            "read as a regional farm-size estimate.",
        )

    shape_row = tests[tests["metric"] == "polsby_popper"]
    if not shape_row.empty:
        p_value = float(shape_row.iloc[0]["p_value"])
        add(
            "Field shape/compactness differs by grower",
            "Polsby-Popper compactness",
            f"Kruskal-Wallis p = {p_value:.3f}",
            "not supported" if p_value >= 0.05 else "supported in this sample",
            "Small n (10 fields/grower); CSB polygons include non-crop slivers.",
        )

    distinct_row = tests[tests["metric"] == "area_acres vs distinct_dominant"]
    if not distinct_row.empty:
        rho = float(distinct_row.iloc[0]["effect_size"])
        p_value = float(distinct_row.iloc[0]["p_value"])
        add(
            "Field size is associated with crop diversity",
            "Spearman rho, area vs distinct dominant crops",
            f"rho = {rho:.2f}, p = {p_value:.3f}, n = {len(diversity)} fields",
            "not supported" if p_value >= 0.05 else "supported in this sample",
            "Distinct-dominant is discrete (1-2); the entropy row is the "
            "better-resolved companion.",
        )

    entropy_row = tests[tests["metric"] == "area_acres vs entropy_bits"]
    if not entropy_row.empty:
        rho = float(entropy_row.iloc[0]["effect_size"])
        p_value = float(entropy_row.iloc[0]["p_value"])
        add(
            "Field size is associated with crop-mix entropy",
            "Spearman rho, area vs Shannon entropy of pooled CDL classes",
            f"rho = {rho:.2f}, p = {p_value:.3f}, n = {len(diversity)} fields",
            "supported (exploratory)" if p_value < 0.05 else "not supported",
            "Entropy uses pooled "
            f"{cdl_years[0]}-{cdl_years[-1]} pixel counts and resolves minor "
            "classes that the discrete count discards. The association is "
            "partly a between-grower contrast (Nebraska fields are smaller "
            "and less diverse), so treat it as exploratory.",
        )

    add(
        "Illinois/Iowa fields are rain-fed",
        "Irrigation practice",
        "No irrigation layer in the dataset",
        "not testable",
        "Crop mix and rotation are consistent with rain-fed corn/soy, but "
        "rain-fed status is not observed here.",
    )
    add(
        "Center-pivot irrigation is common in the Nebraska county",
        "Irrigation practice",
        "No irrigation layer or pivot inventory in the dataset",
        "not testable",
        "York County was selected because it is a corn/soy county with common "
        "center-pivot irrigation, but these field boundaries and weather layers "
        "cannot confirm irrigation on these 10 fields.",
    )
    return pd.DataFrame(rows)


def _write_outputs(
    args: argparse.Namespace,
    sections: list[str],
    farms: list,
    boundaries: dict,
    geometry: pd.DataFrame,
    cdl: pd.DataFrame,
    weather: pd.DataFrame,
    cdl_years: list[int],
    qa: pd.DataFrame,
) -> tuple[list[Path], list[Path]]:
    output_dir = Path(args.output_dir) if args.output_dir else output_root_default()
    if output_dir.exists() and any(output_dir.iterdir()):
        if not args.force:
            raise DataContractError(
                f"output folder is not empty: {output_dir}; pass --force to replace it"
            )
        shutil.rmtree(output_dir)
    figures_dir = output_dir / "figures"
    tables_dir = output_dir / "tables"
    figures_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)

    summary = geometry_summary(geometry)
    dominant = dominant_crop_table(cdl)
    share = crop_share(cdl)
    grouped_share = grouped_crop_share(share)
    rotation = rotation_table(cdl)
    rotation_stats = rotation_summary(rotation)
    diversity = rotation.merge(
        geometry[
            [
                "grower_slug",
                "farm_slug",
                "field_id",
                "area_acres",
                "state",
                "county",
            ]
        ],
        on=["grower_slug", "farm_slug", "field_id"],
        how="left",
    )

    field_year = seasonal_weather(weather)
    weather_stats = weather_summary(field_year)
    weather_year = weather_by_year(field_year)
    weather_field_mean = field_mean_sensitivity(field_year)

    area_test = kruskal_test(geometry, "area_acres", "grower_slug")
    polsby_test = kruskal_test(geometry, "polsby_popper", "grower_slug")
    pa_test = kruskal_test(geometry, "perimeter_area_m_per_ha", "grower_slug")
    precip_test = kruskal_test(field_year, "precip_mm", "grower_slug")
    gdd_test = kruskal_test(field_year, "gdd", "grower_slug")
    tmean_test = kruskal_test(field_year, "tmean_c", "grower_slug")
    rho_distinct = spearman_test(diversity, "area_acres", "distinct_dominant")
    rho_entropy = spearman_test(diversity, "area_acres", "entropy_bits")

    test_rows = [
        area_test,
        polsby_test,
        pa_test,
        precip_test,
        gdd_test,
        tmean_test,
        rho_distinct,
        rho_entropy,
    ]
    families = [
        "geometry",
        "geometry",
        "geometry",
        "weather",
        "weather",
        "weather",
        "correlation",
        "correlation",
    ]
    tests = _finalize_tests(test_rows, families)

    posthoc_frames = []
    for result, family in zip(
        [area_test, polsby_test, pa_test, precip_test, gdd_test, tmean_test],
        ["geometry", "geometry", "geometry", "weather", "weather", "weather"],
    ):
        if not pd.isna(result["p_value"]) and result["p_value"] < 0.05:
            frame = pairwise_mannwhitney(
                geometry if family == "geometry" else field_year,
                result["metric"],
                "grower_slug",
            )
            frame["family"] = family
            frame["test"] = "mann_whitney_posthoc"
            posthoc_frames.append(frame)
    if posthoc_frames:
        posthoc = pd.concat(posthoc_frames, ignore_index=True)
        posthoc["n"] = posthoc["n_a"] + posthoc["n_b"]
        posthoc["n_groups"] = 2
        posthoc["effect_size"] = float("nan")
        posthoc["effect_size_name"] = ""
        tests = pd.concat([tests, posthoc], ignore_index=True)

    story = _build_story_checks(
        farms,
        summary,
        rotation_stats,
        weather_stats,
        tests,
        diversity,
        cdl_years,
        (args.weather_start_year, args.weather_end_year),
    )

    table_specs = [
        ("field_geometry.csv", geometry),
        ("field_geometry_summary.csv", summary),
        ("crop_field_year.csv", dominant),
        ("crop_share_by_grower.csv", share),
        ("crop_diversity.csv", diversity),
        ("rotation_summary.csv", rotation_stats),
        ("weather_field_year.csv", field_year),
        ("weather_summary.csv", weather_stats),
        ("weather_by_year.csv", weather_year),
        ("weather_field_mean_sensitivity.csv", weather_field_mean),
        ("statistical_tests.csv", tests),
        ("story_checks.csv", story),
        ("qa_checks.csv", qa),
    ]
    table_paths: list[Path] = []
    for filename, frame in table_specs:
        path = tables_dir / filename
        write_csv(frame, path)
        table_paths.append(path)
    for filename, frame in [
        ("field_geometry_summary.md", summary),
        ("weather_summary.md", weather_stats),
        ("statistical_tests.md", tests),
        ("story_checks.md", story),
    ]:
        path = tables_dir / filename
        write_markdown_table(frame, path)
        table_paths.append(path)

    figure_paths: list[Path] = []
    if "boundaries" in sections:
        path = figures_dir / "01_field_acreage_by_grower.png"
        plot_acreage(geometry, summary, area_test["p_value"], path)
        figure_paths.append(path)
        path = figures_dir / "02_field_compactness_by_grower.png"
        plot_compactness(geometry, polsby_test["p_value"], pa_test["p_value"], path)
        figure_paths.append(path)
    if "crops" in sections:
        path = figures_dir / "03_crop_rotation_heatmap.png"
        plot_crop_heatmap(dominant, geometry, path)
        figure_paths.append(path)
        path = figures_dir / "04_crop_share_by_grower.png"
        plot_crop_share(grouped_share, geometry, cdl_years, path)
        figure_paths.append(path)
        path = figures_dir / "05_crop_diversity_vs_size.png"
        plot_diversity(
            diversity,
            geometry,
            cdl_years,
            rho_distinct["effect_size"],
            rho_distinct["p_value"],
            rho_entropy["effect_size"],
            rho_entropy["p_value"],
            path,
        )
        figure_paths.append(path)
    if "weather" in sections:
        path = figures_dir / "06_selected_field_precip_by_year.png"
        plot_selected_field_precip(field_year, geometry, path)
        figure_paths.append(path)
        path = figures_dir / "07_growing_season_weather_by_grower.png"
        plot_weather_by_grower(
            field_year,
            geometry,
            {
                "precip_mm": precip_test["p_value"],
                "gdd": gdd_test["p_value"],
                "tmean_c": tmean_test["p_value"],
            },
            path,
        )
        figure_paths.append(path)
    if "map" in sections:
        states = load_states()
        counties = load_counties([farm.state_fips for farm in farms])
        path = figures_dir / "08_all_fields_by_grower_map.png"
        plot_overview_map(farms, boundaries, states, counties, path)
        figure_paths.append(path)

    command = " ".join(
        [sys.executable, "-m", "scripts.eda.field_level", *sys.argv[1:]]
    )
    output_paths = figure_paths + table_paths
    write_manifest(
        output_dir / "manifest.json",
        command,
        DATA_ROOT,
        farms,
        cdl_years,
        (args.weather_start_year, args.weather_end_year),
        qa,
        output_paths,
        [],
    )
    write_readme(
        output_dir / "README.md",
        command,
        DATA_ROOT,
        farms,
        cdl_years,
        (args.weather_start_year, args.weather_end_year),
        qa,
        figure_paths,
        table_paths,
    )
    return figure_paths, table_paths


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    sections = _parse_sections(
        ",".join(ALL_SECTIONS) if args.all else args.sections
    )
    grower_slugs = _parse_slugs(args.growers)

    try:
        farms = discover_farms(grower_slugs=grower_slugs)
        boundaries = {farm.farm_slug: load_boundaries(farm) for farm in farms}
        geometry = pd.concat(
            [
                compute_geometry_metrics(boundaries[farm.farm_slug], farm)
                for farm in farms
            ],
            ignore_index=True,
        )
        cdl_years = cdl_years_from_args(args.cdl_start_year, args.cdl_end_year)
        cdl = pd.concat(
            [load_cdl(farm, cdl_years) for farm in farms],
            ignore_index=True,
        )
        weather = pd.concat(
            [
                load_weather(farm, args.weather_start_year, args.weather_end_year)
                for farm in farms
            ],
            ignore_index=True,
        )
        qa, critical = run_qa(
            farms,
            geometry,
            cdl,
            weather,
            cdl_years,
            args.weather_start_year,
            args.weather_end_year,
        )
        if args.strict:
            critical.extend(
                qa.loc[qa["status"] != "PASS", ["check", "detail"]]
                .apply(lambda row: f"{row['check']}: {row['detail']}", axis=1)
                .tolist()
            )
    except (DataContractError, FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print("Field-level EDA input summary")
    for farm in farms:
        print(
            f"  {farm.grower_slug}/{farm.farm_slug}: {farm.field_count} fields, "
            f"{farm.state} / {farm.county}"
        )
    print(f"  geometry rows: {len(geometry)}")
    print(f"  CDL rows: {len(cdl)} ({cdl_years[0]}-{cdl_years[-1]})")
    print(f"  weather rows: {len(weather)} ({args.weather_start_year}-{args.weather_end_year})")
    print(
        f"  QA: {int((qa['status'] == 'PASS').sum())} pass, "
        f"{int((qa['status'] == 'WARN').sum())} warn, "
        f"{int((qa['status'] == 'FAIL').sum())} fail"
    )
    if critical:
        print("ERROR: input contract failed:", file=sys.stderr)
        for item in critical:
            print(f"  - {item}", file=sys.stderr)
        return 2

    if args.dry_run:
        print("Dry run: inputs validated; no outputs written.")
        return 0

    try:
        figure_paths, table_paths = _write_outputs(
            args,
            sections,
            farms,
            boundaries,
            geometry,
            cdl,
            weather,
            cdl_years,
            qa,
        )
    except DataContractError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    print(f"Wrote {len(figure_paths)} figures and {len(table_paths)} table files")
    if figure_paths:
        print(f"Figures: {figure_paths[0].parent}")
    if table_paths:
        print(f"Tables:  {table_paths[0].parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
