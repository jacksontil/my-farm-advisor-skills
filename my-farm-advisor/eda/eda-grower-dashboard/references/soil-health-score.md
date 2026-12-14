# Soil health score

A 0-100 index for ranking fields inside one grower. It summarises SSURGO
topsoil properties that drive corn/soy productivity; it is **not** a lab test,
a yield prediction, or a substitute for sampling.

## Formula

```text
score = sum(w_i * s_i) / sum(w_i)
```

over the components that have data, with:

| Component | w | s (0-100) |
| --- | --- | --- |
| Organic matter | 0.30 | `100 * clamp((OM% - 0.5) / 4.5, 0, 1)` |
| pH | 0.30 | `clamp(100 - 45 * abs(pH - 6.5), 0, 100)` |
| Drainage | 0.20 | categorical table |
| AWC | 0.20 | `100 * clamp((AWC_in - 2) / 10, 0, 1)` |

Drainage table:

| Class | Score |
| --- | --- |
| Well drained | 100 |
| Moderately well drained | 85 |
| Somewhat excessively drained | 70 |
| Somewhat poorly drained | 65 |
| Excessively drained | 55 |
| Poorly drained | 40 |
| Very poorly drained | 20 |

Unknown or missing drainage is dropped, not scored as zero.

## Bands

| Score | Band |
| --- | --- |
| 80-100 | Good |
| 60-79 | Fair |
| 40-59 | Watch |
| 0-39 | Poor |

## Why these anchors

- **Organic matter 0.5-5 %** spans degraded to high-functioning Corn Belt
  topsoil; above 5 % the score saturates because more OM stops being the
  limiting factor.
- **pH 6.5** is the centre of the 6.0-7.0 window where P, K, and micronutrients
  are most available; 45 points per pH unit means pH 5.0 or 8.0 scores zero.
- **Drainage** is categorical because SSURGO reports classes, and poorly
  drained soils need tile and delay spring fieldwork.
- **AWC 2-12 in** spans droughty sand to high-holding silt loam for a 1 m
  profile.

## Sensitivity

- Iowa demo fields are all Webster, "Poorly drained", and pH 7.15-7.32, so
  drainage contributes the same 40-point subscore to every field and the ranking
  is driven by organic matter and AWC. Because the class is uniform, the page
  states that drainage does not differentiate these fields; it still matters for
  the wet-season ponding flag and for the suggested actions.
- Changing the drainage weight from 20 % to 40 % reorders fields whose scores
  are within ~5 points. The components table exists so a reviewer can see that
  instead of trusting the total.
- Weights are constants in `soil_health.py` (`WEIGHTS`, `DRAINAGE_SCORES`,
  anchor values) so they can be tuned in one place.

## Missing data

A field with no SSURGO row has no score and is excluded from the mean, the
scatter, and the risk ranking. It is listed in the data-gap table. A field with
one or two components gets a score from the remaining weights, and the table
shows the weights actually used.
