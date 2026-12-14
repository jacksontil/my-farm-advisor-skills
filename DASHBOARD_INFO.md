# Grower Dashboard — Final Project

A single self-contained HTML page that turns one grower's field data into a
season-by-season decision view: every field on a map, its NDVI trajectory, its
soil health, its weather, and a ranked list of fields to look at first.

This document covers what was built, the data behind it, what each section of
the page shows, how the soil score is computed, what the analysis actually
found, and how AI was used along the way.

| | |
| --- | --- |
| Prototype grower | `ia-grower` (Iowa, Kossuth County) |
| Fields | 10 |
| Acres | 6,409.2 |
| Years | 2021–2025 |
| Output | one HTML file, no network, no server |
| Builder | `my-farm-advisor` → [`eda-grower-dashboard`](my-farm-advisor/eda/eda-grower-dashboard/GUIDE.md) |
| Code | [`my-farm-advisor/data-pipeline/src/scripts/eda/grower_dashboard/`](my-farm-advisor/data-pipeline/src/scripts/eda/grower_dashboard/) |
| Tests | [`test_grower_dashboard.py`](my-farm-advisor/data-pipeline/src/scripts/tests/test_grower_dashboard.py) — 25 offline tests |

---

## 1. Project overview

Farm data arrives in pieces: boundaries in one place, satellite scenes in
another, soil survey exports, a weather table per field, a crop classification
raster per year. Each layer is individually usable and collectively unreadable.
The grower dashboard's job is to assemble those layers into one page a grower
can open in a browser and act on, without a data scientist in the loop.

The design constraints shaped everything else:

- **One file.** The HTML embeds its data payload and its basemaps — the farm
  mosaic and one per field for the zoom — so it can be emailed, archived, or
  opened on a laptop in a truck with no connectivity.
- **One grower, one year at a time.** Dropdowns switch the crop year and the
  field; a slider moves the whole page to the end of any month from March to
  November. Everything re-renders from the embedded payload without reloading or
  fetching.
- **Field-relative, not farm-relative.** Risk compares a field with *its own*
  history, so a strong field in a good year is not flagged just because a
  neighbour scored higher.
- **Weather is context, not a scoring term.** Fields on one farm share a
  gridded weather product; a rainfall term would move every field together and
  explain none of the differences between them.
- **Say what is missing.** Fields without a layer stay visible, are excluded
  from the panels that need it, and are named in a data-gap table.
- **Answers at two scales, and at any point in the season.** The farm view ranks
  every field; a drill-down takes one field at a time to its own season, its own
  history, and its own imagery; the month slider re-answers the farm question
  with only the evidence available at that date. "Which field first", "what is
  happening in this field", and "what did I know in July" are different
  questions, and each deserves its own view rather than a caveat.

The Iowa grower is the prototype because all 10 fields have full five-year
Sentinel-2 and SSURGO coverage, so the page is exercised end to end rather than
against partial data.

---

## 2. Dataset

All inputs live in the runtime data root (`DATA_PIPELINE_DATA_ROOT`), never in
this repository. [ASSET_POLICY.md](ASSET_POLICY.md) explains why: farm data is
payload, not source.

| Layer | Source | Grain | Used for |
| --- | --- | --- | --- |
| Field boundaries | Grower/farm boundary GeoJSON | 1 polygon per field | Acres, map geometry, polygon masks |
| Vegetation index | Sentinel-2 L2A red/NIR, per scene | per field per scene | Peak NDVI, NDVI vs own history |
| Weather | NASA POWER daily, per field | per field per day | Rainfall, GDD, hot days, wet-year test |
| Soil | SSURGO summary per field | 1 row per field | Soil health score, drainage |
| Crop | USDA CDL table (2019–2023) or raster (2024–2025) | 30 m majority label | Crop label per field-year |
| Basemap | Esri World Imagery XYZ tiles | fetched once at build time | Map background (embedded JPEG) |

**Sentinel-2 NDVI rules.** NDVI is recomputed from the red and NIR bands with
the L2A BOA offset applied for 2022+ scenes, then masked to the field polygon.
Scenes with under 35 % usable polygon coverage are dropped. Peak NDVI is the
maximum masked scene mean between June 1 and August 31; if a year has no scene
in that window the whole season is used and the page discloses it. These are the
same rules the field-season storyline uses, so a field's peak matches its
storyline dashboard.

**Weather.** March–November daily data per field: rainfall total, growing degree
days (base 50 °F / cap 86 °F, from Jan 1), days at or above 32 °C, and the
season anomaly against the grower's 2021–2025 mean. The ten fields fall in three
neighbouring grid cells, so weather is near-uniform but not identical — the 2023
season spans 67 mm of rain across fields and 2025 spans 143 mm, against seasonal
anomalies of −158 mm and +173 mm.

**Soil.** SSURGO topsoil properties per field: organic matter %, pH, drainage
class, and available water capacity. All ten Iowa fields are Webster series,
"Poorly drained" — typical of tile-drained Kossuth County ground — which has a
direct consequence for scoring, discussed in §6.

**Crop.** CDL gives a dominant class per field per year; the page shows crop as a
name (Corn / Soybeans), never a nested object.

### Year-level measurements (as rendered)

| Year | Acres | Avg peak NDVI | Rain (mm) | Rain anomaly | GDD | Days ≥ 32 °C | Soil–NDVI *r* |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2021 | 6,409.2 | 0.865 | 632 | −73 | 2,012 | 35 | −0.17 |
| 2022 | 6,409.2 | 0.894 | 538 | −167 | 1,906 | 29 | −0.19 |
| 2023 | 6,409.2 | 0.890 | 547 | −158 | 2,012 | 36 | −0.11 |
| 2024 | 6,409.2 | 0.850 | 929 | +224 | 1,915 | 3 | −0.12 |
| 2025 | 6,409.2 | 0.887 | 878 | +173 | 1,935 | 6 | −0.39 |

### Field inventory (2025 crop year)

