# Data contract - field-season storyline

The workflow reads the canonical runtime tree and writes only to the output
root. It never writes inside a grower/farm directory.

## Runtime root

All input paths are relative to:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/
```

`DATA_PIPELINE_DATA_ROOT` must be absolute. The executable imports
`scripts/lib/paths.py`, which resolves the root at import time.

## Field discovery

Farm boundaries are discovered under:

```text
growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson
```

The field is selected by `field_id`. Required properties:

| Property | Type | Notes |
| --- | --- | --- |
| `field_id` | string | unique within the farm |
| `area_acres` | number | cross-checked against geodesic area |
| `state` | string | USPS code |
| `state_fips` | string | two digits |
| `county` | string | county name without "County" |
| `geometry` | polygon | EPSG:4326 / CRS84 |

Stored `area_acres` must agree with the geodesic area within 1.0 acre.

## Weather

```text
growers/<grower>/farms/<farm>/fields/<field>/weather/daily_weather.csv
```

Required columns: `date`, `T2M`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`.

- daily, one row per date;
- no nulls, no negative precipitation, `T2M_MIN <= T2M_MAX`;
- the Mar 1 - Nov 30 window must contain 275 days.

## Cropland

Primary source, one table per year:

```text
growers/<grower>/farms/<farm>/derived/tables/<prefix>_<year>_cdl.csv
```

Columns used: `field_id`, `year`, `crop_code`, `crop_name`, `pixel_count`,
`pct`. The dominant class is `max(pixel_count)`, tie-broken by class name.

Fallback when the table is absent (for example 2024-2025 on the demo data):

```text
shared/cdl/rasters/CDL_<year>_<state_fips>.tif
```

The raster is EPSG:5070 at 30 m. The boundary is reprojected with
`rasterio.warp.transform_geom` before masking. Non-crop classes (developed,
water, forest, pasture, wetlands, barren) are excluded from the vote when at
least one crop class is present. Purity is the dominant pixel share of the
remaining classes.

## Sentinel-2 scenes

```text
growers/<grower>/farms/<farm>/fields/<field>/satellite/sentinel/<year>/sentinel_<yyyymmdd>/
```

Each scene directory contains clipped bands:

```text
sentinel_<date>_red_epsg4326.tif
sentinel_<date>_nir_epsg4326.tif
sentinel_<date>_scl_epsg4326.tif
sentinel_<date>_ndvi.tif
```

Rules:

1. **Stats are polygon-masked.** The stored rasters are buffered clips
   (buffer = max(10 % of the field's max length, 1 source cell)). Whole-window
   means include neighbouring fields and roads.
2. **NDVI is recomputed from red/NIR.**
   - 2022+ (processing baseline 04.00): `reflectance = (DN - 1000) / 10000`.
   - 2021 and earlier: `reflectance = DN / 10000`.
   - `NDVI = (NIR - RED) / (NIR + RED)`.
   The stored `_ndvi.tif` is used only when the red/NIR bands are missing; it
   omits the offset and reads about 0.2 low on 2022+ scenes.
3. **Zero DN is nodata.** Pixels with `red <= 0` or `nir <= 0` are excluded.
4. **Coverage.** `coverage = valid polygon pixels / polygon pixels`. Scenes
   below 35 % are dropped and listed as skipped; QA warns below 60 %.

Cloud masking happened at acquisition time via the SCL band, so gaps inside a
scene are cloud-masked pixels rather than missing dates.

## Output root

Default:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/shared/eda/assignment3/<field_id>/
```

`--output-dir` overrides it. Runs are incremental; `--force` is not needed.
Committed artifacts must not contain absolute runtime paths.

## QA gates

Critical (nonzero exit, no outputs):

- field not found, empty geometry, or missing `state_fips`;
- stored vs computed area difference > 1.0 acre;
- weather window incomplete, nulls, negative precipitation, or `Tmin > Tmax`;
- no usable NDVI scenes;
- cumulative GDD not monotonic.

Warnings:

- 5-6 usable NDVI scenes;
- minimum polygon coverage below 60 %;
- crop purity below 50 %.
