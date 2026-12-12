# Dashboard spec - grower dashboard

One HTML file per grower. Self-contained, interactive, readable at 1280 px.

## Page order

1. Header: grower, farm, field count, crop-year dropdown (2021-2025).
2. Findings: 3-6 generated sentences.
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
| Avg rainfall | Mar-Nov mean across fields | anomaly vs multi-year mean |
| Avg soil score | mean of fields with soil | `n of N fields` |
| GDD | grower mean Mar-Nov total | anomaly vs multi-year mean |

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

Scatter of soil score (x, 0-100) against peak NDVI (y, 0-1). Marker size scales
with acres. Text label is the field id. Dashed OLS line when n >= 2. Title
carries `r` and `n`. With fewer than two scored fields the panel shows points
without a trend line.

## Weather

Three shared-x panels over Mar-Nov:

1. monthly rainfall bars with a dotted multi-year mean line;
2. monthly rainfall anomaly bars, blue for wet, orange for dry;
3. cumulative GDD line with the multi-year mean.

Values are the mean across the grower's fields for the selected year, compared
with the mean of 2021-2025.

## Soil components table

Rows: every field, sorted by score. Columns: field, acres, score, band
(Good/Fair/Watch/Poor/No data), organic matter, pH, drainage, AWC, dominant
soil. Each component cell shows the raw value, its subscore, and its weight.
Fields without SSURGO show `-` and the "no data" band.

## Fields to watch

Ranked descending by risk. Columns: rank, field (acres underneath), crop, risk
0-100, dominant driver, one-line reason, suggested action. Only fields with at
least one of NDVI or soil appear.

## Data gaps

Field, acres, missing layers. Present only when at least one field is missing
NDVI or soil. This table is the reason a field is absent from the ranked panels.

## Findings

Generated per year, in this order:

1. crop mix and acreage;
2. best and weakest soil score;
3. NDVI range and grower mean with coverage count;
4. soil-NDVI correlation, when n >= 3;
5. rainfall mean, anomaly, and 32 C field-days;
6. coverage caveat, when any layer is missing.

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