| Field | Acres | 2025 crop | Soil score | Band | Peak NDVI |
| --- | --- | --- | --- | --- | --- |
| `ia-csb-1` | 873.0 | Soybeans | 77.4 | Fair | 0.86 |
| `ia-csb-2` | 731.3 | Corn | 74.4 | Fair | 0.90 |
| `ia-csb-3` | 661.9 | Soybeans | 68.8 | Fair | 0.93 |
| `ia-csb-4` | 648.1 | Soybeans | 72.9 | Fair | 0.87 |
| `ia-csb-5` | 604.1 | Soybeans | 61.6 | Fair | 0.92 |
| `ia-csb-6` | 595.7 | Soybeans | 71.8 | Fair | 0.82 |
| `ia-csb-7` | 595.3 | Soybeans | 52.8 | Watch | 0.92 |
| `ia-csb-8` | 579.6 | Corn | 72.0 | Fair | 0.88 |
| `ia-csb-9` | 565.9 | Soybeans | 57.3 | Watch | 0.87 |
| `ia-csb-10` | 554.3 | Soybeans | 70.6 | Fair | 0.91 |

---

## 3. The dashboard, section by section

### Header

Grower and farm name, field count, two dropdowns (crop year and field), and a
month slider. The year defaults to the latest; the field defaults to
`All fields`, which is the farm view described on this page; the slider defaults
to `Season`. Picking a field opens the drill-down section (see §5); moving the
slider to a month switches the page to that month's as-of view (see §4).

### Findings

Up to nine generated sentences in a fixed order: crop mix and acreage; best and
weakest soil score; the drainage note when every field shares one class; NDVI
range and grower mean with the coverage count, plus which fields fell below
their own multi-year mean; the soil–NDVI relationship in words; rainfall mean,
signed anomaly and 32 °C field-days, with a wet-season sentence when the year is
at least 50 mm above the mean; the top two or three actions; what separated the
fields this year with the measured spreads; and a coverage caveat if any layer
is missing. 2025 reads, in part:

> IA grower grew 8 soybeans, 2 corn across 10 fields (6,409 ac) in 2025.
> ia-csb-1 has the best soil health (77/100, fair); ia-csb-7 is lowest at 53.
> … Mar-Nov rainfall averaged 878 mm, +173 mm versus the 2021-2025 mean …
> **Top actions:** ia-csb-6 (check ponded low spots and tile outlets);
> ia-csb-7, ia-csb-9 (review drainage, pH, and organic matter).

Every number in these sentences comes from the same payload the charts draw, so
the prose cannot drift from the panels.

### KPI row

Five cards: fields and total acres; average peak NDVI; average March–November
rainfall with its signed anomaly; average soil score; and GDD with its anomaly.
No average is shown without the *n* it was computed from — a card reading
"0.89" always carries "10 of 10 fields" underneath.

With a month selected the row becomes the as-of row: fields; that month's
average NDVI (with its scene count); rain to date; GDD to date; hot days to
date. The last three carry their change against the multi-year average **at the
same date**, so "−14 mm" means behind by August, not behind for the year.

### Field map

The main map is a real interactive map: field polygons drawn by MapLibre over
Esri World Imagery raster tiles streamed at view time, so the imagery gets
sharper as you zoom instead of being fixed at build-time resolution. Fill is the
0–100 soil score on a red-to-green ramp (grey where SSURGO is absent) at 0.72
opacity, so the field texture still reads through the colour. Hover shows field
id, acres, crop, peak NDVI, and soil score.

Gestures are the ones a map should have: wheel or trackpad zoom, drag pan,
`+`/`-` buttons, and `Reset view` to fit every field. On a phone one finger
scrolls the page while two fingers move and zoom the map, with a one-line hint
under it. Clicking a polygon, choosing from the dropdown, or clicking a table
row frames that field on the map; `All fields` frames the farm again.

Three things about this are not obvious, and each of them was found by looking
at the page rather than by trusting the library:

- **Plotly cannot hover or click a map polygon.** MapLibre owns the pointer, so
  `plotly_click` and `plotly_hover` never fire for a map trace. Hit testing,
  hover, and the field labels are the page's own: a ray cast over the rings the
  traces already carry, an HTML tooltip, and HTML labels positioned from
  `map.project()`.
- **A Plotly colorbar costs a third of a phone's map.** The colorbar reserves
  about 100 px of plot width, which left roughly 240 px of imagery on a 340 px
  card. The scale is now a legend under the map, and MapLibre's own attribution
  became a caption for the same reason: on a phone it wrapped to two lines and
  covered the southern fields.
- **MapLibre does not draw vector layers on a `file://` origin.** The raster
  paints and the polygons silently vanish. So a downloaded copy deliberately
  gets the embedded mosaic instead — which is why that fallback was kept rather
  than deleted.

The fallback is the same field set over the mosaic embedded at build time,
projected to EPSG:3857 so shapes are not distorted by latitude. It is used for a
`file://` copy, for a browser without WebGL, and when a single-tile probe says
the imagery is unreachable — in which case the page says so in one line. It
still zooms (wheel, shift-drag box, buttons), pans, and resets; its imagery is
fixed and pixelates when magnified. That is a deliberate trade: no canvas
re-implementation of MapLibre, and a downloaded copy that is usable rather than
the poor relation.

In a month view the same polygons are recoloured by that month's mean NDVI on a
red-yellow-green ramp, grey for a field with no clear scene, and the legend
changes with them. Hover carries the month value, the number of clear scenes and
their dates, and the soil score. Nothing is re-fetched or re-projected: the page
restyles the traces it already has, which is why a month change costs no build
or network time. The camera also survives a crop-year change, because the zoom
belongs to the user, not to the redraw.

The drill-down keeps its own field zoom on an embedded per-field mosaic: ten
extra MapLibre instances would each hold a tile cache for one polygon at a time,
and the panel's job is a sharp still, not exploration.

### NDVI ranking and soil-vs-NDVI scatter

A horizontal bar chart of peak NDVI by field, ascending, with the peak date in
each label. Beside it, soil score against peak NDVI with markers scaled by
acres:

