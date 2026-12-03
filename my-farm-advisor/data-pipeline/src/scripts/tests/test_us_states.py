"""Unit tests for lib/us_states.py (postal <-> FIPS helpers).

Run with the runtime venv (no third-party imports needed beyond pytest):

    DATA_PIPELINE_DATA_ROOT=/abs/runtime \
    /abs/runtime/data-pipeline/.venv/bin/python -m pytest \
        src/scripts/tests/test_us_states.py -q
"""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_SCRIPTS_DIR / "lib"))

from lib.us_states import (  # noqa: E402
    STATE_ABBR_BY_FIPS,
    fips_from_state_abbr,
    resolve_state_fips_values,
    state_abbr_from_fips,
    state_from_geojson_document,
)


def test_known_pairs_round_trip():
    for fips, abbr in (("17", "IL"), ("19", "IA"), ("31", "NE")):
        assert STATE_ABBR_BY_FIPS[fips] == abbr
        assert state_abbr_from_fips(fips) == abbr
        assert fips_from_state_abbr(abbr) == fips
        assert fips_from_state_abbr(abbr.lower()) == fips


def test_fips_inputs_tolerate_padding_and_floats():
    assert state_abbr_from_fips(31) == "NE"
    assert state_abbr_from_fips("031") == "NE"
    assert state_abbr_from_fips(" 31 ") == "NE"
    assert state_abbr_from_fips("31.0") == "NE"


def test_unknown_values_return_empty_string():
    assert state_abbr_from_fips(None) == ""
    assert state_abbr_from_fips("") == ""
    assert state_abbr_from_fips("nan") == ""
    assert state_abbr_from_fips("99") == ""
    assert fips_from_state_abbr(None) == ""
    assert fips_from_state_abbr("ZZ") == ""


def test_resolve_state_fips_values_prefers_and_merges():
    assert resolve_state_fips_values(["31"], []) == ["31"]
    assert resolve_state_fips_values([], ["NE"]) == ["31"]
    assert resolve_state_fips_values(["17", "19"], ["NE"]) == ["17", "19", "31"]
    # NaN-like placeholders are ignored.
    assert resolve_state_fips_values(["", None, "nan"], ["IA"]) == ["19"]


def test_resolve_state_fips_values_fails_loudly_when_empty():
    try:
        resolve_state_fips_values([], [])
    except ValueError as exc:
        assert "state" in str(exc).lower()
    else:  # pragma: no cover - the guard is the point of the test
        raise AssertionError("expected ValueError for missing state metadata")


def test_state_from_geojson_document_postal_and_fips():
    postal = {
        "features": [{"properties": {"state": "ne"}}],
    }
    assert state_from_geojson_document(postal) == "NE"

    fips_only = {
        "features": [{"properties": {"state_fips": "31"}}],
    }
    assert state_from_geojson_document(fips_only) == "NE"

    # Existing metadata is preserved when the boundary carries no state.
    assert state_from_geojson_document({"features": []}, fallback="il") == "IL"
    assert state_from_geojson_document(None, fallback="IA") == "IA"
