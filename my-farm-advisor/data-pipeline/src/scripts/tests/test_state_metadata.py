"""Tests for farm-state inference and CDL state resolution.

Covers the two upstream bugs fixed on assignment-2:

1. ``reporting_bootstrap`` used to hardcode ``"state": "IA"`` in farm.json.
2. ``download_cdl`` used to fall back to Iowa (FIPS 19) when a boundary had
   no ``state_fips`` column.

Run with the runtime venv:

    DATA_PIPELINE_DATA_ROOT=/abs/runtime \
    /abs/runtime/data-pipeline/.venv/bin/python -m pytest \
        src/scripts/tests/test_state_metadata.py -q
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_SCRIPTS_DIR))
sys.path.insert(0, str(_SCRIPTS_DIR / "lib"))

# reporting_bootstrap resolves the runtime root at import time.
os.environ.setdefault(
    "DATA_PIPELINE_DATA_ROOT",
    str(Path(tempfile.gettempdir()) / "mfa-pytest-runtime"),
)

from lib.us_states import resolve_state_fips_values  # noqa: E402
import reporting_bootstrap as rb  # noqa: E402
from reporting_bootstrap import _infer_farm_state  # noqa: E402


def _write_boundary(farm: Path, properties: dict) -> None:
    boundary = farm / "boundary" / "field_boundaries.geojson"
    boundary.parent.mkdir(parents=True, exist_ok=True)
    boundary.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {"type": "Feature", "properties": properties, "geometry": None}
                ],
            }
        ),
        encoding="utf-8",
    )


def test_state_inferred_from_postal_code(tmp_path: Path):
    farm = tmp_path / "ne-farm"
    _write_boundary(farm, {"state": "NE", "state_fips": "31"})
    assert _infer_farm_state(farm) == "NE"


def test_state_inferred_from_state_fips_when_postal_missing(tmp_path: Path):
    farm = tmp_path / "il-farm"
    _write_boundary(farm, {"state_fips": "17"})
    assert _infer_farm_state(farm) == "IL"


def test_existing_state_preserved_when_boundary_has_none(tmp_path: Path):
    farm = tmp_path / "ia-farm"
    _write_boundary(farm, {})
    assert _infer_farm_state(farm, existing_state="ia") == "IA"


def test_legacy_default_only_without_boundary_or_metadata(tmp_path: Path):
    farm = tmp_path / "empty-farm"
    farm.mkdir()
    assert _infer_farm_state(farm) == "IA"


def test_boundary_state_wins_over_stale_metadata(tmp_path: Path):
    farm = tmp_path / "ne-farm"
    _write_boundary(farm, {"state_fips": "31"})
    # A farm previously mislabelled IA must be corrected from its boundary.
    assert _infer_farm_state(farm, existing_state="IA") == "NE"


def test_cdl_state_resolution_uses_postal_when_fips_missing():
    assert resolve_state_fips_values([], ["NE"]) == ["31"]
    assert resolve_state_fips_values(["31"], []) == ["31"]


def test_cdl_state_resolution_fails_instead_of_defaulting_to_iowa():
    try:
        resolve_state_fips_values([], [])
    except ValueError as exc:
        message = str(exc).lower()
        assert "state" in message
        assert "iowa" in message
    else:  # pragma: no cover - the loud failure is the contract
        raise AssertionError("expected ValueError when state metadata is absent")


def test_refresh_preserves_existing_display_name_and_state(tmp_path, monkeypatch):
    monkeypatch.setattr(rb, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(rb, "GROWERS_ROOT", tmp_path / "growers")
    farm = tmp_path / "growers" / "il-grower" / "farms" / "il-farm"
    farm.mkdir(parents=True)
    (farm / "farm.json").write_text(
        json.dumps({"display_name": "Illinois Demo Farm", "state": "IL"}),
        encoding="utf-8",
    )

    rb.ensure_canonical_data_tree(
        grower_slug="il-grower",
        farm_slug="il-farm",
        inventory_path=tmp_path / "empty-inventory.csv",
    )

    meta = json.loads((farm / "farm.json").read_text(encoding="utf-8"))
    assert meta["display_name"] == "Illinois Demo Farm"
    assert meta["state"] == "IL"