- Axes zoom to the data (minimum pad of 2 score points and 0.015 NDVI) instead
  of being pinned to 0–100 / 0–1, so a tight cluster is not a dot in a corner.
- Labels are placed per point from eight candidate slots to avoid collisions.
- The title states the relationship in words — "no clear relationship (n = 10)"
  unless |r| ≥ 0.4 — and the dashed OLS line appears only when |r| ≥ 0.4 and
  n ≥ 5. A flat line at r = 0 would imply a trend the data does not support.
- Below five fields the panel says the sample is too small to judge.

### Weather

Three stacked panels sharing a March–November x-axis: monthly rainfall bars with
the multi-year mean as a dotted line; monthly rainfall anomaly bars (blue wet,
orange dry, each labelled with its signed value); and cumulative GDD against the
multi-year mean. Values are the grower mean for the selected year versus the
2021–2025 mean. In a month view the selected month is shaded across all three
panels.

### Monthly NDVI by field

One line per field across the nine months, monthly means only, with
`connectgaps: false`: a month with no clear pass is a break in the line, not a
straight segment through it. Clicking a line selects that field. The caption is
explicit that a gap is missing evidence and that pass timing shifts the value.

### Soil components table

Every field sorted by score, with acres, score, band, and each component's raw
value, subscore, and weight, plus the dominant soil series. This table is
deliberately transparent: a reviewer can see that a field scored 77 because it
has high organic matter, not because of a black-box total. When every field
shares one drainage class the page adds a note saying so.

### Fields to watch

Ranked descending by risk. Columns: rank, field (acres underneath), crop, risk
0–100, dominant driver (`NDVI` / `Soil` / `None`), a one-line reason, and a
suggested action. A note above the table explains the model every year, and in a
wet year adds the ponding sentence. Flagged rows carry a `Ponding watch` pill;
the flag is advisory and does not change the risk number. A field with neither
NDVI nor soil is not ranked — it appears in the data-gap table instead.

### Data gaps and footer

Data gaps lists field, acres, and missing layers, and appears only when
something is missing. The footer records sources, generation time, and the
method note.

Every map polygon, NDVI bar, scatter point, monthly-NDVI line, and row in the
two tables is a click target: clicking one selects that field, which opens the
drill-down in §5 and highlights the field everywhere else.

---

## 4. Month-by-month view

The farm view answers "which field first" for a finished season. The month
slider answers "what did I know at the end of July". It runs from `Season`
(default) through March to November, with a `Play` button that steps one month
every 1.2 seconds.

The distinction is not cosmetic, so the page enforces three rules:

- **The map shows that month's own scenes.** If a field had no cloud-free pass
  in August, it is grey and its tooltip says "no clear scene in Aug". A value is
  never carried forward and never interpolated to fill the month.
- **Fields to watch use a through-month maximum and a through-month baseline.**
  The NDVI input is the highest scene mean from March 1 to that date; the
  baseline is the same figure in the field's other years, leave-one-out. A July
  number compared with a full-season mean would make every field look short.
- **Rain, GDD, and hot days are cumulative from March 1**, compared with the
  multi-year average **at the same date**. "−14 mm to Aug 31" means behind by
  the end of August, not behind for the year.

### 4.1 Map

Fields are recoloured in place by the month's mean NDVI on a red-yellow-green
ramp (the same "red is sparser" language as the soil score), grey for no scene,
with the legend switching to `Monthly NDVI` (0.1 bare soil to 0.9 full canopy).
The tooltip gives the value, the number of clear scenes and their dates, and the
soil score:

> **ia-csb-6** 596 ac · Soybeans — Aug NDVI 0.82 · 1 clear scene: Aug 28 —
> Soil score: 72 (fair)

August 2025 shows all ten fields between 0.82 and 0.91. March 2025 is the
instructive case: five fields had no clear pass at all, and the five that did
read 0.004–0.16 — bare soil, and two passes over snow, not crop.

### 4.2 Key numbers

The KPI row swaps to fields, average NDVI for that month (with its scene count),
rain to date, GDD to date, and hot days to date. For 2025 at August 31: 755 mm
(+174 mm vs the five-year mean to that date), 1,475 GDD (−14), 5 hot days
(−14.6 vs the mean). The NDVI card says "bare soil, not canopy" when the month's
average is below 0.30, because a thin April signal is normal and should not read
as a failing crop.

### 4.3 Fields to watch

Rebuilt per month from the same model — 60 % own-history NDVI shortfall, 40 %
soil deficit, the same ponding cap of three. Only the input horizon changes,
and the reason text says so:

> highest NDVI through Aug 31: 0.82 on 2025-08-28, −0.06 vs its own
> through-Aug 31 mean (0.88)

| Date | Top of the table | Reading |
| --- | --- | --- |
| Mar 31 | ia-csb-7, risk 100, driver `Soil` | No canopy yet; the soil score is the only signal that separates fields |
| Aug 31 | ia-csb-6, risk 53, `NDVI` + `Ponding watch` | Wet season, poorly drained, and below its own through-August mean |
| Oct 31 (2024) | ia-csb-5, risk 86, `NDVI` + `Ponding watch` | The wet-year case, still visible once the season closes |

**The bare-soil floor.** Two Iowa fields read 0.005 and 0.004 NDVI on 2025-03-06
— real Sentinel-2 means over snow. At the model's "0.08 below the mean is full
risk" scale, that ranked them as the worst fields on the farm in March, which is
nonsense. Scenes below 0.30 NDVI are therefore kept on the map and in the charts
but withheld from the risk input: the field is ranked on soil alone, and the
note names it. This is a floor on *interpretation*, not a change to the data.

### 4.4 Charts

The weather chart keeps its three panels and gains a shaded band on the selected
month. A new panel, **Monthly NDVI by field**, draws one line per field across
March–November with `connectgaps: false`: a month without a pass breaks the
line. In 2025 the March gap is visible for five of the ten fields, and
ia-csb-7's March point (0.004) sits alone at the bottom — the snow scene, shown
as measured and excluded from the ranking.

