# Local Instructions

## Purpose

This folder owns the cross-grower field-level EDA workflow: field acreage and
shape, CDL rotation and crop share, growing-season weather comparisons, and one
static all-fields farm map. It produces analysis artifacts, not the narrative
report.

## Safe edit scope

Edits should stay in this folder and its children, plus the executable package
at `../../data-pipeline/src/scripts/eda/field_level/` and its tests at
`../../data-pipeline/src/scripts/tests/test_field_level_eda.py`. Do not
change parent `SKILL.md`, sibling EDA workflows, or root policy from a subskill
task unless explicitly requested.

## Read nearby docs first

Read `GUIDE.md` first. For runtime paths and schemas, read
`references/data-contract.md`; for formulas and statistical choices, read
`references/methods.md`. If routing context is needed, read `../INDEX.md` and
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
  tests/test_field_level_eda.py -q
```

For a real run, install the updated source into the runtime and run from
`$DATA_PIPELINE_DATA_ROOT/data-pipeline/src`:

```bash
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  -m scripts.eda.field_level --all
```

## Local-delta-only reminder

This nested `AGENTS.md` only records instructions that differ from the parent or
root files. Do not duplicate root-wide asset, vendor, or validation policy here
except this pointer to `../../../AGENTS.md`.
