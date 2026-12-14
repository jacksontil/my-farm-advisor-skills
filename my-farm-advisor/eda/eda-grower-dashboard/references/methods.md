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
| NDVI shortfall | 0.60 | `(own_mean - peak) / 0.08`, clipped to 0-1 |
| Soil | 0.40 | `(best - score) / (best - worst)` inside the grower |

**Weather is not a risk term.** Fields on one farm share a gridded weather
product, so a rainfall term moves every field together and explains none of the
field-to-field differences. In this demo, rainfall across the ten fields varies
by 67 mm in 2023 and 143 mm in 2025 -- less than the year-to-year swing -- while
the dashboard still has to separate ten fields. Putting weather in the score
would mostly restate the year, not the field.

The NDVI baseline is the field's **leave-one-out** multi-year mean: the mean of
its other years, so the year being scored cannot hide inside its own comparison.
A 0.08 NDVI drop below that mean is full shortfall risk; anything at or above
the mean scores zero. With a single year on disk the baseline falls back to that
year, and NDVI contributes nothing.

All components normalise **inside the grower**, so risk is relative: the worst
field in a good grower still scores low in absolute terms. The score answers
"which field needs attention first", not "how bad is this field".

Two consequences worth stating plainly:

- Soil is static, so a soil-limited field carries the same soil points every
  year; only NDVI moves the ranking between years.
- Below one point of risk the driver is reported as `none`, because a driver
  label there would imply a shortfall the data does not show.

### Wet-season ponding flag

A year counts as wet when season rainfall is at least **+50 mm** above the
2021-2025 mean (2024 and 2025 in this demo; 2023 is -158 mm). In a wet year, a
field gets a `ponding` flag when all three hold:

1. the drainage class is poorly drained (drainage subscore <= 45);
2. peak NDVI is at least 0.02 below the field's own mean;
3. the year is wet.

The 0.02 floor keeps scene noise from raising a flag. Ponding is a **flag, not a
score**: it changes the reason and the suggested action, not the risk number,
because a single season's NDVI dip is weak evidence on its own.

A wet year can pull most or all fields below their own means (eight of ten in
2024), so a flag per affected field would name almost the whole farm and mean
nothing. Candidates are therefore ranked by **shortfall relative to the other
fields that year** -- the field's NDVI delta minus the median delta of all
fields with NDVI -- and only the worst **three** get a `ponding` watch. Every
other candidate is marked `monitor`: below its own mean, but not among the
year's worst. The cap is `PONDING_WATCH_LIMIT` in `risk.py`.

These are rain-fed fields, so no action ever recommends irrigation; a watched
field's action is to walk ponded low spots and check tile outlets, and a
monitored field keeps its normal action.

The dominant driver is the component with the largest weighted contribution, and
it selects the reason template:

- NDVI: "peak NDVI x (date), +/-y vs its own multi-year mean (m)";
- soil: "soil score s (band): weakest component, n points below the best field";
- none: the field is at or above its own NDVI mean with soil at the top.

Actions are fixed strings per driver. No action claims a yield outcome, and no
action suggests irrigation.

## Findings

One sentence per template, each emitted only when its inputs exist: crop mix,
best and worst soil, the drainage note (when every field shares one class),
NDVI range against own means, the soil-NDVI relationship, weather versus the
multi-year mean, the top two or three actions, and which variables mattered
most. Numbers come from the same payload the tables use, so the header cannot
disagree with the panels. The coverage caveat is emitted whenever any field
lacks a layer.

The soil-NDVI finding never overstates the correlation. Below five fields it
says the sample is too small; under `|r| = 0.4` it says there is no clear
relationship and names `n`; only at `|r| >= 0.4` does it report moderate or
strong. The scatter follows the same rule and draws a trend line only when the
relationship is at least moderate.

## Field drill-down

Selecting a field opens a panel built from the same payload, plus two derived
series. Nothing is recomputed against the runtime tree at view time.

**Season NDVI curve.** Scenes are irregular (at most about nine clear dates a
year), so a season cannot be compared year to year as a raw scene list. Each
field-year is interpolated onto a shared grid of 7-day offsets from March 1
(41 points, the last always November 30):

- linear between scenes;
- **clamped outside the observed span** — the nearest scene value is held,
  because extrapolating a line past the last acquisition would invent growth;