Findings, the peak-NDVI ranking, and the soil-vs-NDVI scatter stay full-season;
the line under the slider says so whenever a month is selected, so a reader
cannot mistake a season chart for an as-of one.

---

## 5. Field drill-down

The farm view answers "which field first". The drill-down answers "what is
happening in this field". Selecting a field — from the dropdown, a map polygon,
an NDVI bar, a scatter point, a monthly-NDVI line, or a table row — opens a
section directly under the field map; `All fields` closes it again and restores
the farm view exactly.

Selection is one shared state, so what is highlighted on the map is what the
tables and charts describe. The selected polygon gets a 5 px yellow outline and
the other fields fade to 0.3 opacity; the matching bar, scatter point, and
monthly line stay full strength while the rest pale; the matching row in each
table is tinted. Changing the year keeps the selection and the month, so a field
can be followed across seasons and across the season.

### 5.1 Header

Field id, acres, and crop, then pills: soil score and band, risk score and
driver, any ponding/monitor flag, and a missing-layer pill when a layer is
absent. Underneath, the same reason and suggested action the risk table carries,
so the drill-down cannot contradict the ranking.

For `ia-csb-6` in 2025: **soil 72 (fair)**, **risk 53 with an NDVI driver**,
**Ponding watch**, reason "peak NDVI 0.82 on 2025-08-28, −0.06 vs its own
multi-year mean (0.88); wet season and poorly drained soil point to ponding".

### 5.2 Season NDVI against the field's own history

Three lines: this year's scene means (green, with the measured dates), the
field's leave-one-out multi-year mean (dashed grey), and the farm mean for the
selected year (dotted). Peak is ringed and labelled.

Two honesty constraints shape this panel:

- **Interpolation, then clamping.** Scenes are irregular — at most about nine
  clear dates a year — so each year is interpolated onto a shared 7-day grid
  (41 points from March 1 to November 30). Outside a year's observed span the
  nearest value is held rather than extrapolated, so a flat segment means "no
  observation", not a plateau.
- **Leave-one-out baseline.** The dashed line is the mean of the field's *other*
  years, never the year on screen. A single odd year therefore cannot hide
  inside its own baseline — the same rule the risk model uses.

Reading it: `ia-csb-6` tracks the farm mean through June and July, then falls
below its own average in August, which is the shape the risk score is
responding to.

### 5.3 Field zoom

The polygon alone on its own embedded Esri mosaic, sharpened for field scale
(760 px tile budget, 12 % viewport padding), with a north arrow and a label
carrying field id, acres, and soil score. The polygon is **not** filled: at this
scale the imagery inside the boundary — tile lines, ponded spots, residue,
headlands — is the evidence, and a soil-colour wash would hide exactly what a
scout is looking for.

### 5.3a Inside the field

Everything above describes the field as a point. This panel describes it as a
place. It opens with the field and shows the field's own Sentinel-2 NDVI at the
source **10 m** resolution, clipped to the boundary, on one fixed grid — so a
pixel is the same spot in every scene of every year.

The map holds the satellite image underneath and the measurement on top. Four
layers sit on it:

| Layer | What it shows | How it is computed |
| --- | --- | --- |
| NDVI | The selected scene's pixels, cloud-masked | Red/NIR with the same L2A BOA offset the field-level numbers use; SCL classes 3/8/9/10/11 masked per pixel; the legend states this scene's own range and median |
| Zones | Below / near / above the field median | Each pixel against *that scene's* field median, ±10 %; acres, share, zone mean, and difference from the median |
| Multi-year | Weakness that recurs | Each year's peak scene, the same test, counted; 3+ of 5 years is "persistent", fewer than 3 clear years is grey |
| Soil units | SSURGO map units inside the field | Dissolved by `mukey`, clipped to the polygon, merged boundaries, labels with name, drainage class, and organic matter |

The scene picker lists every clear scene of the selected year, each with its
field median, and defaults to the year's peak — the same peak the field-level
ranking reports, so the two views cannot disagree about which scene represents a
year. Changing the crop year moves the picker to that year's peak and leaves the
multi-year layer alone, because it spans all five.

Three choices make the numbers trustworthy, and each cost something:

- **Weakness is relative, per scene.** A pixel is weak when it is more than 10 %
  below *that scene's* field median. A field that is uniformly mediocre reads as
  uniform instead of half broken, and a late season does not turn every pixel
  red. The price is that "weak" is not comparable across scenes; the zone table
  and the caption carry the median so the reader can see what it was measured
  against.
- **Clouds are a veil, not a zero.** A masked pixel shows a light grey veil in
  the NDVI and zone layers and carries no value at all. Averaging a cloud in as
  low NDVI is exactly the error this panel exists to avoid.
- **Persistence, not one bad year.** One year below the median is as often
  weather, a late pass, or a mosaic seam as it is soil. On this farm it is also
  the commonest state: 100 of 598 acres of `ia-csb-6` were weak once, 14 acres
  three or more times. The multi-year layer paints the 14.

**The notes read the layers against each other.** For each persistent zone they
name the position and acres ("north-west ~9 ac"), the shortfall, the recurrence
("in 4 of 4 years"), and whether the weakness concentrates on a soil map unit.
That last test is a comparison, not an overlap: a large unit always covers a
large zone, so the number that matters is the unit's share of persistent
weakness against the field's (3 % vs 2 % here — no concentration, and the note
says so). Every note ends with a suggested action, and the panel closes with the
caveat: 10 m pixels, cloud gaps, five years, association rather than cause.

**Export** writes the weak cells of the layer on screen as GeoJSON in EPSG:4326:
the scene's below-median cells, or the persistent ones. Adjacent cells are
merged into exact rectangles, so a variable-rate prescription or a sampling plan
follows the grid the analysis used. On `ia-csb-6` the persistent layer exports 63
areas totalling 13.8 ac; declared acres, the sum of feature acres, and the true
union area all read 13.8.

**The payload is one image per scene.** A lossless WebP carries three channels:

