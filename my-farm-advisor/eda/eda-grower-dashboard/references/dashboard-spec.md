# Dashboard spec - grower dashboard

One HTML file per grower. Self-contained, interactive, readable at 1280 px.

## Page order

1. Header: grower, farm, field count, crop-year dropdown (2021-2025).
2. Findings: up to nine generated sentences.
3. KPI row: five cards.
4. Field map.
5. NDVI ranking and soil-vs-NDVI scatter, side by side.
6. Weather: three stacked panels.
7. Soil components table.
8. Fields to watch table.
9. Data gaps table (hidden when empty).
10. Footer: sources, generation time, method note.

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

- Field polygons drawn as filled SVG traces over an Esri World Imagery mosaic
  that is embedded as a PNG data URI at build time (projected to EPSG:3857, so
  shapes are undistorted). No tiles load at view time.
- Fill: soil score 0-100 on a red-to-green ramp; fields without SSURGO are
  grey (`z = -1` sentinel, colorbar starts at 0).
- Hover: field id, acres, crop, peak NDVI, soil score.
- Fill opacity 0.72 with a 1 px white outline so boundaries stay legible over
  imagery.
- Centre and zoom derived from the grower bounding box.
- If the build cannot fetch tiles, the map degrades to polygons on a plain
  background and says so. The rendered page itself never needs the network.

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

One `<select>` with the available years. Changing it re-renders four Plotly
figures and three tables from the embedded payload; no page reload, no fetch.

## Review checklist

- All four figures render for every year.
- KPI notes show n for NDVI and soil.
- Map hover shows all five attributes.
- Findings mention the same numbers as the tables.
- No absolute paths, no `<script src=...>`, no data files referenced.
- Grey map fill is explained in the section subtitle.
- Field labels do not collide at county scale.
- Scatter labels do not collide, and its axes are zoomed to the data.
- No literal `&middot;` in header text, no `[object Object]` in Crop.
- Positive anomalies carry a `+` sign.
- No action mentions irrigation.