- a year with a single scene is a flat line, which is what one observation
  supports.

The comparison line is the **leave-one-out** mean of the field's other years,
never including the year on screen, for the same reason the risk model is
leave-one-out: a year cannot hide inside its own baseline. The second
comparison line is the farm mean for the selected year, averaged across the
fields that have a curve.

**Crop history.** Five rows, one per CDL year, each with the dominant crop and
that year's peak NDVI. Rows for years outside the current run are marked and
are not click targets, because switching to a year with no page would strand
the view.

**Season weather.** Reuses the field-season storyline engine directly
(`season_frame`, `cumulative_gdd`, `window_metrics`,
`detect_weather_events`), so a field-year drill-down and its storyline PNG
carry the same rain total, the same GDD accumulation, and the same threshold
events. Daily arrays cover the 275-day Mar 1 - Nov 30 window; cumulative GDD
still accumulates from January 1, so the March value matches Assignment 3.
Event thresholds are the storyline defaults (25 mm heavy rain, 32 C hot day,
0 C frost, 14-day dry spell under 1 mm).

**Soil comparison.** The field's raw value and subscore per component beside
the farm average. Drainage is categorical, so the farm figure is the modal
class, not an averaged number that would mean nothing.

**Field zoom.** One polygon on its own embedded mosaic, at
`max(12 % of the span, 120 m)` padding, with a north arrow and no fill: at field
scale the imagery inside the boundary is the evidence, and a soil-colour wash
would hide it.

## Month view

The slider adds one derived layer; nothing is recomputed from the runtime tree
at view time.

**Monthly NDVI.** The mean of a field's clear scenes whose date falls inside the
calendar month. No scene means `null`, not a carried-forward or interpolated
value: the map paints it grey and the line chart breaks. Monthly means are not
comparable across months in interpretation -- the same 0.2 is bare soil in April
and a thin canopy in July -- so the page always names the month.

**To-date weather.** Rain and hot days are summed from March 1 to the last day
of the month; GDD is the cumulative value at that date (accumulated from January
1, so the March number matches the storyline). The comparison is the mean of the
same to-date figure in every other year on disk, computed at the same date.
Averaging full-season totals and calling it the "to-date mean" would compare
August with November.

**As-of risk.** Identical model, restricted input:

- NDVI input = highest scene mean from March 1 to the month end (a measured
  maximum, not an interpolation);
- baseline = the same through-month maximum in the field's other years, with
  the same leave-one-out rule;
- the 60/40 weights, the 0.08 NDVI scale, the ponding cap of three, and the
  action strings are unchanged.

The reason text and the note name the horizon so a July ranking cannot be read
as a season verdict. The wet-year flag uses the to-date rainfall anomaly, so a
ponding watch appears when the season is wet *by that date*.

**Canopy floor.** Scenes below 0.30 NDVI are mostly soil, residue, snow, or
water. Two Iowa fields read 0.005 and 0.004 on 2025-03-06 over snow; at the
model's 0.08 scale that is a full-risk shortfall. Those values stay on the map
and the monthly chart -- they are real measurements -- but the risk input is
withheld until a field's through-month maximum clears 0.30, so early-season
rankings lean on soil and the note names the fields. The floor also covers the
April-May emergence period, where reflectance is dominated by the soil
background rather than canopy.

## Sampling caveats

- Weather is NASA POWER gridded data at the field centroid; adjacent fields can
  share a grid cell, which over-weights that cell in the grower mean. The Iowa
  demo has `ia-csb-2` and `ia-csb-3` on identical weather.
- SSURGO summaries are area-weighted interpretations over map units, not
  samples from the field.
- CDL is a 30 m majority label; a field can hold two crops in one year.
- Peak NDVI is one scene, not a seasonal integral.
- A drill-down curve is an interpolation between acquisitions; the flat
  segments outside each year's scene span are the absence of evidence, not a
  measured plateau.
- A monthly NDVI value can rest on a single pass, and that pass's date matters:
  a late-July acquisition reads lower than an early-July one even in a healthy
  field. A grey month is missing evidence, not a zero.

## Units

| Quantity | Unit |
| --- | --- |
| NDVI | unitless, -1 to 1 |
| Rainfall | mm |
| Temperature | C |
| GDD | C-day |
| Soil score / risk | 0-100 index |
| Area | acres |
