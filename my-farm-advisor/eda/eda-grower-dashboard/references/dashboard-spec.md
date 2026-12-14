# Dashboard spec - grower dashboard

One HTML file per grower. Self-contained apart from live imagery tiles, which
degrade to the embedded mosaic when they are unavailable. Interactive, readable
at 1280 px and usable at 390 px.

## Page order

1. Header: grower, farm, field count, crop-year dropdown, field dropdown
   (`All fields` = the farm view), month slider (`Season` + Mar-Nov, Play
   button), scope line, coverage note.
2. Findings: up to nine generated sentences.
3. KPI row: five cards.
4. Field map.
5. Field detail — hidden until a field is selected (section below).
6. NDVI ranking and soil-vs-NDVI scatter, side by side.
7. Weather: three stacked panels.
8. Monthly NDVI by field.
9. Soil components table.
10. Fields to watch table.
11. Data gaps table (hidden when empty).
12. Footer: sources, generation time, method note.

## KPI cards

| Card | Value | Note under the value |
| --- | --- | --- |
| Fields | count | total acres |
| Avg peak NDVI | mean of fields with NDVI | `n of N fields` |
| Avg rainfall | Mar-Nov mean across fields | anomaly vs multi-year mean, signed (`+173 mm`) |
| Avg soil score | mean of fields with soil | `n of N fields` |
| GDD | grower mean Mar-Nov total | anomaly vs multi-year mean, signed |

Never show an average without its n.

## Map

Two renderings of one field set, chosen before the first draw. Both draw the
same polygons, the same colours, the same hover text, and the same click
targets; only the imagery differs.

**Tile map (default).** `scattermap` traces over keyless Esri World Imagery
raster tiles, streamed at view time, so the imagery sharpens as the user zooms.
MapLibre draws the polygons, which means Plotly never sees the pointer: hit
testing, hover, and labels are the page's own (see below).

- Fill: soil score 0-100 on a red-to-green ramp, 0.72 so imagery stays
  readable; 2.4 px white outline. In a month view the fill becomes the binned
  monthly NDVI ramp, with grey for "no clear scene".
- Gestures: wheel/trackpad zoom, drag pan, `+`/`-` buttons, `Reset view`, and on
  touch two fingers to move and zoom while one finger scrolls the page.
- Selecting a field — dropdown, table row, or polygon — frames that field;
  `All fields` frames the farm. A selection from the map zooms but does not
  scroll, because the user is already looking at it.
- The camera lives in the layout with `uirevision` plus an explicit restore
  after each redraw, so changing the crop year cannot throw away the user's
  zoom. The map is drawn at the size of its card: reacting at the design height
  and shrinking afterwards inflated the zoom by ~0.35 per year change.
- Hover is an HTML tooltip positioned inside the card, and field labels are HTML
  positioned from `map.project()` with a greedy de-clutter. MapLibre's own
  attribution control is removed and the credit moves to a caption under the
  map, where it cannot cover the southern fields on a 340 px screen.
- The colour scale is a legend under the map, not a Plotly colorbar: a colorbar
  reserves ~100 px of the plot width, which on a phone left ~240 px of imagery.

**Embedded map (fallback).** The same polygons as Plotly scatter traces over
the Esri mosaic embedded at build time, in EPSG:3857 so shapes are undistorted.
It is used when the page is opened from `file://` (MapLibre's GeoJSON worker
never runs on a file origin — the raster would paint and the fields would
silently vanish), when WebGL is absent, and when a one-tile probe shows the
imagery is unreachable. It still zooms (wheel, box zoom via shift-drag, buttons),
pans, and resets, so a downloaded copy is usable rather than the poor relation;
its imagery is fixed and pixelates when magnified, and the page says so.

- `hoveron: "fills"` on every trace: a scatter trace hovers its points and
  outline, not the inside of a filled area, so without it only the boundary
  answers a click.
- Hit testing is the same ray cast as the tile map, in projected metres.

