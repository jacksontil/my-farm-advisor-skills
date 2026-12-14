---
name: grower-webmap
description: >
  Generate lightweight interactive Leaflet field maps for every My Farm Advisor
  grower from the data-pipeline boundary GeoJSON. Use when a grower needs a
  browser map of all fields over satellite imagery, with click metadata and a
  field list.
license: Apache-2.0
metadata:
  author: My Farm Advisor contributors
  version: "1.0.0"
  skill-author: My Farm Advisor contributors
  skill-version: "1.0.0"
---

# Grower Web Map

Use this nested subskill to turn the runtime's canonical field boundaries into a
single lightweight HTML map per grower. It is a post-pipeline reporting command:
it reads the boundaries and metadata the farm pipeline already wrote and does
not download imagery, rasters, or new field data.

## Start Here

- Read [README.md](README.md) for the input/output contract, map behavior, and
  size limits.
- Read [PROVENANCE.md](PROVENANCE.md) before changing basemaps, CDN assets, or
  embedded data.
- Open [`../src/scripts/reporting/generate_grower_webmap.py`](../src/scripts/reporting/generate_grower_webmap.py)
  for the generator and [`../src/scripts/tests/test_grower_webmap.py`](../src/scripts/tests/test_grower_webmap.py)
  for the offline test.
- Follow [AGENTS.md](AGENTS.md) for local edit, install, and validation rules.

## When To Use

- A grower asks for one browser map showing **all fields across all farms**.
- The map should open with satellite imagery, support zoom/pan, and show grower,
  farm, and field metadata on click.
- The deliverable must stay small enough to email or host as a static file.

Do not use this subskill for per-field poster figures, raster maps, or the
generic admin map workflow. Use the data-pipeline reporting renderers for those.

## Command

Run from the installed runtime source copy:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/reporting/generate_grower_webmap.py --all
```

Filter to specific growers with repeatable `--grower SLUG`; use `--dry-run` to
preview outputs and `--output-dir` to write somewhere other than the default.

## Outputs

```text
growers/<grower>/derived/maps/<grower>_fields_map.html
growers/<grower>/manifests/grower_webmap.json
```

Both are runtime-only artifacts. Do not commit generated maps or grower data to
the skill repository.

## Contract

- Boundaries come from `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`.
- Input CRS must be EPSG:4326 / CRS84 lon-lat; other CRSs fail loudly.
- Basemap tiles load from Esri World Imagery (default), an optional Esri labels
  overlay, or OpenStreetMap; the HTML itself contains no imagery.
- The HTML embeds only field geometry and compact metadata, with coordinates
  rounded to six decimals.
