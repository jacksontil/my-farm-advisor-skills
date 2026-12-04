# Dashboard spec - field-season storyline

One PNG per field-year. Static, self-contained, readable at 1200 px wide.

## Canvas

| Property | Value |
| --- | --- |
| Figure size | 11.5 × 14.4 in |
| DPI | 160 |
| Layout | 5 rows: NDVI, precipitation, temperature, GDD, caption |
| Date axis | Mar 1 - Nov 30, shared, monthly ticks |
| Font | DejaVu Sans (matplotlib default) |

## Title block

- Line 1: `<field_id> | <year> | <crop>` in bold.
- Line 2: `<county> County, <state> · <area> ac · CDL dominant class <purity>% (<source>) · Mar 1 - Nov 30`.

## Panel A - Sentinel-2 NDVI

- Green line with scene markers (one point per usable scene).
- Shaded band from P10 to P90 of the field's polygon pixels.
- Y axis 0-1, label `NDVI (unitless)`.
- Callout: peak value and date.
- Callout: steepest post-peak decline, labelled with the before/after values.

## Panel B - daily precipitation

- One bar per day, 1.1-day width, blue.
- Y label `Precipitation (mm/day)`, y limit 1.28× the maximum.
- Callouts: the two heaviest days at or above the heavy-rain threshold, staggered
  vertically so the boxes do not collide.
- Legend names the threshold.

## Panel C - temperature and extremes

- Tmax line (orange-red), Tmin line (light blue).
- Shaded band where Tmax ≥ hot-day threshold (default 32 °C).
- Shaded band where Tmin ≤ 0 °C.
- Dotted reference line at the hot-day threshold; dashed line at 0 °C.
- Callouts: hottest day, last spring frost, first fall frost.
- Y label `Temperature (°C)`.

## Panel D - cumulative GDD

- Step line, orange, accumulating from Jan 1.
- Light band from May 1 to Sep 30 (the Assignment 2 reconciliation window).
- Dashed vertical line at Sep 30.
- Callout inside the band: `May 1-Sep 30 window: <n> GDD`.
- Corner box: `Mar 1-Nov 30 total: <n> GDD`.
- Y label `Cumulative GDD (°C·day)`.

## Caption

Three to four sentences, built only from measured values:

1. Season precipitation, heavy-rain count, heaviest day.
2. Hot days at or above the threshold and the hottest day.
3. Longest May-Sep dry spell.
4. NDVI peak and the last scene value.

A non-breaking space keeps numbers and `°C` on the same line.

## Footer

One small grey line: data sources, GDD base/cap, and the NDVI masking note.

## Colors

| Element | Hex |
| --- | --- |
| NDVI | `#2E7D32` |
| Precipitation | `#0072B2` |
| Tmax | `#D55E00` |
| Tmin / frost | `#56B4E9` |
| GDD | `#E69F00` |

This is the repository's colour-blind-safe family; do not introduce a second
palette for the same variables.

## File naming

```text
<field>_<year>_season.png
events/<field>_<year>_events.json
events/<field>_<year>_events.csv
```

## Review checklist

- All four panels have data; no blank axes.
- Axis labels carry units.
- Callouts do not overlap each other or the axis frame.
- Caption numbers match the events JSON summary.
- May-Sep GDD in the panel equals the same field-year in the Assignment 2
  `weather_field_year.csv`.
- The image is legible at 1200 px wide.
