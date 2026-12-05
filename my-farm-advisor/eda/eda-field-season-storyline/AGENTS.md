# Local Instructions

## Purpose

This folder owns the single-field season storyline: one four-panel dashboard
per field-year from Sentinel-2 NDVI, daily weather, and the CDL crop. It
produces images, events tables, and a manifest, not a narrative report.

## Safe edit scope

Edits should stay in this folder and its children, plus the executable package
at `../../data-pipeline/src/scripts/eda/field_season_storyline/` and its tests
at `../../data-pipeline/src/scripts/tests/test_field_season_storyline.py`. Do
not change parent `SKILL.md`, sibling EDA workflows, or root policy from a
subskill task unless explicitly requested.

## Read nearby docs first

Read `GUIDE.md` first. For inputs and QA gates, read
`references/data-contract.md`; for formulas and thresholds, read
`references/methods.md`; for the panel contract, read
`references/dashboard-spec.md`. Routing context is in `../INDEX.md` and
`../../SKILL.md`.

## Local validation

From the repository root:

```bash
./scripts/validate.sh
```

With the runtime venv:

```bash
cd my-farm-advisor/data-pipeline/src/scripts
DATA_PIPELINE_DATA_ROOT=/tmp/mfa-pytest-root \
  /path/to/runtime/data-pipeline/.venv/bin/python -m pytest \
  tests/test_field_season_storyline.py -q
```

For a real run, copy the package into the runtime source and run from there:

```bash
rsync -a --delete \
  ../../data-pipeline/src/scripts/eda/field_season_storyline/ \
  "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src/scripts/eda/field_season_storyline/"

cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m scripts.eda.field_season_storyline --field-id ia-csb-3 --years 2021-2025
```

## Local-delta-only reminder

This nested `AGENTS.md` only records instructions that differ from the parent
or root files. Do not duplicate root-wide asset, vendor, or validation policy
here except this pointer to `../../../AGENTS.md`.
