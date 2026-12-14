# Local Instructions

## Purpose

This folder owns the grower-level dashboard: one interactive HTML page that
answers which fields are healthiest, which are at risk, and why. It produces a
dashboard, a tidy per-field table, and a manifest, not a field storyline or a
narrative report.

## Safe edit scope

Edits should stay in this folder and its children, plus the executable package
at `../../data-pipeline/src/scripts/eda/grower_dashboard/` and its tests at
`../../data-pipeline/src/scripts/tests/test_grower_dashboard.py`. Do not change
parent `SKILL.md`, sibling EDA workflows, or root policy from a subskill task
unless explicitly requested.

## Read nearby docs first

Read `GUIDE.md` first. For paths and QA gates, read
`references/data-contract.md`; for the score formula, read
`references/soil-health-score.md`; for windows, weights, and caveats, read
`references/methods.md`; for the page contract, read
`references/dashboard-spec.md`.

## Local validation

From the repository root:

```bash
./scripts/validate.sh
```

With the runtime venv:

```bash
cd my-farm-advisor/data-pipeline/src/scripts
DATA_PIPELINE_DATA_ROOT=/tmp/mfa-tests \
  /path/to/runtime/data-pipeline/.venv/bin/python -m pytest \
  tests/test_grower_dashboard.py -q
```

A real run needs the runtime copy of the package:

```bash
rsync -a --delete \
  ../../data-pipeline/src/scripts/eda/grower_dashboard/ \
  "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src/scripts/eda/grower_dashboard/"

cd "$DATA_PIPELINE_DATA_ROOT/data-pipeline/src"
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m scripts.eda.grower_dashboard --grower ia-grower --years 2021-2025
```

Output goes to the runtime tree, never into this repository. Do not commit the
HTML, CSV, or manifest.

## Runtime data dependency

Scored panels need SSURGO `ssurgo_summary.csv` and Sentinel scenes with
red/NIR bands. If a grower lacks them, acquisition is a pipeline step
(`ingest/download_soil.py`, `ingest/download_satellite_imagery.py`), not a
dashboard change. The dashboard must keep working with partial coverage: map
and KPIs show all fields, ranked panels use covered fields, and gaps are
listed.

## Local-delta-only reminder

This nested `AGENTS.md` only records instructions that differ from the parent
or root files. Do not duplicate root-wide asset, vendor, or validation policy
here except this pointer to `../../../AGENTS.md`.