| Channel | Meaning |
| --- | --- |
| red | NDVI level 1-8, stretched over that scene's p2-p98; 0 = no value |
| green | zone at full precision: 0 none, 1 below, 2 near, 3 above |
| alpha | 255 measured, 120 inside the field without a usable pixel, 0 outside |

That is ~6 KB per scene, 2.5 MB for the farm's 408 scenes. The zones are
computed from the raw floats in Python, so the 8-bit display level never decides
a class — and the page paints all three layers from the one decode, which is why
switching layers is instant and why the panel works in a downloaded file.

Eight levels, not thirty-two: at 10 m the scene-to-scene noise is 0.02-0.03
NDVI, so finer steps would draw structure the measurement does not contain. The
page costs what it costs: the dashboard is 11.6 MB, 5.1 MB gzipped, up from 8.0.

### 5.4 Crop history

One row per CDL year: crop, peak NDVI, peak date, with the year on screen
marked. For `ia-csb-6`:

| Year | Crop | Peak NDVI | Peak date |
| --- | --- | --- | --- |
| 2021 | Soybeans | 0.90 | 2021-08-12 |
| 2022 | Corn | 0.91 | 2022-07-18 |
| 2023 | Soybeans | 0.88 | 2023-08-22 |
| 2024 | Corn | 0.82 | 2024-08-31 |
| 2025 | Soybeans | 0.82 | 2025-08-28 |

**Clicking a row switches the crop year** and keeps the field selected, which is
the fast path for "how did this field do the year before". Rows for years
outside the current build are greyed and not clickable, because switching to a
year with no page would strand the view.

### 5.5 Season weather

The field's own storyline for March 1 – November 30, drawn as three stacked
charts: daily rainfall, Tmax/Tmin with the 32 °C and 0 °C reference lines and
markers on hot and frost days, and cumulative GDD. Below them, metric chips
(rain total, heavy-rain days, hot days, frost days, GDD, hottest and coldest
day) and up to six threshold events — the rest are counted, so the caption stays
readable instead of becoming a wall of text.

This panel does not reimplement weather maths: it calls the Assignment 3
field-season storyline engine (`season_frame`, `cumulative_gdd`,
`window_metrics`, `detect_weather_events`), so a field-year here and its
storyline PNG agree on the rain total, the GDD curve, the frost dates, and the
heavy-rain days.

### 5.6 Monthly NDVI, rain, and GDD

A compact three-panel strip under the season weather chart: the field's own
monthly NDVI (gaps where no pass), monthly rain bars, and cumulative GDD. The
month selected on the slider is shaded. It answers the follow-up question a
drill-down invites — "which month did this field actually fall behind?" — without
leave the panel. For `ia-csb-6` in 2025, NDVI climbs 0.16 (April), 0.19 (May),
0.50 (June), 0.64 (July), 0.82 (August), then falls to 0.30 in September; March
has no pass.

### 5.7 Soil components against the farm average

Organic matter, pH, drainage, and AWC side by side with the farm average: raw
value, subscore, and the signed difference, plus a weighted-score row. For
`ia-csb-6`, organic matter 3.88 % scores 75.1 (−0.3 vs the farm), pH 7.15
scores 70.8 (+4.7), AWC 14.26 in scores 100 (+12.5), drainage is the farm's
single class, and the total is 72 against a farm average of 68. Drainage's farm
value is the modal class, not an averaged number that would mean nothing.

### 5.8 What the drill-down does not do

It does not change any number: risk, soil score, and findings are computed once
per year and shared by every panel. The pixel view adds layers but not a new
verdict: it locates a zone to walk, and the notes say "soil-test this before
treating it" rather than prescribing anything. It does not claim more precision
than the data has — see the limits in §7.

---

## 6. How the 0–100 soil health score is built

The score summarises SSURGO topsoil properties that drive corn and soybean
productivity. It ranks fields inside one grower. It is **not** a lab test, a
yield prediction, or a substitute for sampling.

```text
score = sum(w_i * s_i) / sum(w_i)
```

over the components that have data.

| Component | Weight | Subscore (0–100) | Why these anchors |
| --- | --- | --- | --- |
| Organic matter | 30 % | `100 × clamp((OM% − 0.5) / 4.5, 0, 1)` | 0.5–5 % spans degraded to high-functioning Corn Belt topsoil; above 5 % OM stops being limiting |
| pH | 30 % | `clamp(100 − 45 × abs(pH − 6.5), 0, 100)` | 6.5 is the centre of the 6.0–7.0 window where P, K, and micronutrients are most available; pH 5.0 or 8.0 scores zero |
| Drainage | 20 % | categorical table | SSURGO reports classes; poorly drained ground needs tile and delays spring fieldwork |
| Available water capacity | 20 % | `100 × clamp((AWC_in − 2) / 10, 0, 1)` | 2–12 in spans droughty sand to high-holding silt loam for a 1 m profile |

Drainage subscore table: well drained 100, moderately well drained 85, somewhat
excessively drained 70, somewhat poorly drained 65, excessively drained 55,
poorly drained 40, very poorly drained 20. Unknown drainage is *dropped*, not
scored as zero.

Bands: 80–100 Good, 60–79 Fair, 40–59 Watch, 0–39 Poor.

### Worked example — `ia-csb-1` (best field, 2025)

| Component | Raw | Subscore | Weight | Contribution |
| --- | --- | --- | --- | --- |
| Organic matter | 4.87 % | 97.1 | 30 % | 29.1 |
| pH | 7.22 | 67.5 | 30 % | 20.3 |
| Drainage | Poorly drained | 40.0 | 20 % | 8.0 |
| AWC | 13.82 in | 100.0 | 20 % | 20.0 |
| **Total** | | | | **77.4 → Fair** |

AWC saturates at 12 in, so 13.82 and 14.71 score the same 100 — the score ranks
fields on their limiting property, not their best one.

### What the score can and cannot distinguish here

All ten Iowa fields are Webster, poorly drained, with pH between 7.15 and 7.32.
Drainage therefore contributes an identical 8.0 points to every field, and the
ranking is driven by organic matter (2.75–5.46 %) and AWC (6.33–21.13 in). The
page says this explicitly instead of letting a reader infer that drainage was
tested and found equal.

