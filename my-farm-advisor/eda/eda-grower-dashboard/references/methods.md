# Methods - grower dashboard

## Peak-season NDVI

Per field-year, the peak is `max(mean)` over usable scenes with a date between
Jun 1 and Aug 31. Scene means are polygon-masked and recomputed from red/NIR
with the L2A BOA offset for 2022+ (see `data-contract.md`).

Why a window: including March bare soil and October senescence makes "peak"
depend on acquisition timing rather than crop vigour. The Jun-Aug window
contains the canopy maximum for both corn and soy in the Corn Belt.

Why a maximum of scene means: with at most nine clear scenes per year, a fitted
curve would invent data between acquisitions. The maximum is a measured value
with a date attached, which is what the bar labels show.

Fallback: if a year has no scene inside the window, the whole season is used and
the payload records `window: "season"`. The page does not currently print that
flag per field; the manifest QA does.

## Weather

Season window Mar 1 - Nov 30 (275 days in a non-leap year).

- **Rainfall**: sum of `PRECTOTCORR`, mm.
- **GDD**: capped-average method, base 10 C (50 F), cap 30 C (86 F),
  accumulating from Jan 1.
  ```text
  GDD = max(0, (min(Tmax, 30) + max(min(Tmin, 30), 10)) / 2 - 10)
  ```
- **Hot days**: `Tmax >= 32 C`.
- **Heavy rain**: daily precipitation `>= 25 mm`.
- **Dry spell**: longest run of May-Sep days with precipitation `< 1 mm`.

Grower-level weather is the **mean across fields** for each month and for the
season total. Cumulative GDD is averaged at month ends, which keeps the curve
comparable across years without day-of-year interpolation.

## Climatology and anomalies

Baseline is the mean of the years present in the run (2021-2025 by default).
Anomaly = selected year - baseline mean, reported for rainfall (monthly and
season) and GDD (season total). The dashboard shows anomalies, not z-scores,
because millimetres and GDD are the units growers already use.

## Soil score

See `soil-health-score.md`.

## Risk

```text
risk = 100 * sum(w_i * d_i) / sum(w_i)
```

| Component | Weight | Deficit |
| --- | --- | --- |
| NDVI | 0.40 | 1 - min-max(peak NDVI) |
| Soil | 0.30 | 1 - min-max(soil score) |
| Weather | 0.30 | mean of rainfall, heat, dry-spell stresses |

All components normalise **inside the grower**, so risk is relative: the worst
field in a good grower can score 60. Min-max with a single value (or identical
values) assigns 0.5 rather than dividing by zero.

Weather stress:

- rainfall deficit = inverted min-max of season rainfall;
- heat = min-max of days with `Tmax >= 32 C`;
- dry = min-max of the longest May-Sep dry spell.

The dominant driver is the component with the largest weighted contribution;
it selects the reason template:

- NDVI: "peak NDVI x (date), +/-y vs the grower median";
- soil: "soil score s (band): weakest component";
- weather: rainfall, heat days, and dry-spell length.

Actions are fixed strings per driver. No action claims a yield outcome.

## Findings

Six sentence templates, each emitted only when its inputs exist. Numbers come
from the same payload the tables use, so the header cannot disagree with the
panels. The coverage caveat is emitted whenever any field lacks a layer.

## Sampling caveats

- Weather is NASA POWER gridded data at the field centroid; adjacent fields can
  share a grid cell, which over-weights that cell in the grower mean. The Iowa
  demo has `ia-csb-2` and `ia-csb-3` on identical weather.
- SSURGO summaries are area-weighted interpretations over map units, not
  samples from the field.
- CDL is a 30 m majority label; a field can hold two crops in one year.
- Peak NDVI is one scene, not a seasonal integral.

## Units

| Quantity | Unit |
| --- | --- |
| NDVI | unitless, -1 to 1 |
| Rainfall | mm |
| Temperature | C |
| GDD | C-day |
| Soil score / risk | 0-100 index |
| Area | acres |