Both: hover carries field id, acres, crop, peak NDVI, soil score; `hovermode` is
off so Plotly's own hover label cannot sit under the page's tooltip.

## NDVI ranking

Horizontal bars, ascending, one per field with NDVI. Value label includes the
peak date. X range 0-1.05.

## Soil vs NDVI

Scatter of soil score against peak NDVI. Marker size scales with acres and every
point is labelled with its field id.

- Axes **zoom to the data**, with a minimum pad of 2 score points and 0.015
  NDVI so one field or a tight cluster does not collapse the plot. They are not
  pinned to 0-100 / 0-1.
- Labels are placed per point from eight candidate slots so field names do not
  collide; markers are drawn first, labels avoid them.
- The title states the relationship in words, e.g.
  `Soil score vs peak NDVI: no clear relationship (n = 10)`.
- A dashed OLS line appears only when `|r| >= 0.4` and `n >= 5`. A flat line at
  `r = 0` would imply a trend the data does not support.
- Below five fields the panel says the sample is too small to judge.

## Weather

Three shared-x panels over Mar-Nov:

1. monthly rainfall bars with a dotted multi-year mean line;
2. monthly rainfall anomaly bars, blue for wet, orange for dry, labelled with
   their signed value (`+121`, `-47`); a bar rounding to zero gets no label;
3. cumulative GDD line with the multi-year mean.

Values are the mean across the grower's fields for the selected year, compared
with the mean of 2021-2025.

## Soil components table

Rows: every field, sorted by score. Columns: field, acres, score, band
(Good/Fair/Watch/Poor/No data), organic matter, pH, drainage, AWC, dominant
soil. Each component cell shows the raw value, its subscore, and its weight.
Fields without SSURGO show `-` and the "no data" band.

A note under the table is generated when every field shares one drainage class.
For this Iowa grower: all ten fields are Webster, poorly drained (typically
tile-drained), so drainage is identical and cannot separate fields; organic
matter, pH, and AWC drive the differences. The note is omitted for a grower with
mixed soils.

## Fields to watch

Ranked descending by risk. Columns: rank, field (acres underneath), crop, risk
0-100, dominant driver (`NDVI`, `Soil`, `None`), one-line reason, suggested
action. Only fields with at least one of NDVI or soil appear. Crop is a name,
never a nested object.

A note above the table explains the model every year: risk compares each field
with its own multi-year NDVI mean and with the grower's soil scores, weather is
not scored because fields share it, and the fields are rain-fed. In a wet year
the note adds that poorly drained fields below their own NDVI mean carry a
`Ponding watch` flag.

A flagged row shows a `Ponding watch` pill beside its driver. A flag is
advisory; it does not change the risk number.

## Data gaps

Field, acres, missing layers. Present only when at least one field is missing
NDVI or soil. This table is the reason a field is absent from the ranked panels.

## Field detail

Hidden until a field is selected; `All fields` restores the farm view. Placed
directly under the field map, because the map is the main click target.

1. **Header** — field id, acres, crop, a soil-score pill with its band, a risk
   pill with its driver, any `Ponding watch` / `Monitor` pill, a missing-layer
   pill when a layer is absent, then the reason and the suggested action.
2. **NDVI curve** — this year's scene means, the field's leave-one-out
   multi-year mean (dashed), and the farm mean for the selected year (dotted).
   Y axis fixed 0-1. Scene points carry the measured value; the dashed and
   dotted lines are interpolated on a 7-day grid and clamped outside each
   year's scene span.
3. **Field zoom** — one polygon, no fill, white outline, its own embedded
   mosaic, north arrow, and a label with field id, acres, and soil score.
   No fill is deliberate: the imagery inside the boundary is the point.
4. **Crop history** — five rows (one per CDL year): crop, peak NDVI, peak date.
   The current year is marked. A row is a click target only when that year has
   a page in this run; otherwise it is greyed and labelled not built.
