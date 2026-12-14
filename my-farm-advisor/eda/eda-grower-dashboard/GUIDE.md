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
   selected month's NDVI), with zoom, pan, and a Reset view. Selecting a field
   zooms to it; `All fields` zooms back out;
4. field drill-down: hidden until a field is selected, then the field header,
   its season NDVI curve against its own multi-year mean, a field zoom, the
   inside-the-field pixel view (10 m NDVI, relative zones, multi-year
   consistency, soil units, notes, GeoJSON export), the crop history, the
   season weather storyline, monthly NDVI/rain/GDD, and soil components against
   the farm average;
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
highlighted across every panel. All years, Plotly.js, and every 10 m
scene overlay are embedded, so the page never reads a data file: no fetch, no
API, nothing to break behind a firewall. The field map streams Esri World Imagery
tiles when it can; when it cannot it draws the same fields over a mosaic
embedded at build time, and still zooms, pans, and resets. The pixel view works
the same way on a downloaded copy, because its imagery is in the file.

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

- Python: `plotly>=6.0`, `pandas`, `numpy`, `scipy`, `rasterio`, `shapely`,
  `geopandas`, `pyproj`, `Pillow` (WebP support). Everything except Plotly is
  already in the pipeline requirements.
- Runtime data: grower boundary, per-field weather, CDL tables or rasters.
  SSURGO and Sentinel are optional but required for the scored panels.
- Browser: any modern browser with a canvas. The main map streams keyless Esri World Imagery
  tiles at view time, so it needs a network *for sharp imagery*; without one —
  offline, or a copy opened from `file://` — the page falls back to the mosaic
  embedded at build time and says so. Plotly.js itself is always embedded.

## Field drill-down

Pick a field from the dropdown, or click it on the map, in the NDVI ranking, in
the scatter, or in either table. The section opens directly under the field map
and stays hidden while `All fields` is selected, so the farm view is unchanged.

| Panel | What it shows |
| --- | --- |
| Header | Field id, acres, crop, soil score and band, risk and driver, ponding/monitor flag, the reason, and the suggested action |
| NDVI curve | This year's scene means vs the field's leave-one-out multi-year mean and the farm mean for the year |
| Field zoom | The field alone on its own embedded satellite mosaic, with a north arrow |
| Inside the field | The field's own Sentinel-2 NDVI at 10 m pixel by pixel, relative zones, a multi-year consistency layer, SSURGO map units, and notes that compare them |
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

## Inside the field

The field average is one number, and a field is not one place. This panel opens
with the field and answers the other question: which parts of it were strong and
which were weak.

The map is the field's own Sentinel-2 NDVI at the source 10 m resolution,
clipped to the boundary and drawn over the satellite image on one fixed grid, so
a pixel is the same spot in every scene of every year.

| Control | What it does |
| --- | --- |
| Scene | Every clear scene of the selected crop year, defaulting to that year's peak. The dropdown prints each scene's field median |
| NDVI | The scene's pixel NDVI, cloud-masked per pixel, with the legend stating this scene's range and median |
| Zones | Each pixel against that scene's field median: below 10 %, within 10 %, above 10 %, with acres and means |
| Multi-year | Each year's peak scene, the same test, counted: weak in 1 to 5 years |
| Soil units | SSURGO map-unit boundaries clipped to the field, labelled with name, drainage class, and organic matter (on by default) |
| Export | Downloads the weak cells currently shown as GeoJSON, in lon/lat |

Three habits make the numbers trustworthy and are worth knowing before reading
the map:

- **Weakness is relative, per scene.** A pixel counts as weak when it is more
  than 10 % below *that scene's* field median. A uniformly mediocre field
  therefore reads as uniform, not as half broken, and the comparison does not
  drift when the whole season is late or dry.
- **Clouds are masked, not averaged in.** A clouded pixel is a grey veil in the
  NDVI and zone layers and carries no value; the caption reports what share of
  the field that was. In the multi-year layer a pixel needs at least three clear
  years before it is judged at all, and fewer than that is grey.
- **Persistence is the point.** Weakness in one year is as often weather, a late
  pass, or a mosaic seam as it is soil. The multi-year layer keeps only the
  spots that were weak in three or more years, and the notes say how many of how
  many years and how far below.

The notes read the three layers against each other. They name the zone's
position and acres, its shortfall and recurrence, and whether the weakness
concentrates on a soil map unit — that unit's share of persistent weakness
compared with the field's, not merely how much of the zone the unit covers,
because a large unit always covers a large zone. Where the overlap means
nothing, they say so. Every note ends with a suggested action, and the panel
always closes with the caveat: 10 m pixels, cloud gaps, five years, association
rather than cause.

