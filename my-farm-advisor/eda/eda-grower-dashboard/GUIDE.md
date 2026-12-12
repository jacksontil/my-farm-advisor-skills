---
name: grower-dashboard
description: Build one self-contained interactive Plotly HTML dashboard for a grower covering all of that grower's fields, with a crop-year dropdown, satellite field map, NDVI and soil rankings, weather anomalies, a documented soil health score, and a risk table. Use when a grower asks which fields are healthiest, which are at risk, and why.
version: 0.1.0
author: Boreal Bytes
tags: [eda, grower, fields, sentinel-2, ndvi, ssurgo, soil-health, weather, gdd, plotly, dashboard]
---

# Workflow: grower-dashboard

## What this is

A document-routed subskill under `my-farm-advisor/eda/`. It reads the canonical
runtime tree for **one grower** and writes **one interactive HTML file** that
answers three questions at field level:

- which fields are healthiest,
- which fields are at risk,
- why (NDVI, soil, or weather).

Sections, in page order:

1. generated findings;
2. KPI row: field count, acres, mean peak NDVI, mean Mar-Nov rainfall, mean
   soil score (each average shows its n);
3. field map on Esri satellite imagery, coloured by soil score (or by the
   selected month's NDVI);
4. field drill-down: hidden until a field is selected, then the field header,
   its season NDVI curve against its own multi-year mean, a field zoom, the
   crop history, the season weather storyline, monthly NDVI/rain/GDD, and soil
   components against the farm average;
5. fields ranked by peak-season NDVI;
6. soil score vs peak NDVI with Pearson r;
7. monthly rainfall, rainfall anomaly, and cumulative GDD against the
   multi-year mean;
8. monthly NDVI by field, with gaps left visible;
9. soil health components table;
10. fields to watch: risk rank, one-line reason, suggested action;
11. data gaps: fields excluded from the analysis panels.

Two dropdowns and a month slider drive the page: crop year (2021-2025), field
(`All fields` is the farm view), and month (`Season` plus Mar-Nov, with a Play
button). Clicking a map polygon, an NDVI bar, a scatter point, a monthly-NDVI
line, or a row in either table selects the field too, and the selection is
highlighted across every panel. All years, Plotly.js, and the satellite basemaps
are embedded, so the page needs no network access and no data files at view
time.

It is **not** a field-season storyline (see
[`../eda-field-season-storyline/GUIDE.md`](../eda-field-season-storyline/GUIDE.md)),
does not replace the static field-level EDA
([`../eda-field-level/GUIDE.md`](../eda-field-level/GUIDE.md)), and does not
claim yield, management, planting date, or irrigation status.

## When to use

- "Which of my fields are doing worst this year?"
- "Compare soil quality against NDVI across my farm."
- "Show me one page I can open in a browser for my whole operation."
- "How does this season's rain and heat compare with the last five years?"

## Quick start

```bash
export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime
cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"

"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m scripts.eda.grower_dashboard \
  --grower ia-grower \
  --years 2021-2025
```

Default output directory:

```text
$DATA_PIPELINE_DATA_ROOT/data-pipeline/shared/eda/grower-dashboard/<grower>/
```

```text
<grower>_dashboard.html            self-contained dashboard
<grower>_dashboard_fields.csv      tidy per-field-year table
<grower>_dashboard_manifest.json   inputs, QA, command
```

Open the HTML in any modern browser. The dropdown defaults to the latest year.

## Inputs

All from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/`:

| Layer | Path |
| --- | --- |
| Boundaries, acres | `growers/<g>/farms/<f>/boundary/field_boundaries.geojson` |
| Weather | `.../fields/<field>/weather/daily_weather.csv` |
| Soil | `.../fields/<field>/soil/ssurgo_summary.csv` (farm summary fallback) |
| NDVI | `.../fields/<field>/satellite/sentinel/<year>/sentinel_<date>/` |
| Crop | `.../derived/tables/<state>_<year>_cdl.csv`, then `shared/cdl/rasters/CDL_<year>_<fips>.tif` |

The dashboard reads only; it never writes inside a grower/farm directory and
never copies raw data into the repository.

## NDVI rules (inherited)

Peak NDVI is the maximum polygon-masked scene mean between Jun 1 and Aug 31,
recomputed from red/NIR with the Sentinel-2 L2A BOA offset for 2022+ scenes.
Scenes under 35 % usable polygon coverage are dropped. These are the same rules
that produce the field-season storyline numbers, so a field's peak matches its
field dashboard.

If a year has no scene inside Jun-Aug, the whole season is used and the payload
records `window: "season"`, which the page discloses.

## Soil health score

A documented 0-100 index, not a lab test:

| Component | Weight | Normalisation |
| --- | --- | --- |
| Organic matter | 30 % | 0.5 % to 5.0 % |
| pH | 30 % | 100 - 45 x abs(pH - 6.5) |
| Drainage | 20 % | well 100, moderately well 85, somewhat poorly 65, poorly 40, very poorly 20 |
| AWC | 20 % | 2 in to 12 in |

Missing components are dropped and the remaining weights renormalised; the
table shows each raw value, subscore, weight, and contribution. When every field
shares one drainage class the page says so, because a uniform class cannot
separate fields. Full formula in
[`references/soil-health-score.md`](references/soil-health-score.md).

## Risk ranking

`risk = 60 % NDVI shortfall + 40 % soil deficit`, each scaled inside the grower
(relative ranking, not an absolute rating).

- **NDVI shortfall** compares a field with *its own* leave-one-out multi-year
  mean, so a good field in a good year still scores low. A 0.08 NDVI drop is
  full risk.
- **Soil deficit** compares a field with the grower's best soil score.
- **Weather is not scored.** Fields on one farm share a gridded weather product,
  so a rainfall term would move every field together and explain none of the
  field-to-field differences. In 2023 the ten fields span 67 mm of rain, against
  a 158 mm season anomaly.

In a wet year (at least +50 mm vs the mean) a poorly drained field that also fell
0.02 NDVI below its own mean is a ponding candidate. Because a wet year can pull
nearly every field down, candidates are ranked by shortfall relative to the
year's other fields and only the worst **three** get a **Ponding watch**; the
rest are marked **Monitor**. The watch switches the reason and action to tile
outlets and ponded low spots; neither flag moves the risk number. These fields
are rain-fed, so no action ever suggests irrigation.

A field with neither NDVI nor soil is **not ranked**; it goes to the data-gap
table.

## Coverage behaviour

Fields missing SSURGO soil or Sentinel scenes still appear on the map and in
the KPIs. They are excluded from the ranked/scored panels and listed under
"Data gaps", with the missing layer named. Averages on the KPI row show the
count they were computed from.

## Requirements

- Python: `plotly>=6.0`, `pandas`, `numpy`,
  `rasterio`, `shapely`, `pyproj`. Everything except Plotly is already in the
  pipeline requirements.
- Runtime data: grower boundary, per-field weather, CDL tables or rasters.
  SSURGO and Sentinel are optional but required for the scored panels.
- Browser: any modern browser; no network access is needed because the Esri
  basemap mosaic is embedded at build time. Map tiles are fetched once during
  the build (keyless XYZ).

## Field drill-down

Pick a field from the dropdown, or click it on the map, in the NDVI ranking, in
the scatter, or in either table. The section opens directly under the field map
and stays hidden while `All fields` is selected, so the farm view is unchanged.

| Panel | What it shows |
| --- | --- |
| Header | Field id, acres, crop, soil score and band, risk and driver, ponding/monitor flag, the reason, and the suggested action |
| NDVI curve | This year's scene means vs the field's leave-one-out multi-year mean and the farm mean for the year |
| Field zoom | The field alone on its own embedded satellite mosaic, with a north arrow |
| Crop history | CDL crop and peak NDVI per year, 2021-2025 |
| Season weather | Daily rain, Tmax/Tmin with 32 C and 0 C lines, cumulative GDD, metric chips, threshold events |
| Monthly strip | The field's own monthly NDVI, rain, and cumulative GDD, with the selected month shaded |
| Soil components | Organic matter, pH, drainage, AWC and the weighted score, each against the farm average |

The NDVI curve interpolates each year onto a 7-day grid and clamps outside the
observed scene span; the comparison line is the mean of the field's **other**
years, matching the risk model's leave-one-out rule. The weather panel calls the
field-season storyline engine directly, so a field-year here and its storyline
PNG agree on rain, GDD, and events.

Clicking a crop-history row switches the crop year and keeps the field, which is
the fast path for "how did this field do the year before?".

## Month-by-month view

A slider under the crop-year row runs from `Season` (the default, and the page
you get with no month selected) through Mar-Nov, with a `Play` button that steps
one month at a time. Moving it shows the season **as of the end of that month**:

| Panel | Change in a month view |
| --- | --- |
| Key numbers | Rain, GDD, and hot days to date, each with the change vs the multi-year average at the same point in the season; average NDVI for that month only |
| Field map | Fields coloured by that month's mean NDVI; grey means no cloud-free scene that month; the tooltip carries scene count, dates, and the soil score |
| Fields to watch | Re-ranked using only scenes and weather through the month end |
| Weather chart | The selected month is shaded |
| Monthly NDVI by field | One line per field, gaps where a month had no pass |
| Field drill-down | Its monthly NDVI, rain, and GDD strip is shaded on the selected month |

Three rules keep the view honest:

- **The map shows the month's own scenes.** A month with no clear pass is grey,
  never carried forward and never interpolated.
- **Fields to watch use a through-month maximum and a through-month baseline**:
  the highest NDVI from March 1 to that date against the same figure in the
  field's other years. Comparing a July number with a full-season mean would
  make every field look short.
- **Bare soil is not a canopy signal.** Scenes below 0.30 NDVI are soil,
  residue, snow, or water. They stay on the map (the measurement is real) but are
  withheld from the risk model, so a snow-covered March scene cannot rank a
  field at maximum risk; those fields are ranked on soil alone and the note says
  so.

Findings, the peak-NDVI ranking, and the soil-vs-NDVI scatter stay full-season,
and the header says so whenever a month is selected.

## Validation

```bash
cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"
DATA_PIPELINE_DATA_ROOT=/tmp/mfa-tests \
  "$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" -m pytest \
  tests/test_grower_dashboard.py -q
```

Offline tests cover the soil score, weather aggregation and anomalies, the
own-history risk ranking and ponding flag, findings and the no-irrigation rule,
scatter zoom/labels, peak-NDVI selection, grower discovery, the drill-down
curve interpolation and leave-one-out baseline, per-field detail records, the
month view (monthly means, through-month maxima, to-date weather, the canopy
floor, as-of rankings), the QA gates for a missing drill-down and a missing
month, and the rendered HTML. The CLI refuses to write output when a QA gate
fails.

## Files

| Path | Purpose |
| --- | --- |
| `references/dashboard-spec.md` | Section contract and figure types |
| `references/data-contract.md` | Runtime paths and QA gates |
| `references/soil-health-score.md` | Score formula and sensitivity |
| `references/methods.md` | NDVI window, weather metrics, risk model |
| `../../data-pipeline/src/scripts/eda/grower_dashboard/` | Executable package |
| `../../data-pipeline/src/scripts/tests/test_grower_dashboard.py` | Offline tests |

## Limits

- Peak NDVI is a sampled maximum (at most nine scenes per year), not a daily
  curve. The drill-down curve is an interpolation between those samples; the
  flat ends outside each year's scene span mean "no observation", not a plateau.
- Month NDVI is a handful of clear passes per month, sometimes one. A single
  late pass can read low for that month, and a month with no pass is grey — the
  map is not a continuous field-health surface.
- The month view's ranking is an as-of ranking: in March the only signal is
  soil, and the note says so. It is not a forecast.
- Risk separates fields; it is not an absolute severity score. Two fields on
  identical weather differ only through NDVI and soil.
- The soil-NDVI correlation is tested on ten points; a weak `r` means "no clear
  relationship", not proof that soil does not matter.
- The map is a county-scale regional view with a static basemap: fields stay in
  their true positions, so widely separated fields appear as small polygons.
  Hover and the labels identify them; there is no pan or zoom. The drill-down's
  field zoom is a separate static panel built from the same imagery, which is
  why it can be sharp without making the regional map interactive.
- Weather is NASA POWER gridded data at the field centroid; neighbouring fields
  can share one grid cell.
- SSURGO summaries are area-weighted soil interpretations, not samples.
- The soil score weights are expert judgement; changing them changes the
  ranking, which is why the components are shown.
- No yield, cost, or management recommendations.