5. **Season weather** — three stacked charts over the 275-day window: daily
   rain, Tmax/Tmin with 32 C and 0 C reference lines and hot/frost day
   markers, and cumulative GDD. Metric chips below (rain, heavy-rain days, hot
   days, frost days, GDD, hottest and coldest day), then up to six threshold
   events with a count of the rest.
6. **Soil components vs farm average** — organic matter, pH, drainage, AWC:
   field raw, field points, farm raw, farm points, and the signed difference,
   plus a weighted-score row. Drainage's farm value is the modal class.
7. **Inside the field** — the 10 m pixel view described below.

## Inside the field

The drill-down's curves answer "how did this field do"; this panel answers
"where". It sits between the field zoom and the crop history and is the only
part of the page that is not a Plotly figure.

**Frame.** A square, north-up Web Mercator box around the field: 6 % padding,
cells sized at `10 / cos(lat)` projected metres so one cell is 10 m on the
ground. Every scene of every year is resampled onto that one grid with nearest
neighbour, so "this pixel, that pixel" means the same place in 2021 and 2025.
The outer cell ring is excluded from the judged area: a 10 m cell that straddles
the boundary is a mixture of crop and headland and reads low every year, which
would ring every field with an artificial weak strip.

**Payload.** One WebP per scene, lossless, carrying three channels:

| channel | meaning |
| --- | --- |
| red | NDVI level, 0 = no value, 1-8 stretched over the scene's own p2-p98 |
| green | zone at full precision: 0 none, 1 below, 2 near, 3 above |
| alpha | 255 measured, 120 inside the field but no usable pixel, 0 outside |

