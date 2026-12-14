# Assignment 3 - field-season storylines

Field: `ia-csb-3` (Kossuth County, IA, 661.9 ac).
One dashboard per field-year, Mar 1 - Nov 30, with Sentinel-2 NDVI,
daily precipitation, temperature extremes, and cumulative GDD.

| Year | Crop | CDL purity | NDVI scenes | Dashboard | Events |
| --- | --- | --- | --- | --- | --- |
| 2021 | Soybeans | 98.8% | 9 | [`ia-csb-3_2021_season.png`](ia-csb-3_2021_season.png) | [`json`](events/ia-csb-3_2021_events.json) · [`csv`](events/ia-csb-3_2021_events.csv) |
| 2022 | Corn | 98.7% | 9 | [`ia-csb-3_2022_season.png`](ia-csb-3_2022_season.png) | [`json`](events/ia-csb-3_2022_events.json) · [`csv`](events/ia-csb-3_2022_events.csv) |
| 2023 | Soybeans | 98.6% | 9 | [`ia-csb-3_2023_season.png`](ia-csb-3_2023_season.png) | [`json`](events/ia-csb-3_2023_events.json) · [`csv`](events/ia-csb-3_2023_events.csv) |
| 2024 | Corn | 97.9% | 9 | [`ia-csb-3_2024_season.png`](ia-csb-3_2024_season.png) | [`json`](events/ia-csb-3_2024_events.json) · [`csv`](events/ia-csb-3_2024_events.csv) |
| 2025 | Soybeans | 90.9% | 9 | [`ia-csb-3_2025_season.png`](ia-csb-3_2025_season.png) | [`json`](events/ia-csb-3_2025_events.json) · [`csv`](events/ia-csb-3_2025_events.csv) |

The events JSON records the thresholds used for each callout. NDVI is
masked to the field polygon; the stored raster itself is a buffered clip.
