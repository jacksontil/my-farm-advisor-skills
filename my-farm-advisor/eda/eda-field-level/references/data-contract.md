# Data contract — field-level EDA

The subskill reads the canonical runtime tree. It never downloads data and
never writes inside a grower/farm directory.

## Runtime root

All paths are relative to:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/
```

`DATA_PIPELINE_DATA_ROOT` must be absolute. The executable imports
`scripts/lib/paths.py`, which resolves the root at import time.

## Farm discovery

Farms are discovered under:

```text
growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
```

A farm is included when the boundary exists. Farm and grower display names are
read from `farm.json` / `grower.json` when present. State and county come from
the boundary feature properties (`state`, `state_fips`, `county`), with the
postal code inferred from `state_fips` when needed.

## Boundary schema

Required columns/properties:

| Field | Type | Notes |
| --- | --- | --- |
| `field_id` | string | unique within the farm |
| `area_acres` | number | stored area; cross-checked against computed area |
| `state` | string | USPS code, e.g. `IL` |
| `state_fips` | string | two digits, e.g. `17` |
| `county` | string | county name without “County” |
| `geometry` | polygon | EPSG:4326 / CRS84 |

The loader accepts a missing CRS only by setting EPSG:4326 explicitly; a
projected boundary is rejected. Area and perimeter are computed in the field's
local WGS84 UTM zone. Stored `area_acres` must agree within 1.0 acre (about 0.2% on a 500-acre field).

## CDL tables

One CSV per year:

```text
growers/<grower>/farms/<farm>/derived/tables/<prefix>_<year>_cdl.csv
```

Default years: 2019–2023. Required columns:

| Column | Type | Notes |
| --- | --- | --- |
| `field_id` | string | joins to boundary |
| `year` | integer | must match the filename year |
| `crop_code` | integer | CDL code |
| `crop_name` | string | CDL class name |
| `pixel_count` | number | 30 m pixel count inside the field |
| `pct` | number | share of field pixels; rows per field-year sum to 100 |

The EDA uses the dominant class (`max(pixel_count)`, tie-break by class name)
and the pixel-weighted class share. It does not reinterpret CDL codes.

`pct` can sum slightly below 100 because nodata, boundary-edge, and
unclassified pixels are dropped during zonal extraction. The QA gate allows a
small deficit (100 ± 5.0 percentage points) so real coverage losses still fail
while edge loss does not.

## Weather table

```text
growers/<grower>/farms/<farm>/derived/tables/<prefix>_weather_<start>_<end>.csv
```

Default years: 2021–2025. Required columns:

| Column | Unit | Notes |
| --- | --- | --- |
| `field_id` | — | joins to boundary |
| `date` | ISO date | daily |
| `T2M` | °C | daily mean temperature |
| `T2M_MAX` | °C | daily maximum |
| `T2M_MIN` | °C | daily minimum |
| `PRECTOTCORR` | mm/day | daily precipitation |

The run expects one row per field per day, 1,826 days for 2021–2025 inclusive,
and 153 days in each May 1–Sep 30 season.

## Geoadmin (map only)

```text
shared/geoadmin/l1_states/states_usa.parquet (or .geojson)
shared/geoadmin/l2_counties/counties_usa.parquet (or .geojson)
```

The map uses `state_code` / `state_name` and `state_fips` / `county_name`.
Panels are projected to the farm's local UTM zone; the locator uses Albers
Equal Area (EPSG:5070). No basemap tiles are requested.

## Output root

Default:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/eda/assignment2/
```

`--output-dir` overrides it. A non-empty output folder requires `--force`.
The generated `README.md` is an output index, not a report.

## QA gates

Critical (nonzero exit):

- no farms found, or a farm boundary is empty;
- duplicate `field_id` values;
- computed vs stored area difference > 1.0 acre;
- missing CDL year or field-year combination;
- CDL `pct` sum outside 100 ± 5.0;
- negative pixel counts;
- missing weather days, duplicate field/date rows, or a field-year with
  ≠153 May–Sep days;
- null weather values, negative precipitation, or `T2M_MIN > T2M_MAX`.

Warnings (reported in `qa_checks.csv`; fatal only with `--strict`):

- fewer than two farms;
- other non-critical coverage notes added by future checks.