Sensitivity: raising the drainage weight from 20 % to 40 % reorders fields whose
scores sit within about 5 points. That is why the components table exists — the
total is auditable, and the weights are constants in `soil_health.py`
(`WEIGHTS`, `DRAINAGE_SCORES`, anchors) so they can be tuned in one place.

---

## 7. Analytical interpretation

### Key patterns

**The rotation is real and mostly soy.** 2025 is 8 soybeans and 2 corn;
2024 was 8 corn and 2 soybeans; 2023 was 7 soybeans and 3 corn. The farm
alternates on a roughly two-year cycle, which is what makes a field-relative
NDVI baseline meaningful.

**Five years contains one dry stretch and two wet years.** 2022 (538 mm, −167)
and 2023 (547 mm, −158) were dry, with 29 and 36 field-days at or above 32 °C.
2024 (929 mm, +224) and 2025 (878 mm, +173) were wet, with only 3 and 6 hot
days. The 2024 average peak NDVI of 0.850 is the lowest of the five years —
consistent with excess water suppressing canopy on poorly drained ground rather
than with heat or drought.

**Soil and canopy are not correlated at this scale.** The soil-score-to-NDVI
correlation is −0.11 to −0.39 across years with n = 10, never reaching the 0.4
threshold, so the page reports "no clear relationship" and draws no trend line.
Ten fields on one soil series, in one county, in one weather regime, is simply
not a dataset where a soil–yield relationship would show up even if it existed.

### Healthiest field

`ia-csb-1` (873.0 ac, the largest) scores 77.4, the farm's best. It is carried by
4.87 % organic matter (97.1 subscore) and 13.82 in AWC, with pH 7.22 the main
drag. Its 2025 peak NDVI of 0.86 is mid-pack — it is the soil that is strong
here, not the canopy.

### At-risk fields

| Field | Score | Why it is flagged | Action |
| --- | --- | --- | --- |
| `ia-csb-7` | 52.8 | Lowest score; AWC 6.33 in (43.3 subscore, the only field under 70) plus 3.09 % OM | Review tile drainage and outlets, then pH and organic matter; retest P/K before the next crop |
| `ia-csb-9` | 57.3 | Second lowest; AWC 9.29 in and 2.83 % OM | Same soil review |
| `ia-csb-5` | 61.6 | Lowest organic matter on the farm (2.75 %) | Same soil review |
| `ia-csb-6` | — | Fell 0.06 NDVI below its own mean in both 2024 and 2025, and carries the ponding flag in 2025 | Walk ponded low spots and tile outlets after heavy rain |

`ia-csb-7` is the field to fix first: it has both the weakest soil and the second
highest risk score in 2023 and 2025. Note that its 2025 canopy was 0.92 — a good
NDVI year does not clear a soil limitation, which is exactly the case the
two-factor risk model exists to catch.

### Variables that mattered

Risk is `60 % NDVI shortfall + 40 % soil deficit`, each scaled inside the grower.

- **NDVI shortfall** compares a field against its own leave-one-out multi-year
  mean, so a good field in a good year still scores low. A 0.08 NDVI drop is
  full risk.
- **Soil deficit** compares a field against the grower's best soil score.
- **Weather is excluded.** All ten fields share a gridded product, so a rainfall
  term would move every field together. In 2023 the fields span 67 mm against a
  158 mm season anomaly — the weather signal is farm-wide, the risk question is
  field-level.

This is a relative ranking inside one grower, not an absolute rating, and the
page says so.

### Recommended actions

These fields are rain-fed. **No action in this dashboard ever suggests
irrigation** — an early version did, and it was wrong.

- **Wet years (2024, 2025):** walk ponded low spots, check tile outlets and
  intakes, and scout for stand loss before changing management. In 2024 the
  watch list is `ia-csb-5` (risk 85.7, −0.10 NDVI), `ia-csb-6` and `ia-csb-4`;
  in 2025 it narrows to `ia-csb-6`. Because a wet year pulls nearly every field
  below its own mean, only the three worst-affected fields get a ponding check
  and the rest are marked **Monitor** — otherwise the flag would cover the farm
  and mean nothing.
- **Soil-limited fields (every year):** tile drainage and outlets first, then pH
  and organic matter; retest P/K before the next crop. `ia-csb-7` and
  `ia-csb-9` top this list in all five years.
- **NDVI outliers:** scout for stand loss, disease, or late planting, and compare
  against the field's own multi-year NDVI curve before changing anything. In 2023
  that is `ia-csb-2` (−0.08, risk 64.9); in 2024–2025 it is `ia-csb-6`.

### Limitations

- **Shared weather.** Three grid cells, near-identical values. Field-level
  weather differences are interpolation, not measurement, and the dashboard
  never attributes a field's outcome to its own rainfall.
- **Uniform soil.** All ten fields are Webster, poorly drained, with a 0.17-unit
  pH range. The soil score's drainage term is constant here and cannot separate
  fields; the ranking leans entirely on organic matter and AWC.
- **Sparse NDVI.** At most about nine clear scenes per year, none daily. "Peak
  NDVI" is the best usable observation in a 92-day window, not a seasonal
  integral; a single cloudy August can move it. The drill-down curve is an
  interpolation on a 7-day grid, and its flat ends mean "no observation", not a
  measured plateau.
- **The drill-down does not add data.** It re-presents the same scenes, weather,
  soil, and CDL that the farm view uses. A prettier curve is not more evidence.
- **A 10 m pixel is still a mixture.** Within-field pixels at 10 m are one
  Sentinel-2 cell each, mixing soil, crop, row, and residue. The panel locates a
  zone worth walking; it does not replace walking it, and the notes say
  "soil-test this zone" rather than prescribing a rate.
- **Weakness is relative to that scene.** A pixel is judged against the field's
  own median for the same scene, not against an absolute NDVI. A field that is
  uniformly poor reads as uniform — which is the intended behaviour, and the
  reason the caption prints the median and range it was measured against.
