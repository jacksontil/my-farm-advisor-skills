# Data contract - grower dashboard

Reads the canonical runtime tree and writes only to the output root. It never
writes inside a grower/farm directory.

## Runtime root

All input paths are relative to:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/
```

`DATA_PIPELINE_DATA_ROOT` must be absolute. Paths resolve through
`scripts/lib/paths.py` at import time.

## Discovery

```text
growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
```

The first farm directory under the grower is used. Every feature becomes a
field. Required properties: `field_id`, `geometry` (Polygon or MultiPolygon),
`area_acres`. Optional: `field_slug`, `county`, `state`, `state_fips`.

`area_acres` is copied from the boundary, not recomputed; the field-level EDA
already cross-checks stored vs geodesic area.

## Weather

```text
growers/<g>/farms/<f>/fields/<field>/weather/daily_weather.csv
```

Required columns: `date`, `T2M`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`.
Daily rows; the Mar 1 - Nov 30 window must be complete. Fields with a missing
file are dropped from weather panels and the KPI rainfall mean (and counted in
the manifest QA).

## Soil

Order of preference:

1. `.../fields/<field>/soil/ssurgo_summary.csv`
2. `.../derived/tables/<state>_ssurgo_summary.csv` (farm summary)
3. `.../derived/tables/<state>_fields_soil.csv`, topsoil horizons aggregated

Columns used: `avg_om_pct`, `avg_ph`, `total_aws_inches`, `drainage_class`,
`dominant_soil`, `avg_clay_pct`, `avg_sand_pct`.

A field with none of these is **unscored**, not zero.

The within-field panel additionally reads:

```text
.../fields/<field>/soil/ssurgo_soil_types.geojson   map-unit polygons (EPSG:4326)
.../fields/<field>/soil/ssurgo_full.csv             component rows: mukey, compname,
                                                    comppct_r, drainagecl, hzdept_r,
                                                    hzdepb_r, om_r, ...
```

Polygons are clipped to the field, dissolved by `mukey`, and measured with a
geodesic area — never the Web Mercator plane, which inflates area by
`1/cos^2(lat)` (88 % at 43 N). Optional `ec_r` / `sodium_r` / `sar_r` style
columns are read when a state carries them and simply omitted when it does not.
A field without the GeoJSON still gets every other layer; only the soil overlay
and its notes are missing.

## Sentinel NDVI

```text
.../fields/<field>/satellite/sentinel/<year>/sentinel_<yyyymmdd>/
```

Rules are inherited from `eda-field-season-storyline`:

- NDVI from red/NIR bands with the L2A BOA offset for 2022+ scenes;
- zero DN is nodata;
- statistics masked to the field polygon;
- scenes under 35 % usable polygon coverage dropped;
- peak = maximum scene mean between Jun 1 and Aug 31.

The within-field panel reads the same scene directories, plus the
`sentinel_<date>_scl.tif` scene classification layer, which the field-level
numbers do not use:

- NDVI recomputed from red/NIR with the same BOA rule, then resampled onto a
  fixed 10 m Web Mercator grid per field (nearest neighbour, so a pixel is a
  measurement rather than an interpolation);
- SCL classes 3, 8, 9, 10 and 11 (shadow, cloud, thin cirrus, snow) masked per
  pixel;
- the outer cell ring dropped from the judged area, because a cell straddling
  the boundary mixes crop and headland;
- peak scenes per year are the same peak the field-level panels report, so the
  two views can never disagree about which scene represents a year.

## Crop

1. `.../derived/tables/<state>_<year>_cdl.csv`, dominant class by pixel count;
2. `shared/cdl/rasters/CDL_<year>_<state_fips>.tif`, clipped to the field,
   non-crop classes excluded when a crop class is present.

## Output

Default:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/eda/grower-dashboard/<grower>/
```

| File | Content |
| --- | --- |
| `<grower>_dashboard.html` | Self-contained interactive dashboard |
| `<grower>_dashboard_fields.csv` | Year, field, crop, acres, peak NDVI, soil, risk, weather |
| `<grower>_dashboard_manifest.json` | Inputs, years, QA, command, relative paths |

`--output-dir` overrides the directory. The manifest stores runtime-relative
paths, never absolute ones.

## QA gates

Critical (no output written):

- grower or farm boundary not found;
- no fields with geometry;
- a year outside 2021-2025;
- a year block missing a figure, the field count, findings, or a scored risk row;
- a field with no drill-down record, or a record missing its NDVI, crop-history,
  or weather section;
- a year without all nine month records, a month whose NDVI map omits a field,
  or a month without a risk list.

Warnings (rendered and logged):

- fewer fields with NDVI than fields total;
- fewer fields with soil than fields total;
- correlation n < 3;
- a field-year with no peak-season scene (falls back to the whole season);
- a field-year with no daily weather rows (the month view and detail weather
  fall back to a named gap).

## Coverage flags

`kpis.ndvi_n`, `kpis.soil_n`, and `kpis.rain_n` expose the sample size behind
each average, and `gap_table` names the missing layer per field.
