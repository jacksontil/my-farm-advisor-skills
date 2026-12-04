# Methods - field-season storyline

## GDD

Capped-average method, the US Corn Belt convention:

```text
Tmax' = min(Tmax, cap)
Tmin' = min(Tmin, cap)
GDD   = max(0, (Tmax' + max(Tmin', base)) / 2 - base)
```

Defaults: base 50 °F (10 °C), cap 86 °F (30 °C). The CLI takes Fahrenheit and
converts once; the JSON records both.

Cumulative GDD accumulates from Jan 1 through Nov 30, so the March value of
the plotted curve is not artificially zero and the series matches standard
crop reporting.

The **May 1 - Sep 30 total** is computed independently over that window, not
as a difference of cumulative values, so it matches Assignment 2 exactly.

## Season window

Mar 1 - Nov 30 (275 days). It matches the Sentinel acquisition season
(months 3-11) and captures spring and fall frost. Assignment 2's May-Sep
window is reported separately for reconciliation.

## Weather metrics

- precipitation: daily sum of `PRECTOTCORR`, mm;
- mean temperature: mean of `T2M`, °C;
- hot days: days with `T2M_MAX >= 32 °C` (configurable);
- frost days: days with `T2M_MIN <= 0 °C`;
- heavy-rain days: days with precipitation `>= 25 mm` (configurable).

## NDVI

Per scene: mean, P10, P90, min, max of the polygon-masked NDVI values.

The P10-P90 band is a field-heterogeneity band, not a confidence interval: a
large spread means parts of the field are bare, drowned, or masked.

Scenes with less than 35 % usable polygon pixels are dropped. This prevents a
mostly cloud-covered scene from producing a noisy point that looks like a real
NDVI collapse.

The L2A BOA offset is applied per scene year:

| Scene year | Offset |
| --- | --- |
| 2021 and earlier | 0 |
| 2022 and later | −1000 (processing baseline 04.00) |

This correction is the reason the dashboard's peaks (~0.85-0.93) are higher
than the stored `_ndvi.tif` values (~0.6). The stored rasters were computed
without the offset.

## Events

All events are threshold-based and recorded in the JSON with their parameters.

| Type | Rule |
| --- | --- |
| `heavy_rain` | daily precipitation ≥ 25 mm |
| `hot_spell` | ≥ 2 consecutive days with Tmax ≥ 32 °C |
| `hottest_day` | maximum Tmax in the window |
| `last_spring_frost` | latest Tmin ≤ 0 °C before May 15 |
| `first_fall_frost` | earliest Tmin ≤ 0 °C after Sep 1 |
| `dry_spell` | ≥ 14 consecutive May-Sep days with precipitation < 1 mm |
| `ndvi_peak` | maximum scene mean |
| `ndvi_greenup` | largest positive scene-to-scene change, if ≥ 0.08 |
| `ndvi_decline` | largest negative scene-to-scene change, if ≤ −0.06 |
| `ndvi_dip` | scene at least 0.05 below both neighbours |

Dry spells are restricted to May-Sep. A late-autumn dry-down is real but not
agronomically comparable to a mid-season drought, and it otherwise dominates
the caption every year.

## Caption

Four sentences maximum, assembled in this order, each emitted only when its
data exists:

1. precipitation total, heavy-rain count, heaviest day;
2. hot-day count and hottest day;
3. longest May-Sep dry spell;
4. NDVI peak and last scene value.

No sentence claims yield, management, planting date, or irrigation status.

## Limitations

- **Scene cadence.** Up to nine clear scenes per year, not a daily NDVI series.
  A "rapid" change is the change between two acquisitions, which may be three
  weeks apart.
- **Cloud gaps.** Interior cloud masking reduces coverage; dropped scenes are
  listed in the JSON.
- **Crop class.** Dominant CDL class is a 30 m majority label, not a
  management record. A field can be a corn/soy mix in a single year.
- **Weather resolution.** NASA POWER is a gridded product at the field
  centroid, not an on-farm gauge.
- **GDD base temperature.** 50/86 °F is the corn/soy default; other crops need
  a different base and should pass `--base-temp-f`.
- **No yield, soil, or irrigation inference.** These layers cannot support
  those claims.

## Units

| Quantity | Unit |
| --- | --- |
| NDVI | unitless, −1 to 1 |
| Precipitation | mm/day, mm (sum) |
| Temperature | °C |
| GDD | °C·day |
| Area | acres (stored), hectares not shown |