- **Recurrence is five years, and five years is a sample.** The multi-year layer
  requires three of five; 2021 and 2023 were dry and 2024 wet, so a spot that is
  weak only in wet years needs two more wet years before its count is stable.
- **A month is a handful of passes, sometimes one.** A month with no clear pass
  is grey, not zero, and a single late pass reads lower than an early one even
  in a healthy field. Pass timing moves the monthly value as much as the crop
  does.
- **The month ranking is as-of, not a forecast.** In March it is a soil ranking
  because NDVI has no canopy signal yet; it improves as the season supplies
  scenes, and it can disagree with the full-season table — that disagreement is
  the point, not a bug.
- **The soil score is an index, not a lab test.** It comes from SSURGO survey
  data at map-unit scale, not from samples taken in these fields. It ranks
  fields for scouting priority; it does not measure this year's fertility. Any
  P/K decision still needs a soil test.
- **No yield, no economics.** CDL is a 30 m majority label, NDVI is canopy
  greenness, and neither supports a bushel or dollar claim.
- **Ten fields.** Correlations at n = 10 are descriptive only, which is why the
  scatter refuses to draw a trend line below |r| = 0.4.

---

## 8. AI usage documentation

### Tooling

Work was done in **OpenCode** with two agent modes:

- **Plan mode** for design: data contract, scoring model, page order, and the
  review checklist, discussed before any file was written.
- **Build mode** for implementation: package code, tests, docs, and the rendered
  dashboard.

**Model:** DeepSeek V4.1 Flash (free tier) via the `opencode` provider, used for
both modes. Model and mode are recorded here because they are part of the
provenance of the artifact, not incidental.

### What the AI produced

- The `grower_dashboard` package — 16 modules covering payload assembly, NDVI
  aggregation, weather summaries, the soil score, risk ranking, findings
  generation, figures, the embedded basemaps, the field drill-down, the NDVI
  curve maths, the month view, the within-field pixel analysis, the static-site
  publisher, and the HTML shell.
- 56 offline tests in `test_grower_dashboard.py` (118 total across the dashboard
  and pipeline suites).
- The subskill documentation: `GUIDE.md`, `references/methods.md`,
  `references/soil-health-score.md`, `references/dashboard-spec.md`.
- The rendered 11.6 MB dashboard for `ia-grower`, 2021–2025, with the drill-down,
  the month view, and the within-field pixel view.
- This document.

### What was reviewed and changed by hand

The model's first drafts were plausible and wrong in specific, checkable ways.
Each of these was caught by reading the rendered page or the payload, not by
trusting the summary:

| Problem | Fix |
| --- | --- |
| Risk model used weather as a scoring term, which made every field in a year move together | Reworked to 60 % own-history NDVI shortfall + 40 % soil deficit; weather demoted to context |
| Ponding flag fired on most fields in wet years | Capped at the three worst candidates by shortfall versus the year's median; the rest became `Monitor` |
| Suggested irrigation on rain-fed fields | Removed; actions now centre on tile outlets, ponded spots, and soil review |
| Crop label rendered as `[object Object]` in the fields-to-watch table | Fixed to render the crop name string |
| Header separators showed literal `&middot;` | Fixed entity rendering |
| Scatter pinned to 0–100 / 0–1, collapsing a tight cluster into a corner; labels overlapped | Data-zoomed axes with minimum padding, per-point collision-avoiding label slots, no trend line below \|r\| = 0.4 |
| Correlation stated as a finding when r was −0.11 | Reworded to "no clear relationship (n = 10)" |
| Drainage treated as a differentiator on ten identical Webster fields | Added the explicit "drainage does not separate fields" note |
| Drill-down zoom drew a solid green polygon that hid the field's own imagery | Removed the fill; the boundary, north arrow, and a score label carry the information instead |
| Click handlers were attached with `el.on(...)` before the first plot existed, so selection threw and the detail panel stayed blank | Switched to DOM `addEventListener("plotly_click", ...)`, which is what plotly emits |
| Plotly annotation rendered `&middot;` as literal text in the zoom label | Used the character itself in annotation strings, which are not parsed as HTML |
| Crop history showed only the years in the current build, so a one-year run had a one-row history | History always covers the five CDL years; years without a page are marked and are not click targets |
| Detail weather caption listed all fifteen threshold events | Capped at six, sorted worst-first, with the remainder counted |
| Month view ranked snow-covered fields (NDVI 0.005 on 2025-03-06) as the worst on the farm | Scenes under 0.30 stay on the map but leave the risk input; the note names the fields and says they are ranked on soil alone |
| Month band shaded July when August was selected | The weather chart has categorical month axes, so a date-coordinate band landed on the wrong month; bands are paper-referenced, one ninth per month |
| Slider labels collided (`SeasonMar`) and drifted from the thumb | Labels pinned to the ten thumb positions with `calc(8px + (100% - 16px) * i / 9)` |
| NDVI colorbar lost its tick labels after restyling | Tick values were still 0–100; the month view swaps `tickvals` with the range |
| Map polygon click did nothing unless you hit the outline exactly | A scatter trace hovers its points and outline, never the inside of a filled area; both maps now ray-cast the rings the traces carry |
| `+`/`-` worked but `Reset view` restored the panned view | Plotly mutates the range arrays it is handed, so the saved "designed" view had been overwritten; ranges are copied in and out |
| Twelve `Style is not done loading` errors on every load | Plotly adds its GeoJSON sources before MapLibre's style is ready; the first draw now installs the map and waits for `styledata` |
| Every crop-year change nudged the map zoom by 0.35 | The map was drawn at the design height and shrunk afterwards, so "preserve the bounds" applied twice; it is drawn at the card's size and the camera restored after each redraw |
| The map ignored the mouse wheel | Plotly turns MapLibre's own scroll handler off and zooms the camera itself, so the figure needs `scrollZoom: true` |
| A Plotly colorbar covered the map's right fifth on a phone | A colorbar reserves ~100 px of plot width; the scale is a legend under the map now, and MapLibre's attribution a caption (its overlay wrapped to two lines across the southern fields) |
| Two hover labels appeared at once | Plotly's own label drew under the page's tooltip; `hovermode` is off on the map figures |
| The within-field basemap drew nothing | contextily returns `extent` as (left, right, bottom, top), not (west, south, east, north); the payload now names each edge |
| Soil units claimed 1.9x their acres | Area was measured on the Web Mercator plane, which inflates by 1/cos^2(lat) — 88 % at 43 N; areas are geodesic now and the units sum to the field |
| The multi-year map painted the whole field | "Weak in 1 of 5 years" is nearly every pixel, so the layer looked uniformly broken; never-weak pixels are now transparent and the one-year wash is faint |
| A clouded pixel punched a hole to the basemap | Alpha 0 meant both "outside the field" and "inside but no value"; inside-but-unmeasured is now 120 and paints a veil |
| Every field wore a weak strip around its edge | The outer 10 m ring straddles the boundary, so it mixes crop and headland and reads low every year; that ring is excluded from the judgement (and still counted in the acres) |
| A crop-year change silently emptied the multi-year layer | Scene directories were only discovered for the years being rendered, so the other years had no peak scene to count |
| Zone acres and the export disagreed by 88 % | Same Mercator inflation, this time in the soil units; the pixel grid was already ground-metre and correct |

