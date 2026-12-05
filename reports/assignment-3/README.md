# Assignment 3 — field-season storylines

One dashboard image per field-year for `ia-csb-3` (Iowa, Kossuth County,
661.9 ac), built by the reusable
[`field-season-storyline`](../../my-farm-advisor/eda/eda-field-season-storyline/GUIDE.md)
subskill.

Each image has four panels on a shared Mar 1 – Nov 30 axis:

1. Sentinel-2 NDVI scene means with the P10–P90 field spread;
2. daily precipitation;
3. daily Tmax/Tmin with hot-day and frost shading;
4. cumulative GDD, with the Mar–Nov total and the May–Sep total used in
   Assignment 2.

Every field-year also has an events JSON/CSV with the thresholds, the detected
events, and the generated caption.

| Year | Crop | NDVI peak | Precip (Mar–Nov) | GDD (Mar–Nov) | GDD (May–Sep) |
| --- | --- | --- | --- | --- | --- |
| 2021 | Soybeans | 0.89 (Aug 22) | 638 mm | 2,046 | 1,736 |
| 2022 | Corn | 0.88 (Aug 04) | 510 mm | 1,959 | 1,714 |
| 2023 | Soybeans | 0.89 (Aug 22) | 533 mm | 2,049 | 1,758 |
| 2024 | Corn | 0.85 (Jul 12) | 889 mm | 1,983 | 1,617 |
| 2025 | Soybeans | 0.93 (Aug 26) | 882 mm | 1,976 | 1,637 |

The May–Sep GDD values match the Assignment 2 `weather_field_year.csv` for the
same field-year exactly.

## Reproduce

```bash
export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  -m scripts.eda.field_season_storyline \
  --field-id ia-csb-3 --years 2021-2025 \
  --output-dir /path/to/repo/reports/assignment-3/ia-csb-3
```

## Note on NDVI

The stored `*_ndvi.tif` assets omit the Sentinel-2 L2A BOA offset for 2022+
scenes, which reads about 0.2 low. These dashboards recompute NDVI from the
red/NIR bands with the offset applied and mask to the exact field polygon.
See the subskill's `references/methods.md`.
