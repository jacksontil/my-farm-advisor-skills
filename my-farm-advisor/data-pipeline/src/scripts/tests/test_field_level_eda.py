"""Offline tests for the field-level EDA subskill.

The pure-function tests need no runtime tree. The CLI smoke test builds a tiny
synthetic runtime root (one grower, two fields) and runs only the boundary
section, so it exercises discovery, QA, table writing, and the manifest without
touching real grower data or a basemap.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
_SRC_DIR = _SCRIPTS_DIR.parent
sys.path.insert(0, str(_SRC_DIR))

os.environ.setdefault(
    "DATA_PIPELINE_DATA_ROOT",
    str(Path(tempfile.gettempdir()) / "mfa-field-eda-tests"),
)

from scripts.eda.field_level.boundaries import (  # noqa: E402
    compute_geometry_metrics,
    local_utm_epsg,
)
from scripts.eda.field_level.cropland import (  # noqa: E402
    crop_share,
    dominant_crop_table,
    grouped_crop_share,
    rotation_table,
)
from scripts.eda.field_level.load import (  # noqa: E402
    FarmInfo,
    discover_farms,
    field_sort_key,
    state_sort_key,
)
from scripts.eda.field_level.map_overview import _label_parts  # noqa: E402
from scripts.eda.field_level.outputs import write_markdown_table  # noqa: E402
from scripts.eda.field_level.stats import (  # noqa: E402
    holm_adjust,
    kruskal_test,
    spearman_test,
)
from scripts.eda.field_level.weather import daily_gdd, seasonal_weather  # noqa: E402


def _farm(tmp_path: Path) -> FarmInfo:
    return FarmInfo(
        grower_slug="test-grower",
        farm_slug="test-farm",
        grower_name="Test Grower",
        farm_name="Test Farm",
        state="IL",
        state_fips="17",
        county="Test",
        boundary_path=tmp_path / "field_boundaries.geojson",
        field_count=1,
    )


def test_local_utm_zone_and_square_compactness(tmp_path: Path):
    assert local_utm_epsg(-87.6, 40.7) == 32616
    assert local_utm_epsg(151.2, -33.9) == 32756

    boundary = gpd.GeoDataFrame(
        {
            "field_id": ["square"],
            "area_acres": [0.0],
            "geometry": [box(-87.60, 40.70, -87.59, 40.71)],
        },
        crs="EPSG:4326",
    )
    metrics = compute_geometry_metrics(boundary, _farm(tmp_path), epsg=32616)
    assert metrics.loc[0, "area_ha"] > 80
    assert 0.77 < metrics.loc[0, "polsby_popper"] < 0.79
    assert metrics.loc[0, "perimeter_area_m_per_ha"] > 0


def test_daily_gdd_and_seasonal_aggregation():
    frame = pd.DataFrame(
        {
            "grower_slug": ["g"] * 3,
            "farm_slug": ["f"] * 3,
            "field_id": ["a"] * 3,
            "date": pd.to_datetime(["2021-05-01", "2021-07-01", "2021-10-01"]),
            "T2M": [15.0, 20.0, 10.0],
            "T2M_MAX": [25.0, 35.0, 15.0],
            "T2M_MIN": [5.0, 15.0, 5.0],
            "PRECTOTCORR": [10.0, 5.0, 100.0],
        }
    )
    assert daily_gdd(frame["T2M_MAX"], frame["T2M_MIN"]).tolist() == [7.5, 12.5, 2.5]
    result = seasonal_weather(frame)
    assert len(result) == 1
    assert result.loc[0, "precip_mm"] == 15.0
    assert result.loc[0, "gdd"] == 20.0
    assert result.loc[0, "season_days"] == 2


def test_dominant_rotation_and_entropy():
    rows = []
    for year, dominant, pct in [
        (2019, "Corn", 90.0),
        (2020, "Soybeans", 90.0),
        (2021, "Corn", 80.0),
    ]:
        other = "Soybeans" if dominant == "Corn" else "Corn"
        rows.append(
            {
                "grower_slug": "g",
                "farm_slug": "f",
                "field_id": "a",
                "year": year,
                "crop_code": 1 if dominant == "Corn" else 5,
                "crop_name": dominant,
                "pixel_count": pct,
                "pct": pct,
            }
        )
        rows.append(
            {
                "grower_slug": "g",
                "farm_slug": "f",
                "field_id": "a",
                "year": year,
                "crop_code": 5 if other == "Soybeans" else 1,
                "crop_name": other,
                "pixel_count": 100.0 - pct,
                "pct": 100.0 - pct,
            }
        )
    cdl = pd.DataFrame(rows)
    dominant = dominant_crop_table(cdl)
    assert dominant["dominant_crop"].tolist() == ["Corn", "Soybeans", "Corn"]
    rotation = rotation_table(cdl)
    assert rotation.loc[0, "sequence"] == "Corn-Soybeans-Corn"
    assert rotation.loc[0, "distinct_dominant"] == 2
    assert rotation.loc[0, "entropy_bits"] > 0


def test_holm_and_stats_wrappers():
    assert holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    frame = pd.DataFrame(
        {
            "value": [1, 2, 3, 10, 11, 12, 20, 21, 22],
            "group": ["a", "a", "a", "b", "b", "b", "c", "c", "c"],
        }
    )
    result = kruskal_test(frame, "value", "group")
    assert result["p_value"] < 0.05
    assert result["n_groups"] == 3
    rho = spearman_test(frame.assign(x=frame["value"], y=frame["value"]), "x", "y")
    assert rho["statistic"] == pytest.approx(1.0)


def test_state_sort_key_prefers_story_order():
    assert sorted(["NE", "IA", "IL", "MN"], key=state_sort_key) == [
        "IL",
        "IA",
        "NE",
        "MN",
    ]


def test_crop_share_groups_minor_classes():
    cdl = pd.DataFrame(
        [
            {"grower_slug": "g", "state": "IL", "crop_name": "Corn", "pixel_count": 60.0},
            {"grower_slug": "g", "state": "IL", "crop_name": "Soybeans", "pixel_count": 35.0},
            {"grower_slug": "g", "state": "IL", "crop_name": "Forest", "pixel_count": 5.0},
        ]
    )
    grouped = grouped_crop_share(crop_share(cdl)).set_index("crop_group")["share_pct"]
    assert grouped["Corn"] == pytest.approx(60.0)
    assert grouped["Soybeans"] == pytest.approx(35.0)
    assert grouped["Other"] == pytest.approx(5.0)


def test_field_sort_key_orders_numerically():
    assert sorted(
        ["il-csb-10", "il-csb-2", "il-csb-1"], key=field_sort_key
    ) == ["il-csb-1", "il-csb-2", "il-csb-10"]


def test_label_parts_shortens_shared_prefix():
    prefix, labels = _label_parts(["il-csb-1", "il-csb-10", "il-csb-2"])
    assert prefix == "il-csb-"
    assert labels == ["1", "10", "2"]


def test_label_parts_falls_back_without_numeric_suffix():
    prefix, labels = _label_parts(["alpha", "beta"])
    assert prefix == ""
    assert labels == ["alpha", "beta"]


def test_markdown_writer_escapes_pipes(tmp_path: Path):
    path = tmp_path / "table.md"
    write_markdown_table(pd.DataFrame({"name": ["a|b"], "value": [1.5]}), path)
    text = path.read_text(encoding="utf-8")
    assert "a\\|b" in text
    assert "| name | value |" in text


def test_discover_farms_reads_boundary_metadata(tmp_path: Path):
    root = tmp_path / "growers"
    farm = root / "il-grower" / "farms" / "il-farm"
    (farm / "boundary").mkdir(parents=True)
    (farm / "farm.json").write_text(
        json.dumps({"display_name": "Illinois Demo Farm"}), encoding="utf-8"
    )
    (root / "il-grower" / "grower.json").write_text(
        json.dumps({"display_name": "il-grower"}), encoding="utf-8"
    )
    boundary = gpd.GeoDataFrame(
        {
            "field_id": ["il-csb-1"],
            "area_acres": [100.0],
            "state": ["IL"],
            "state_fips": ["17"],
            "county": ["Iroquois"],
            "geometry": [box(-87.6, 40.7, -87.59, 40.71)],
        },
        crs="EPSG:4326",
    )
    boundary.to_file(farm / "boundary" / "field_boundaries.geojson", driver="GeoJSON")

    farms = discover_farms(growers_root=root)
    assert len(farms) == 1
    assert farms[0].farm_name == "Illinois Demo Farm"
    assert farms[0].short_name == "Illinois"
    assert farms[0].state_fips == "17"
    assert farms[0].county == "Iroquois"


def _write_boundary(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    boundary = gpd.GeoDataFrame(
        {
            "field_id": ["test-1", "test-2"],
            "state": ["IL", "IL"],
            "state_fips": ["17", "17"],
            "county": ["Test", "Test"],
            "geometry": [
                box(-87.60, 40.70, -87.59, 40.71),
                box(-87.58, 40.70, -87.57, 40.71),
            ],
        },
        crs="EPSG:4326",
    )
    projected = boundary.to_crs("EPSG:32616")
    boundary["area_acres"] = projected.geometry.area / 10_000.0 * 2.471053814671653
    boundary.to_file(path, driver="GeoJSON")


def _write_weather(path: Path) -> None:
    start = date(2021, 1, 1)
    rows = []
    for offset in range(365):
        day = start + timedelta(days=offset)
        rows.append(
            {
                "field_id": "test-1",
                "lat": 40.705,
                "lon": -87.595,
                "date": day.isoformat(),
                "T2M": 20.0,
                "T2M_MAX": 30.0,
                "T2M_MIN": 10.0,
                "PRECTOTCORR": 1.0,
                "ALLSKY_SFC_SW_DWN": 200.0,
                "RH2M": 60.0,
                "WS10M": 3.0,
            }
        )
        rows.append(
            {
                "field_id": "test-2",
                "lat": 40.705,
                "lon": -87.575,
                "date": day.isoformat(),
                "T2M": 21.0,
                "T2M_MAX": 31.0,
                "T2M_MIN": 11.0,
                "PRECTOTCORR": 1.5,
                "ALLSKY_SFC_SW_DWN": 210.0,
                "RH2M": 61.0,
                "WS10M": 3.1,
            }
        )
    pd.DataFrame(rows).to_csv(path, index=False)


def _write_cdl(path: Path, year: int) -> None:
    pd.DataFrame(
        [
            {
                "field_id": "test-1",
                "year": year,
                "crop_code": 1,
                "crop_name": "Corn",
                "pixel_count": 90,
                "pct": 90.0,
                "crop_source": "cdl",
            },
            {
                "field_id": "test-1",
                "year": year,
                "crop_code": 5,
                "crop_name": "Soybeans",
                "pixel_count": 10,
                "pct": 10.0,
                "crop_source": "cdl",
            },
            {
                "field_id": "test-2",
                "year": year,
                "crop_code": 5,
                "crop_name": "Soybeans",
                "pixel_count": 95,
                "pct": 95.0,
                "crop_source": "cdl",
            },
            {
                "field_id": "test-2",
                "year": year,
                "crop_code": 1,
                "crop_name": "Corn",
                "pixel_count": 5,
                "pct": 5.0,
                "crop_source": "cdl",
            },
        ]
    ).to_csv(path, index=False)


def test_cli_smoke_with_synthetic_runtime(tmp_path: Path):
    data_root = tmp_path / "runtime"
    pipeline = data_root / "data-pipeline"
    farm = pipeline / "growers" / "test-grower" / "farms" / "test-farm"
    tables = farm / "derived" / "tables"
    tables.mkdir(parents=True)
    (farm / "boundary").mkdir(parents=True)
    (pipeline / "growers" / "test-grower" / "grower.json").write_text(
        json.dumps({"display_name": "Test Grower"}), encoding="utf-8"
    )
    (farm / "farm.json").write_text(
        json.dumps({"display_name": "Test Demo Farm", "state": "IL"}), encoding="utf-8"
    )
    _write_boundary(farm / "boundary" / "field_boundaries.geojson")
    _write_weather(tables / "test_weather_2021_2021.csv")
    _write_cdl(tables / "test_2019_cdl.csv", 2019)
    _write_cdl(tables / "test_2020_cdl.csv", 2020)

    output = tmp_path / "output"
    env = dict(os.environ)
    env["DATA_PIPELINE_DATA_ROOT"] = str(data_root)
    command = [
        sys.executable,
        "-m",
        "scripts.eda.field_level",
        "--sections",
        "boundaries",
        "--cdl-start-year",
        "2019",
        "--cdl-end-year",
        "2020",
        "--weather-start-year",
        "2021",
        "--weather-end-year",
        "2021",
        "--output-dir",
        str(output),
    ]
    completed = subprocess.run(
        command,
        cwd=str(_SRC_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert completed.returncode == 0, completed.stderr
    assert (output / "figures" / "01_field_acreage_by_grower.png").exists()
    assert (output / "tables" / "field_geometry.csv").exists()
    assert (output / "tables" / "qa_checks.csv").exists()
    assert (output / "manifest.json").exists()
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["farms"][0]["field_count"] == 2
    assert manifest["parameters"]["cdl_years"] == [2019, 2020]