### How AI output was verified

- **Numbers re-derived from the payload.** Every figure quoted in this document
  and in the README (acres, NDVI, rainfall, anomalies, soil scores, correlations,
  crops, drill-down series) was read back out of the generated HTML payload
  rather than from the model's prose.
- **Rendered, not assumed.** The page was opened in headless Chromium and every
  section checked against `references/dashboard-spec.md`, including the
  drill-down: a field selected from the dropdown, from a table row, and from a
  map polygon; a crop-history click moving the year dropdown; and the farm view
  restored on `All fields`. The month view was checked at March (grey fields,
  snow scenes), August (all fields in canopy) and October 2024 (ponding case),
  with the Play button stepped forward and the season view restored byte-for-
  byte. Console and page errors were captured, not ignored.
- **Tests before claims.** The 56 dashboard tests and `./scripts/validate.sh`
  run before commits; the validator gates skill layout, provenance, forbidden
  paths, and asset policy.
- **Review-fix rounds recorded.** Four review rounds of corrections (the table
  above) are separate commits, so the change history shows what was caught and
  when.

The division of labour is the honest summary: the AI wrote code and prose fast
and got the structure right; a human decided what the numbers meant, which
claims were defensible, and which ones had to be deleted.

---

## 9. Reproducing it

```bash
export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime
cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"

"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m scripts.eda.grower_dashboard \
  --grower ia-grower \
  --years 2021-2025
```

Output: `$DATA_PIPELINE_DATA_ROOT/data-pipeline/shared/eda/grower-dashboard/ia-grower/`
— the HTML, a tidy per-field-year CSV, and a manifest recording inputs, QA, and
the exact command.

The rendered HTML is **not** committed to this repository. Generated outputs
outside skill example fixtures are excluded by [ASSET_POLICY.md](ASSET_POLICY.md);
the file is ~7.6 MB (payload 2.7 MB) and is expected to be regenerated at
runtime. See
[`reports/final-project/README.md`](reports/final-project/README.md) for where
the submission copy lives and how to rebuild it.

## 10. Where it is published

The page is served from **<https://dashboard.tillemafarms.com/>**: a generated
index at the root and one path per grower — the Iowa dashboard is
<https://dashboard.tillemafarms.com/ia-grower/>. Republishing after a rebuild is
one command from the repository root:

```bash
./scripts/publish-grower-dashboard.sh                 # every rendered grower
./scripts/publish-grower-dashboard.sh --grower ia-grower
./scripts/publish-grower-dashboard.sh --dry-run       # validate and stage only
```

The script is the whole release gate. It reads
`shared/eda/grower-dashboard/<grower>/`, refuses anything that would embarrass
the page — under 1 MB, no embedded payload, no embedded basemap (the map would
be black), a manifest for a different grower, QA not `pass`, or an HTML older
than its recorded build — then stages `index.html`, `robots.txt`, and
`<grower>/index.html` in a temporary directory and zips it. The zip goes to the
Dokploy application `dashboards-web` (project `dashboards`, Drop source, static
build) through `application.dropDeployment`; project, application, and domain
are created only when missing. After the deployment finishes it fetches `/` and
every `/<grower>/` over HTTPS and checks the status and byte count, so a deploy
that "succeeded" but serves a 404 fails the command.

Nothing generated enters the repository: not the HTML, not the staged site, not
the zip. Credentials live in `~/.config/my-farm-advisor/publish.env` (mode
`600`): `DOKPLOY_URL`, `DOKPLOY_API_KEY`, and optionally `DASHBOARD_HOST`,
`DASHBOARD_PROJECT`, `DASHBOARD_APPLICATION`. The site is public; `robots.txt`
keeps it out of search indexes, which is courtesy, not access control. A
private grower goes behind Cloudflare Access on its path.

**On a phone.** Below 760 px the page stacks: KPI cards two-up, the month
slider full width with Play beside the as-of caption, wide tables scrolling
inside their card, and chart titles wrapped or shrunk. The maps are the part
worth knowing about: Plotly's `scaleanchor` holds the x range and *grows* the y
range as a map gets narrower, so at 700 px the farm was already zoomed out
twice over and a phone rendered ten fields as a thumbnail inside a 780 px empty
frame. The page now captures each map's designed ranges before Plotly can
mutate them and re-derives the height from the plot width, so the fields keep
their true shape at every width. The map is therefore short on a phone — it is
an overview, and the dropdown, table rows, and charts are the reliable way to
pick a field there.

Method details: [`references/methods.md`](my-farm-advisor/eda/eda-grower-dashboard/references/methods.md),
soil formula: [`references/soil-health-score.md`](my-farm-advisor/eda/eda-grower-dashboard/references/soil-health-score.md),
page contract: [`references/dashboard-spec.md`](my-farm-advisor/eda/eda-grower-dashboard/references/dashboard-spec.md).
