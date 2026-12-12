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
| Tests | [`test_grower_dashboard.py`](my-farm-advisor/data-pipeline/src/scripts/tests/test_grower_dashboard.py) — 18 offline tests |

---

## 1. Project overview

Farm data arrives in pieces: boundaries in one place, satellite scenes in
another, soil survey exports, a weather table per field, a crop classification
raster per year. Each layer is individually usable and collectively unreadable.
The grower dashboard's job is to assemble those layers into one page a grower
can open in a browser and act on, without a data scientist in the loop.

The design constraints shaped everything else:

- **One file.** The HTML embeds its data payload and its basemap, so it can be
  emailed, archived, or opened on a laptop in a truck with no connectivity.
- **One grower, one year at a time.** A dropdown switches the crop year; the
  page re-renders from the embedded payload without reloading or fetching.
- **Field-relative, not farm-relative.** Risk compares a field with *its own*
  history, so a strong field in a good year is not flagged just because a
  neighbour scored higher.
- **Weather is context, not a scoring term.** Fields on one farm share a
  gridded weather product; a rainfall term would move every field together and
  explain none of the differences between them.
- **Say what is missing.** Fields without a layer stay visible, are excluded
  from the panels that need it, and are named in a data-gap table.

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
direct consequence for scoring, discussed in §5.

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

Grower and farm name, field count, and the crop-year dropdown. The dropdown
defaults to the latest year. Switching years re-renders four Plotly figures and
three tables from the embedded payload — no reload, no fetch, no server.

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

### Field map

Field polygons as filled SVG traces over an Esri World Imagery mosaic embedded
as a base64 image at build time and projected to EPSG:3857, so shapes are not
distorted by latitude. Fill is the 0–100 soil score on a red-to-green ramp
(grey where SSURGO is absent); opacity 0.72 with a 1 px white outline keeps
boundaries legible against imagery. Hover shows field id, acres, crop, peak
NDVI, and soil score. Centre and zoom come from the grower bounding box.

The basemap decision is worth recording: Plotly's MapLibre raster layers render
blank under headless SwiftShader, so the mosaic is baked in at build time
instead. If the build cannot fetch tiles the map degrades to polygons on a plain
background and says so — the page itself never needs the network.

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
2021–2025 mean.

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

---

## 4. How the 0–100 soil health score is built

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

## 5. Analytical interpretation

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
  integral; a single cloudy August can move it.
- **The soil score is an index, not a lab test.** It comes from SSURGO survey
  data at map-unit scale, not from samples taken in these fields. It ranks
  fields for scouting priority; it does not measure this year's fertility. Any
  P/K decision still needs a soil test.
- **No yield, no economics.** CDL is a 30 m majority label, NDVI is canopy
  greenness, and neither supports a bushel or dollar claim.
- **Ten fields.** Correlations at n = 10 are descriptive only, which is why the
  scatter refuses to draw a trend line below |r| = 0.4.

---

## 6. AI usage documentation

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

- The `grower_dashboard` package — 11 modules covering payload assembly, NDVI
  aggregation, weather summaries, the soil score, risk ranking, findings
  generation, figures, the embedded basemap, and the HTML shell.
- 18 offline tests in `test_grower_dashboard.py` (80 total across the dashboard
  and pipeline suites).
- The subskill documentation: `GUIDE.md`, `references/methods.md`,
  `references/soil-health-score.md`, `references/dashboard-spec.md`.
- The rendered 5.7 MB dashboard for `ia-grower`, 2021–2025.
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

### How AI output was verified

- **Numbers re-derived from the payload.** Every figure quoted in this document
  and in the README (acres, NDVI, rainfall, anomalies, soil scores, correlations)
  was read back out of the generated HTML payload rather than from the model's
  prose.
- **Rendered, not assumed.** The page was opened and each section checked against
  `references/dashboard-spec.md`, including the offline-rendering behaviour of
  the basemap under headless Chromium.
- **Tests before claims.** The 18 dashboard tests and `./scripts/validate.sh`
  run before commits; the validator gates skill layout, provenance, forbidden
  paths, and asset policy.
- **Review-fix rounds recorded.** Two review rounds of corrections (the table
  above) are separate commits, so the change history shows what was caught and
  when.

The division of labour is the honest summary: the AI wrote code and prose fast
and got the structure right; a human decided what the numbers meant, which
claims were defensible, and which ones had to be deleted.

---

## 7. Reproducing it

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
the file is ~5.7 MB and is expected to be regenerated at runtime. See
[`reports/final-project/README.md`](reports/final-project/README.md) for where
the submission copy lives and how to rebuild it.

Method details: [`references/methods.md`](my-farm-advisor/eda/eda-grower-dashboard/references/methods.md),
soil formula: [`references/soil-health-score.md`](my-farm-advisor/eda/eda-grower-dashboard/references/soil-health-score.md),
page contract: [`references/dashboard-spec.md`](my-farm-advisor/eda/eda-grower-dashboard/references/dashboard-spec.md).
