# Grower Web Map Local Instructions

## Purpose

`grower-webmap` turns the runtime's canonical field boundaries into one small
interactive HTML map per grower: all farms, all fields, Esri World Imagery
basemap, click popups, and a field list.

It is a post-pipeline reporting command. It does not ingest data, download
imagery, or modify farm metadata.

## Safe edit scope

- Documentation: this folder.
- Code: `../src/scripts/reporting/generate_grower_webmap.py`.
- Test: `../src/scripts/tests/test_grower_webmap.py`.
- Do not change ingest scripts, `run_farm_pipeline.py`, or farm data to make the
  map work. If a boundary lacks a property, omit it from the popup.

## Runtime contract

- Runtime root comes from `DATA_PIPELINE_DATA_ROOT` (or `--data-root`). Never
  hardcode a home directory.
- Read only:
  - `growers/<grower>/grower.json`
  - `growers/<grower>/farms/<farm>/farm.json`
  - `growers/<grower>/farms/<farm>/boundary/field_boundaries.geojson`
- Write only:
  - `growers/<grower>/derived/maps/<grower>_fields_map.html`
  - `growers/<grower>/manifests/grower_webmap.json`
- `--output-dir` redirects both outputs and writes the manifest beside the HTML
  as `<grower>_fields_map.manifest.json`.
- Generated maps are runtime artifacts. Never commit them or the boundary data.

## Command runbook

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
cd "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/src"

# All growers
"${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv/bin/python" \
  scripts/reporting/generate_grower_webmap.py --all

# Specific growers, preview, or alternate destination
python scripts/reporting/generate_grower_webmap.py --grower il-grower
python scripts/reporting/generate_grower_webmap.py --all --dry-run
python scripts/reporting/generate_grower_webmap.py --all --output-dir /tmp/grower-maps
```

Exit codes: `0` when every selected grower produced a map; nonzero when a
requested grower is unknown or has no usable polygons.

## Edit rules

- Keep the generator standard-library only. Do not add packages to
  `data-pipeline/requirements.txt` for this subskill.
- Keep the HTML small. Embed geometry plus compact metadata; never imagery,
  rasters, or per-field tables.
- Keep Leaflet pinned (`1.9.4`). Do not switch to an unpinned CDN URL.
- Keep Esri World Imagery as the default basemap and preserve attribution in the
  HTML and the manifest.
- Escape `</` in embedded JSON and HTML-escape popup text.
- Reject declared non-WGS84 boundaries with an actionable error rather than
  reprojecting inside the generator.
- Preserve existing grower/farm/field metadata fields. Do not invent values.

## Doc-sync duty

A change to flags, outputs, embedded properties, basemaps, or size limits must
update, in the same commit:

- [`README.md`](README.md) — behavior, outputs, commands.
- [`SKILL.md`](SKILL.md) — routing and contract summary.
- [`PROVENANCE.md`](PROVENANCE.md) — basemap/source/CDN changes.
- `../README.md` and `../AGENTS.md` — the short data-pipeline sections that point
  here.

## Validation

```bash
cd my-farm-advisor/data-pipeline
python3 -m unittest src/scripts/tests/test_grower_webmap.py -v

cd ../..
./scripts/validate.sh
```

Then run the generator against the runtime and confirm each map reports the
expected farm and field counts. This environment may have no browser, so
structural checks (embedded feature count, metadata, basemap URL, file size) are
the acceptance test; open the HTML in a browser when one is available.

## Install

The generator lives in `src/scripts/reporting/`, so the normal installer copies
it into the runtime:

```bash
cd my-farm-advisor/data-pipeline
./scripts/install.sh --non-interactive --force-refresh --no-install-deps
```

Mirror this docs folder into the runtime only when the runtime copy needs the
subskill documentation:

```bash
rsync -r --no-times grower-webmap/ \
  "${DATA_PIPELINE_DATA_ROOT}/data-pipeline/grower-webmap/"
```