`Export weak zones` writes a GeoJSON FeatureCollection in EPSG:4326 with the
weak cells of the layer you are looking at — the selected scene's below-median
pixels, or the persistent ones. Adjacent cells are merged into exact rectangles,
so a variable-rate prescription or a soil-sampling plan follows the grid the
analysis used rather than a smoothed contour around it. The file names the
field, the layer, the scene or year span, the threshold, the 10 m cell size, and
the acres; those acres agree with the table and with the true union area.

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

## Publishing

The page is a static artifact, so publishing it is a file copy over the Dokploy
API — no git commit of the HTML, no registry, no SSH.

```bash
./scripts/publish-grower-dashboard.sh            # publish every rendered grower
./scripts/publish-grower-dashboard.sh --dry-run  # validate and stage, upload nothing
./scripts/publish-grower-dashboard.sh --grower ia-grower
```

What it does:

1. Finds `shared/eda/grower-dashboard/<grower>/<grower>_dashboard.html` under
   `DATA_PIPELINE_DATA_ROOT` and refuses anything that is not a shippable page:
   under 1 MB, no embedded `PAYLOAD`, no embedded basemap (a black map panel),
   a manifest whose grower does not match, a manifest QA status other than
   `pass`, or an HTML older than the build it claims.
2. Stages a temporary site — `index.html`, `robots.txt`, and
   `<grower>/index.html` — and zips it with the site root at the zip root.
   Nothing is written into the repository.
3. Ensures the Dokploy project `dashboards`, the application `dashboards-web`
   (Drop source, static build), and the domain, creating only what is missing.
4. Uploads with `application.dropDeployment`, waits for the deployment, then
   fetches `/` and every `/<grower>/` over HTTPS and checks the status and byte
   count. A publish that does not answer is a failure, not a silent no-op.

Live at **https://dashboard.tillemafarms.com/** — the root is a generated index
linking each grower, `ia-grower` is at `/ia-grower/`. The site is public:
`robots.txt` keeps search engines out, but it is not access control. A private
dashboard needs Cloudflare Access in front of its path.

Credentials live outside the repo in
`~/.config/my-farm-advisor/publish.env` (`chmod 600`):

```
DOKPLOY_URL=https://dokploy.tillemafarms.com
DOKPLOY_API_KEY=...
DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime
DASHBOARD_HOST=dashboard.tillemafarms.com   # optional, this is the default
```

The page itself is responsive: below 760 px the cards stack, tables scroll
inside their card, the month slider takes the full width, and both maps keep
their true aspect instead of zooming out (Plotly's `scaleanchor` otherwise
grows the y range as the map gets narrower). The farm map is an overview at
phone width — select fields from the dropdown, a table row, or a chart.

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
- The pixel view is one 10 m grid, but Sentinel-2's native sampling is not
  perfectly aligned between passes, so a real 30 m feature can sit a cell off
  year to year. The recurrence test smooths each scene with a 3x3 median for
  that reason; the scene map itself is never smoothed.
- A 10 m pixel is still a mixture of soil, crop, and row. The panel locates a
  zone worth walking; it does not replace walking it.
- Zones smaller than 2 ac are not written as notes, and a soil overlap is not
  reported as a cause below 6 ac, because at that size any map unit overlaps
  any zone by chance.
- The map is a county-scale regional view: fields stay in their true positions,
  so widely separated fields appear as small polygons until you zoom. Wheel or
  trackpad zooms, drag pans, `+`/`-` step the zoom, and `Reset view` fits every
  field again. On a phone one finger scrolls the page and two fingers move and
  zoom the map; the hint under it says so.
- Imagery sharpens as you zoom because the tiles are fetched live. A downloaded
  copy opened from `file://` cannot run MapLibre's vector layers, so it shows
  the mosaic embedded at build time: the fields are identical and the map still
  zooms and pans, but the imagery is fixed and pixelates when magnified. Tiles
  blocked by a network also fall back, and the page says which one you are
  looking at.
- Weather is NASA POWER gridded data at the field centroid; neighbouring fields
  can share one grid cell.
- SSURGO summaries are area-weighted soil interpretations, not samples.
- The soil score weights are expert judgement; changing them changes the
  ranking, which is why the components are shown.
- No yield, cost, or management recommendations.
