"""Unit tests for the CSB append helpers in ingest/download_csb_fields.py.

These cover the pure functions only (slug continuation, CSB dedupe, county
filter) so the suite needs no network access and no FIBOA parquet download.

Run with the runtime venv:

    DATA_PIPELINE_DATA_ROOT=/abs/runtime \
    /abs/runtime/data-pipeline/.venv/bin/python -m pytest \
        src/scripts/tests/test_csb_fields_append.py -q
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_SCRIPTS_DIR / "lib"))

# download_csb_fields imports lib.paths, which resolves the runtime root at
# import time. Point it at a throwaway directory before importing.
os.environ.setdefault(
    "DATA_PIPELINE_DATA_ROOT",
    str(Path(tempfile.gettempdir()) / "mfa-pytest-runtime"),
)

from ingest.download_csb_fields import (  # noqa: E402
    _county_filter,
    filter_new_candidates,
    next_field_index,
)


def test_next_field_index_continues_after_highest_suffix():
    assert next_field_index("il-csb-", ["il-csb-1", "il-csb-2", "il-csb-3"]) == 4
    assert next_field_index("il-csb-", ["il-csb-1", "il-csb-3"]) == 4
    assert next_field_index("il-csb-", []) == 1
    assert next_field_index("ne-csb-", ["ne-csb-10", "ne-csb-2"]) == 11


def test_next_field_index_ignores_other_prefixes_and_noise():
    ids = ["ia-csb-1", "ia-csb-7", "il-csb-4", "user-field", None, ""]
    assert next_field_index("ia-csb-", ids) == 8
    assert next_field_index("ne-csb-", ids) == 1


def test_filter_new_candidates_drops_existing_csb_ids():
    rows = [
        ("100", "Corn", "York", 100.0, None),
        ("200", "Soybeans", "York", 90.0, None),
        ("300", "Corn", "York", 80.0, None),
    ]
    kept = filter_new_candidates(rows, ["100", " 300 "])
    assert [row[0] for row in kept] == ["200"]


def test_filter_new_candidates_no_existing_keeps_all():
    rows = [("100", "Corn", "York", 100.0, None)]
    assert filter_new_candidates(rows, []) == rows
    assert filter_new_candidates(rows, [None, ""]) == rows


def test_county_filter_is_case_insensitive_and_reports_available():
    rows = [
        ("100", "Corn", "York", 100.0, None),
        ("200", "Corn", "Hamilton", 90.0, None),
        ("300", "Soybeans", "York", 80.0, None),
    ]
    kept, available = _county_filter(rows, "york")
    assert [row[0] for row in kept] == ["100", "300"]
    assert available == ["Hamilton", "York"]

    all_rows, _ = _county_filter(rows, "")
    assert all_rows == rows
