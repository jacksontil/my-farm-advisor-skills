# Methods — field-level EDA

## Geometry

Let `A` be field area and `P` field perimeter in the local UTM zone (metres).

- **Area:** `A / 10,000` hectares; acres = hectares × 2.471053814671653.
- **Polsby–Popper compactness:** `4πA / P²`. Range 0–1; 1 is a circle.
  This is the primary shape metric because it is dimensionless and does not
  fall automatically as fields get smaller.
- **Perimeter / area:** `P / A_ha` in metres per hectare. It is reported as a
  familiar secondary metric, but it is size-dependent: halve a square's side
  and the ratio rises even though the shape is unchanged. Read it next to the
  acreage panel, never alone.

The local UTM EPSG is derived from the farm centroid:
`zone = floor((lon + 180) / 6) + 1`, EPSG `32600 + zone` in the northern
hemisphere. The farm boundary stays in EPSG:4326; projection is analysis-only.

## CDL / cropland

For each field-year, the dominant class is the row with the largest
`pixel_count`; ties break alphabetically by class name. The runner-up and class
count are retained in `crop_field_year.csv`.

- **Rotation sequence:** dominant classes ordered 2019→2023.
- **Distinct dominant crops:** number of unique dominant classes across the
  five years. This is intentionally discrete (1–2 in this dataset), so it is
  shown with jitter and is not the only diversity measure.
- **Shannon entropy:** for each field, pool `pixel_count` by class across all
  years, convert to proportions `p_i`, and compute `H = -Σ p_i log2(p_i)` in
  bits. This captures minor classes that the dominant-class count discards.
- **Crop share:** sum `pixel_count` by class across all field-years per grower;
  divide by the grower total. The stacked bar groups everything outside Corn
  and Soybeans as `Other`; the CSV keeps the full class breakdown.

Crop classes are categorical. The figures use a fixed, documented palette and
a legend; no continuous gradient is used for classes.

## Weather

Growing season is May 1–Sep 30 (153 days).

- **Seasonal precipitation:** `Σ PRECTOTCORR` in mm.
- **GDD:** daily
  `max(0, (min(TMAX, 30) + max(TMIN, 10)) / 2 − 10)`,
  summed over the season, in °C·day. Base 10 °C, cap 30 °C.
- **Mean temperature:** mean daily `T2M` in °C.

The primary unit of analysis is the field-year (10 fields × 5 years = 50
observations per grower). Years are shared across fields, so the result is
also checked with one observation per field (`weather_field_mean_sensitivity.csv`).
That sensitivity check is descriptive, not a mixed model.

The selected-field time series uses the field whose area is closest to the
grower median, with ties broken by `field_id`. This is a deterministic
anti-cherry-picking rule.

## Statistics

- **Kruskal–Wallis** for three-group comparisons. Effect size:
  `epsilon² = H / (n − 1)`.
- **Spearman rank correlation** for area vs diversity. Report `rho`, `p`, and
  `n`; the distinct-dominant panel is tie-heavy, so entropy is the
  better-resolved companion.
- **Holm correction** within test families (geometry, weather, correlation).
  Both raw and adjusted p-values are written.
- **Pairwise Mann–Whitney U** only when the omnibus Kruskal–Wallis test is
  significant; Holm-adjusted within the family. These are exploratory.

No causal claim is made. The fields are a convenience sample from USDA CSB
selection (bbox, minimum area, maximum field count), not a random sample of
the regions.

## Known limits

- **CSB selection bias:** field-size differences can be produced by the
  selection rule. Treat them as “in this sample,” not “in this region.”
- **CDL resolution:** 30 m classes, mixed pixels, and dominant-class
  simplification. A field can rotate in reality while its dominant class does
  not change.
- **Weather source:** NASA POWER grid values at field centroids, not on-farm
  sensors. Nearby fields can share nearly the same weather.
- **Irrigation:** no irrigation layer or pivot inventory is read. The data can
  show a climatic deficit; it cannot show that a field is irrigated.
- **Small n:** 10 fields per grower and 5 years. The tests are descriptive
  aids, not confirmatory regional inference.
- **Gross field area:** the boundary includes non-crop slivers; area is not
  harvested area.
