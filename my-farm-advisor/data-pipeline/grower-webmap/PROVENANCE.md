# Grower Web Map Provenance

This file records where the `grower-webmap` subskill's data, code, and basemap
dependencies come from. It is a contract record: generated maps and runtime
boundaries stay out of this repository.

## Code origin

- `src/scripts/reporting/generate_grower_webmap.py` is first-party code written
  for this catalog. It follows the existing `src/scripts/reporting/` command
  convention so `data-pipeline/scripts/install.sh` syncs it into the runtime.
- `src/scripts/tests/test_grower_webmap.py` is a first-party offline test. It
  builds a synthetic runtime tree in a temporary directory and never reaches the
  network.
- Python standard library only. No new packages are added to
  `data-pipeline/requirements.txt`.

## Input data provenance

The subskill does not create or acquire data. It reads what the farm pipeline
already wrote and inherits that data's provenance:

| Input | Upstream owner |
| --- | --- |
| `growers/<grower>/grower.json` | `reporting_bootstrap.py` / grower onboarding |
| `growers/<grower>/farms/<farm>/farm.json` | `reporting_bootstrap.py` / farm onboarding |
| `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson` | boundary ingest, e.g. `ingest/download_csb_fields.py` (USDA CSB) or Overpass rules |

Field attributes shown on the map (`crop`, `area_acres`, `county`, `state`,
`source`) are copied from those files. The generator does not compute area,
classify crops, or re-derive state/county values; if an upstream value is absent,
the popup omits the row.

See [`../references/field-boundary-sources.md`](../references/field-boundary-sources.md)
for the boundary provider contract and per-country rules.

## Basemap dependencies

All basemap tiles are fetched by the browser at view time. Nothing is downloaded
or cached by the generator.

| Layer | Endpoint | Notes |
| --- | --- | --- |
| Esri World Imagery (default) | `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}` | Keyless raster tiles; attribution required and rendered by Leaflet |
| Esri World Boundaries and Places | `https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}` | Optional labels overlay, on by default |
| OpenStreetMap | `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png` | Alternate street base layer |

Attribution strings are embedded in the HTML and recorded in the manifest.
Basemap guidance and the imagery-first policy live in
[`../references/basemap.md`](../references/basemap.md).

If a basemap is swapped, update the generator constants, the manifest entries,
this file, and [`README.md`](README.md) in the same commit, and re-check the
rendered attribution.

## Front-end dependencies

- Leaflet `1.9.4` CSS and JS from `https://unpkg.com/leaflet@1.9.4/dist/`.
  Pinned, not bundled, to keep the HTML small.
- No other JavaScript libraries, fonts, or build step.

Pinning matters: an unpinned CDN URL would change map behavior without a repo
change, which breaks the reproducibility contract for a delivered artifact.

## Coordinate and geometry policy

- Boundaries must be EPSG:4326 / CRS84 lon-lat. A declared non-WGS84 CRS is
  rejected instead of being silently misprojected.
- Coordinates are rounded to six decimal places (roughly 0.1 m) to shrink the
  embedded payload. This is display-grade precision, not analysis-grade.
- Only `Polygon` and `MultiPolygon` features are embedded; other geometry types
  are skipped.

## Data and asset policy

- Generated HTML and manifests are runtime-only:
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/maps/` and
  `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/manifests/`.
- No grower data, boundary files, generated maps, or basemap tiles are committed.
- The HTML embeds geometry and metadata only. Imagery, NDVI rasters, soil
  rasters, and per-field tables must not be added to it.

## Validation

```bash
cd my-farm-advisor/data-pipeline
python3 -m unittest src/scripts/tests/test_grower_webmap.py -v

cd ../..
./scripts/validate.sh
```
