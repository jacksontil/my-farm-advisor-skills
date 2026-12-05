---
name: eda-field-level
description: Cross-grower field-level EDA for boundaries, CDL rotation, growing-season weather, and static farm maps. Produces PNG figures, CSV tables, and manifest metadata; leaves narrative reporting to the report skill.
version: 0.1.0
author: Boreal Bytes
tags: [eda, field-boundaries, cdl, crop-rotation, weather, maps, statistics]
---

# Workflow: eda-field-level

## What this is

A document-routed EDA subskill under `my-farm-advisor/eda/`. It compares the
Illinois, Iowa, and Nebraska demo growers at field level and produces **static**
analysis artifacts only:

- PNG figures for boundaries, crop rotation, crop share, diversity, weather,
  and one farm-overview map;
- CSV tables (plus Markdown companions for summary tables);
- `manifest.json` and an output index.

It does **not** write a narrative report, HTML dashboard, poster, or interactive
map. The later report skill consumes these files.

## When to use

Use this workflow when the question is:

- Do field size or shape differ across growers?
- Do CDL crop classes show different rotation patterns by grower?
- Does field size correlate with crop diversity?
- Do growing-season precipitation, GDD, or temperature differ by grower?
- What do all 30 fields look like on one static map?

Do **not** use it for soil analysis, imagery/NDVI, terrain, or a single-field
map. Route those to `soil/`, `imagery/`, `terrain/`, or the field-map frame
contract respectively.

## Inputs

The runtime tree must already contain, for each grower/farm:

```text
growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
growers/<grower>/farms/<farm>/derived/tables/<prefix>_<year>_cdl.csv
growers/<grower>/farms/<farm>/derived/tables/<prefix>_weather_<start>_<end>.csv
```

Shared geoadmin states/counties are needed only for the map section. The
complete path, schema, unit, and QA contract is in
[`references/data-contract.md`](references/data-contract.md).

## Quick start

Run from the installed runtime source copy, not the repository checkout:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  -m scripts.eda.field_level --all
```

Useful controls:

```bash
# Validate inputs without writing anything
... -m scripts.eda.field_level --dry-run

# One section at a time
... -m scripts.eda.field_level --sections boundaries,crops
... -m scripts.eda.field_level --sections weather,map

# Explicit growers / years / output root
... -m scripts.eda.field_level \
  --growers il-grower,ia-grower,ne-grower \
  --cdl-start-year 2019 --cdl-end-year 2023 \
  --weather-start-year 2021 --weather-end-year 2025 \
  --output-dir "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/eda/assignment2" \
  --force
```

Default output root:
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/eda/assignment2/`.

The command exits nonzero on a critical input-contract failure. `--strict`
also treats QA warnings as failures.

## Outputs

```text
shared/eda/assignment2/
  figures/
    01_field_acreage_by_grower.png
    02_field_compactness_by_grower.png
    03_crop_rotation_heatmap.png
    04_crop_share_by_grower.png
    05_crop_diversity_vs_size.png
    06_selected_field_precip_by_year.png
    07_growing_season_weather_by_grower.png
    08_all_fields_by_grower_map.png
  tables/
    field_geometry.csv
    field_geometry_summary.csv (+ .md)
    crop_field_year.csv
    crop_share_by_grower.csv
    crop_diversity.csv
    rotation_summary.csv
    weather_field_year.csv
    weather_summary.csv (+ .md)
    weather_by_year.csv
    weather_field_mean_sensitivity.csv
    statistical_tests.csv (+ .md)
    story_checks.csv (+ .md)
    qa_checks.csv
  manifest.json
  README.md          # output index only; not the narrative report
```

## Method summary

- **Area / shape:** project each field to its local UTM zone; report area in
  acres and hectares. Compactness is Polsby–Popper (`4πA/P²`) as the primary
  metric. Perimeter/area is shown as a familiar but size-dependent secondary
  metric.
- **CDL:** dominant class per field-year, rotation sequence, pixel-weighted
  crop share, distinct dominant classes, and Shannon entropy. Heatmap cells
  show the dominant class share so mixed pixels are visible.
- **Weather:** May 1–Sep 30. Precipitation is the daily sum; GDD uses base
  10 °C and a 30 °C cap; temperature is the daily mean. The selected-field
  time series uses the median-acreage field per grower, not a hand-picked one.
- **Statistics:** Kruskal–Wallis for three-group comparisons, Spearman for
  area–diversity, Holm adjustment within test families, and pairwise
  Mann–Whitney U as exploratory post-hoc checks. Effect sizes are reported.

Formulas, units, and caveats: [`references/methods.md`](references/methods.md).

## Story checks

`story_checks.csv` records claim / metric / finding / verdict / caveat for the
assignment story. Expect these outcomes on the current demo data:

- Nebraska is drier and warmer on average: supported, with large year-to-year
  variation.
- Nebraska has more continuous corn: supported descriptively.
- Illinois/Iowa are mostly corn–soy rotations: supported descriptively.
- Field size differs: supported in this sample, but the CSB selection rule
  makes it a sampling statement, not a regional farm-size estimate.
- Field shape differs: not supported.
- Field size vs crop diversity: no relationship with the discrete
  distinct-crop count, but a modest positive association with crop-mix
  entropy (exploratory). Report both, not one.
- Center-pivot irrigation and rain-fed status: **not testable** from these
  layers.

Do not turn “not testable” into “supported” in a later report.

## Figure quality gate

Every figure must pass the repository five-point vision review before it is
used in a README, gallery, or report: no empty panels, honest map frames
(local metre/km axes, north arrow, viewport margin), correct categorical
colors, legible labels, and numbers consistent with the tables. If a figure is
committed to a gallery, record the verdict in the commit message. Runtime
figures are not committed.

## Routing

- Parent EDA router: [`../INDEX.md`](../INDEX.md)
- Explore first: [`../eda-explore/GUIDE.md`](../eda-explore/GUIDE.md)
- Group comparisons: [`../eda-compare/GUIDE.md`](../eda-compare/GUIDE.md)
- Correlations: [`../eda-correlate/GUIDE.md`](../eda-correlate/GUIDE.md)
- Time series: [`../eda-time-series/GUIDE.md`](../eda-time-series/GUIDE.md)
- Chart conventions: [`../eda-visualize/GUIDE.md`](../eda-visualize/GUIDE.md)
- Field-map frame: [`../../data-pipeline/references/field-map-frame.md`](../../data-pipeline/references/field-map-frame.md)
