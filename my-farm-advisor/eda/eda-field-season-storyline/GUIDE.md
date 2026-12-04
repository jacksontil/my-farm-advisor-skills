---
name: field-season-storyline
description: Build one static four-panel dashboard per field-year from Sentinel-2 NDVI, daily NASA POWER weather, and the USDA CDL crop. Use when a single field's season needs a compact visual storyline with automatic annotations and an events JSON/CSV.
version: 0.1.0
author: Boreal Bytes
tags: [eda, field, sentinel-2, ndvi, weather, gdd, cdl, time-series, dashboard]
---

# Workflow: field-season-storyline

## What this is

A document-routed subskill under `my-farm-advisor/eda/`. For **one field**, it
renders one dashboard image per field-year with four stacked panels on a shared
Mar 1 - Nov 30 date axis:

- **A** Sentinel-2 NDVI scene means with the P10-P90 field spread;
- **B** daily precipitation, with heavy-rain callouts;
- **C** daily Tmax/Tmin, with hot-day and frost shading;
- **D** cumulative GDD, with both the Mar-Nov total and the May-Sep total.

Each image ships with a short automatic caption and an events JSON/CSV. There
is no HTML report, no interactive layer, and no soil or imagery beyond NDVI.

## When to use

Use this workflow when the question is:

- What did one field's season look like in a given year?
- When did NDVI peak, green up, or collapse, and what weather lined up with it?
- How much rain, heat, frost, and GDD did that field accumulate?
- How do the field's years compare side by side?

Do **not** use it for cross-grower comparison (that is
[`../eda-field-level/GUIDE.md`](../eda-field-level/GUIDE.md)), soil, terrain,
yield, or management records. Irrigation is not observable in these layers.

## Inputs

The runtime tree must already contain, for the field:

```text
growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
growers/<grower>/farms/<farm>/fields/<field>/boundary/field_boundary.geojson
growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv
growers/<grower>/farms/<farm>/derived/tables/<prefix>_<year>_cdl.csv
growers/<grower>/farms/<farm>/fields/<field>/satellite/sentinel/<year>/sentinel_<yyyymmdd>/
shared/cdl/rasters/CDL_<year>_<state_fips>.tif      # fallback for missing tables
```

Exact schemas and the NDVI band rules are in
[`references/data-contract.md`](references/data-contract.md).

## Quick start

Run from the installed runtime source copy:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  -m scripts.eda.field_season_storyline \
  --field-id ia-csb-3 --years 2021-2025 \
  --output-dir /path/to/repo/reports/assignment-3/ia-csb-3
```

Useful controls:

```bash
# Validate inputs, no writes
... -m scripts.eda.field_season_storyline --field-id ia-csb-3 --years 2023 --dry-run

# One year while iterating
... -m scripts.eda.field_season_storyline --field-id ia-csb-3 --years 2023

# Different GDD base/cap (Fahrenheit, converted to Celsius internally)
... --base-temp-f 50 --cap-temp-f 86

# Different heat threshold
... --hot-day-c 32
```

Default output root:
`${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/eda/assignment3/<field_id>/`.

Runs are incremental: re-running a year overwrites that year's files and
leaves the other years in place.

## Outputs

```text
<output>/
  <field>_<year>_season.png
  events/
    <field>_<year>_events.json
    <field>_<year>_events.csv
  manifest.json
  README.md          # output index only
```

The events JSON records the crop, window, every threshold, the summary
metrics, the individual events, and the caption. The CSV is the same events
list in flat form.

## Method summary

- **NDVI**: recomputed from the stored red/NIR bands with the Sentinel-2 L2A
  BOA offset applied for 2022+ scenes, masked to the exact field polygon.
  The stored `*_ndvi.tif` is only a fallback; it omits the offset and reads
  ~0.2 low on 2022+ scenes.
- **Weather**: NASA POWER daily values at the field centroid. GDD is the
  capped-average method, default base 10 °C / cap 30 °C (50/86 °F).
- **Crop**: dominant CDL class for the year, from the derived table when
  present and from the shared state raster otherwise.
- **Events**: threshold-based heavy rain, heat spells, frost, growing-season
  dry spells, NDVI peak/green-up/decline/dip.

Formulas and thresholds: [`references/methods.md`](references/methods.md).
Panel contract: [`references/dashboard-spec.md`](references/dashboard-spec.md).

## QA

The run stops on a failed contract check and writes nothing. Warnings are kept
in `manifest.json`:

- stored vs computed boundary area within 1.0 acre;
- 275 weather days in Mar 1 - Nov 30;
- at least 5 usable NDVI scenes (warn below 7);
- minimum NDVI polygon coverage (warn below 60 %);
- crop purity (warn below 50 %);
- cumulative GDD monotonic.

Scenes with less than 35 % usable polygon pixels are dropped and listed as
skipped, rather than plotted as a noisy point.

## Figure quality gate

Every dashboard must pass the repository five-point vision review before it is
committed: no empty panels, honest axis labels and units, correct categorical
colors, legible labels at README size, and numbers that match the events JSON.
Record the verdict in the commit message.

## Routing

- Parent EDA router: [`../INDEX.md`](../INDEX.md)
- Cross-grower EDA: [`../eda-field-level/GUIDE.md`](../eda-field-level/GUIDE.md)
- Time-series conventions: [`../eda-time-series/GUIDE.md`](../eda-time-series/GUIDE.md)
- Chart conventions: [`../eda-visualize/GUIDE.md`](../eda-visualize/GUIDE.md)
- Sentinel-2 acquisition: [`../../imagery/sentinel2-imagery/GUIDE.md`](../../imagery/sentinel2-imagery/GUIDE.md)
- CDL classes: [`../../soil/cdl-cropland/GUIDE.md`](../../soil/cdl-cropland/GUIDE.md)