Eight levels, not thirty-two: at 10 m the scene-to-scene noise is about
0.02-0.03 NDVI, so finer steps would draw structure the measurement does not
have. Zones are computed from the raw floats in Python, so the display ramp
never decides a class. Lossless WebP keeps this at ~6 KB per scene (~2.5 MB for
the farm's 408 scenes). The basemap, the soil boundaries, and the multi-year
layer ride along in the same record, stored once under `meta.fieldpixels`
because the overlays do not change with the year dropdown — only the default
scene does.

**Layers.**

1. **NDVI** (default) — the selected scene clipped to the polygon, cloud-masked
   per pixel from the SCL classes 3/8/9/10/11, over Esri World Imagery. The
   legend states the scene's own range and field median, because the ramp is
   stretched per scene: the same green means a different NDVI in June and
   August, and the legend is the only honest way to say so.
2. **Zones** — each pixel against *that scene's* field median: more than 10 %
   below, within 10 %, more than 10 % above. The table gives acres, share of
   field, zone mean NDVI, and the signed difference from the median.
3. **Multi-year** — each year's peak scene, the same weak test, counted. The
   colour names the count (1 to 5 years). Pixels with fewer than three clear
   years are grey: not evidence. Pixels never weak are left transparent, so the
   imagery and the soil boundaries still show — a wash over the whole field would
   say nothing about where the weakness is.
4. **Soil units** (toggle, on by default) — SSURGO map units clipped to the
   field, dissolved by `mukey`, drawn as one merged boundary network with a dark
   line in a light casing. Labels carry name, drainage class, and organic matter;
   only units over 5 ac are labelled, six of them on a desk and three on a phone.

**Notes.** Built from the three layers compared with each other: zone location
(south-west, central), acres, mean shortfall, recurrence ("in 4 of 5 years"),
and whether the weakness concentrates on one map unit — `unit weak %` against
`field weak %`, not mere overlap, because a big unit always covers a big zone. A
four-acre zone is reported as too small to read a soil pattern from. Each note
ends with a suggested action, and one caveat paragraph closes the panel.

**Export.** Downloads the weak cells currently shown as a GeoJSON
FeatureCollection in EPSG:4326: the selected scene's below-median cells, or the
persistent cells in the multi-year layer. Runs of adjacent cells are merged into
exact rectangles, so the geometry is the analysis grid rather than a smoothed
contour implying precision the pixels do not have. Properties name the field,
the layer, the scene or year span, the threshold, the cell size, the acres, and
the method. Declared acres, the sum of feature acres, and the true union area
agree to a tenth of an acre.

## Findings

Generated per year, in this order:

1. crop mix and acreage;
2. best and weakest soil score;
3. the drainage note, when every field shares one class;
4. NDVI range and grower mean with coverage count, plus which fields fell below
   their own multi-year mean;
5. the soil-NDVI relationship, worded as "no clear relationship (n = 10)" unless
   `|r| >= 0.4`;
6. rainfall mean, signed anomaly, and 32 C field-days, plus the wet-season
   sentence when the year is at least 50 mm above the mean;
7. **top actions**: the two or three highest-risk fields and what to do, grouped
   when several fields share one action;
8. **what mattered most**: which variables separated these fields this year,
   with the measured spreads;
9. coverage caveat, when any layer is missing.

## Interaction

Two `<select>` controls (crop year, field) and one month `<input type="range">`
with a Play button. Changing any of them re-renders the figures and tables from
the embedded payload; no page reload, no fetch.

Selection is shared across the page. A click selects a field from:

- any polygon on the field map;
- a bar in the NDVI ranking;
- a point in the soil-vs-NDVI scatter;
- a line or marker in the monthly NDVI chart;
- a row in the soil components table or the fields-to-watch table;
- the field dropdown.

The selected field is highlighted everywhere: a 5 px yellow outline on the map
with the other fields dimmed to 0.3 opacity, a full-strength bar or marker in
the charts, a full-strength line in the monthly chart, and a tinted row in both
tables. `All fields` clears it.

Clicking a crop-history row switches the crop year and keeps the field
selected, so the detail panels re-render for that season and the year dropdown
follows. Changing the year any other way keeps the selected field and month too.

A field with no NDVI or no weather for the selected year still opens; the
affected panel shows a sentence naming what is missing instead of an empty
chart.

## Month view

`Season` is the leftmost slider stop and the default; the farm view is byte-for-
byte the full-season page. Months run Mar-Nov; `Play` steps one month every
1.2 s and stops at November.

In a month view:

- **Key numbers** swap to: fields, average NDVI *that month*, rain to date, GDD
  to date, hot days to date. The last three carry the change against the
  multi-year average computed at the same date. A to-date average is never a
  full-season mean.
- **Field map** recolours polygons by that month's mean NDVI on a red-yellow-
  green ramp, with grey for a field with no clear scene that month. The
  colorbar retitles to `Monthly NDVI` with 0.1-0.9 ticks. Hover shows the value,
  the scene count, the scene dates, and the soil score. The section subtitle
  names the month and the grey rule.
- **Fields to watch** is rebuilt from data available through the month end:
  highest NDVI from March 1 to that date, against the field's leave-one-out
  through-month baseline, same weights and ponding cap. The reason reads
  "highest NDVI through Aug 31: ..." and the note opens with the scope.
- **Weather** keeps its three panels and gains a shaded band on the selected
  month.
- **Monthly NDVI by field** is a new chart: one line per field, one point per
  month, `connectgaps: false` so a missing pass is a visible gap. The band is
  drawn here too.
- **Field detail** gains a monthly strip (NDVI, rain, cumulative GDD) with the
  selected month shaded, and its header/reason follow the as-of ranking.

Below `CANOPY_FLOOR = 0.30` a scene is soil, residue, snow, or water, not
canopy. Such scenes stay on the map and in the monthly chart but are withheld
from the risk input; the note lists the affected fields and says they are ranked
on soil alone.

Findings, the peak-NDVI ranking, and the scatter stay full-season; the scope
line under the slider says so whenever a month is selected.

## Responsive contract

The page is used on a phone in a truck as often as on a desk, so the layout
must not assume a wide window:

- **No horizontal page scroll at 320–430 px.** Wide tables scroll inside their
  own card (`.table-wrap`), never the page.
- **Stacked cards.** KPI cards go two-up below 760 px and three-up below
  1100 px; the two-column panels and the three-month detail strip become one
  column.
- **Controls.** The month row becomes a grid: label and `Play` on one line, a
  full-width slider beneath, then the as-of caption. The caption may wrap; it
  must never widen the page (its column is `minmax(0, 1fr)`).
- **The tile map takes its height from the card.** `mapHeight()` keeps it
  between 300 and 620 px, so the map is neither a letterbox nor a strip; there
  is no aspect arithmetic because MapLibre owns the projection.
- **The fallback map keeps its true aspect.** Plotly's `scaleanchor` holds the x
  range and grows the y range as the map narrows, which zooms a phone map out to
  a thumbnail in a tall empty frame. The renderer captures each map's designed
  ranges before the first Plotly call and re-derives the height from the plot
  width on load and on resize. A phone map is therefore short.
- **Charts reflow.** Heights shrink below 760 px, axes get `automargin`, long
  titles wrap at the colon, scatter bubbles scale down, and the weather legend
  moves below the month axis so it cannot sit on the first panel title.
- **Legend and attribution never cover the map.** The colour scale is a legend
  under the map and the provider credit a caption under that; MapLibre's own
  attribution overlay is removed because on a 340 px map it wraps to two lines
  across the southern fields. On a phone the fallback map drops its
  bottom-left caption (the section heading says it) and keeps the credit.
- **Map controls are thumb-sized.** `+`, `-`, and `Reset view` are at least
  34 px on a desk and 38 px on a phone, with `aria-label`s.
- **Touch is cooperative.** One finger scrolls the page; two fingers move and
  zoom the map, and a one-line hint under the map says so.

## Review checklist

- All four figures render for every year.
- KPI notes show n for NDVI and soil.
- Map hover shows all five attributes.
- Findings mention the same numbers as the tables.
- No absolute paths, no `<script src=...>`, no data files referenced.
- Grey map fill is explained in the section subtitle.
- Field labels do not collide at county scale.
- With no field selected the page matches the pre-drill-down layout exactly.
- Selecting a field fills every detail panel, and clearing it hides the section.
- A crop-history click moves the year dropdown to the same year.
- `Season` reproduces the full-season page: soil fills, soil colorbar, season
  KPIs, full-season risk rows, no bands.
- In a month view the map has grey fields only where the payload says
  `null` — never for a field that has a scene.
- The month band sits on the selected month in the weather chart, the monthly
  NDVI chart, and the detail strip.
- Rain/GDD/hot-day deltas use the multi-year average at the same date.
- Scatter labels do not collide, and its axes are zoomed to the data.
- No literal `&middot;` in header text, no `[object Object]` in Crop.
- Positive anomalies carry a `+` sign.
- No action mentions irrigation.
- At 390 px wide: no horizontal scroll in `Season`, in any month view, or with
  a field selected; the map fills the card and keeps the fields' true shapes.
- The map zooms by wheel, drag, pinch, and buttons; `Reset view` fits every
  field again; a field click selects it and frames it; `All fields` frames the
  farm.
- Opened from `file://`, the map is the embedded mosaic, and it still zooms,
  pans, and resets.
- With the imagery blocked, the page falls back to the embedded mosaic and says
  so in one line.
- The pixel panel opens on the year's peak scene, and its picker lists that
  year's clear scenes with the peak marked.
- Switching the crop year moves the picker to that year's peak and leaves the
  multi-year layer unchanged.
- Cloud-masked pixels read as a veil, never as low NDVI; the caption carries the
  cloud percentage.
- The zone acres add up to the mapped field, and the zone means bracket the
  median.
- The multi-year layer is transparent where nothing was weak, grey where fewer
  than three years were clear, and 1-5 year counts in between.
- Soil labels do not collide, none hangs outside the map, and the units' acres
  sum to the field.
- The export opens as valid GeoJSON in EPSG:4326, its features do not overlap,
  and its acres match the table.
- At 390 px the pixel map is square and full-width, three soil labels at most,
  and no horizontal scroll.
