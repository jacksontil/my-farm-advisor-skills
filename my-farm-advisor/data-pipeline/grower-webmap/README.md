# Grower Web Map

`grower-webmap` generates one lightweight, self-contained HTML map per grower
from the canonical field boundaries written by the My Farm Advisor data
pipeline. The map uses Leaflet and Esri World Imagery tiles; field polygons and
metadata are embedded, but no imagery, rasters, or full data bundles are.

## Why this exists

The farm pipeline already produces per-field posters, farm HTML reports, NDVI
cards, and soil figures. Those are field- or farm-scoped. This subskill adds the
missing **grower-scoped** view: every field on every farm for one grower, on a
satellite basemap, with a clickable field list.

It is intentionally a post-pipeline reporting command. It does not re-run
ingest, download imagery, or modify farm data.

## Inputs

For each grower selected:

| Input | Purpose |
| --- | --- |
| `growers/<grower>/grower.json` | Grower display name (falls back to slug) |
| `growers/<grower>/farms/<farm>/farm.json` | Farm display name, state, country |
| `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson` | Field polygons and field metadata |

Boundary properties used when present: `field_id`, `name`/`field_name`, `crop`,
`area_acres`, `area_ha_est`/`area_ha`, `county`, `state`, `country`, `source`.
Missing optional values are omitted from the popup rather than invented.

Input boundaries must be EPSG:4326 / CRS84 lon-lat. A boundary file that
declares another CRS is rejected with an actionable error; reproject it through
the pipeline instead of letting Leaflet misplace the fields.

## Outputs

Default layout:

```text
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/derived/maps/<grower>_fields_map.html
${DATA_PIPELINE_DATA_ROOT}/data-pipeline/growers/<grower>/manifests/grower_webmap.json
```

`--output-dir` writes the HTML and a sibling `<grower>_fields_map.manifest.json`
instead, which is useful for temporary demos and tests.

The manifest records the tool version, generation time, grower/farm/field
counts, root-relative inputs, output path and byte size, basemap URLs, and a
note that no imagery is embedded.

## Command

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/reporting/generate_grower_webmap.py --all
```

Useful variants:

```bash
# One grower
python scripts/reporting/generate_grower_webmap.py --grower il-grower

# Several growers
python scripts/reporting/generate_grower_webmap.py \
  --grower il-grower --grower ia-grower

# Preview without writing
python scripts/reporting/generate_grower_webmap.py --all --dry-run

# Write to a temporary directory
python scripts/reporting/generate_grower_webmap.py --all --output-dir /tmp/grower-maps
```

## Map behavior

- **Basemap:** Esri World Imagery by default, with an optional Esri
  `World_Boundaries_and_Places` labels overlay. OpenStreetMap is available as an
  alternate base layer. All tiles load from the internet at view time.
- **Extent:** the initial view fits every field for the grower. Leaflet's
  standard zoom control, scroll-wheel zoom, and pan remain available.
- **Click:** a field popup shows grower, farm, field name, crop, area in acres
  and hectares, county/state, and boundary source.
- **Field list:** the sidebar groups fields by farm. Clicking a field zooms to
  it and opens its popup; “Zoom farm” fits that farm's fields.
- **Legend:** crop colors present in the grower's data.
- **Mobile:** the sidebar collapses behind a “Fields” button below 760 px.

## Size and performance

Only boundary geometry and a small metadata object are embedded. Coordinates are
rounded to six decimal places (about 0.1 m), and the HTML references Leaflet from
unpkg rather than bundling it. A three-field grower is typically well under
100 KiB. No imagery, NDVI rasters, soil rasters, or per-field tables are embedded.

If a future grower has thousands of fields, simplify geometry before embedding
or split the map by farm; do not add raster payloads to the HTML.

## Install into the runtime

The generator follows the data-pipeline reporting convention, so the normal
installer copies it into the runtime source tree:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh --no-install-deps
```

Mirror this documentation folder into the runtime when you want the subskill
docs alongside the runtime copy:

```bash
rsync -r --no-times grower-webmap/ \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/grower-webmap/"
```

The generator itself uses only the Python standard library, so it also runs with
the system interpreter. The runtime venv is still the recommended interpreter so
paths and environment match the rest of the pipeline.

## Test

The offline test builds a synthetic runtime root and never requests tiles:

```bash
cd my-farm-advisor/data-pipeline
python3 -m unittest src/scripts/tests/test_grower_webmap.py -v
```

It checks the HTML and manifest outputs, embedded feature count and metadata,
the Esri basemap URL, the output-size ceiling, the unknown-grower error, and the
non-WGS84 CRS guard.

## Related

- Farm pipeline runner: [`../src/scripts/run_farm_pipeline.py`](../src/scripts/run_farm_pipeline.py)
- Farm HTML report: [`../src/scripts/reporting/generate_farm_html.py`](../src/scripts/reporting/generate_farm_html.py)
- Generic admin map workflow: [`../../admin/interactive-web-map/GUIDE.md`](../../admin/interactive-web-map/GUIDE.md)
- Field boundary sources: [`../references/field-boundary-sources.md`](../references/field-boundary-sources.md)
