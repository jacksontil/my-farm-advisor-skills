"""Offline tests for the grower dashboard subskill.

Covers the soil score, weather aggregation, risk ranking, findings, peak-NDVI
selection, grower discovery, and the self-contained HTML render. Every fixture
is synthetic and built in a temporary directory; no runtime grower data is
read.
"""

from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rasterio
from rasterio.transform import from_bounds

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
_SRC_DIR = _SCRIPTS_DIR.parent
sys.path.insert(0, str(_SRC_DIR))

os.environ.setdefault(
    "DATA_PIPELINE_DATA_ROOT",
    str(Path(tempfile.gettempdir()) / "mfa-grower-dashboard-tests"),
)
os.environ["GROWER_DASHBOARD_SKIP_BASEMAP"] = "1"

from scripts.eda.grower_dashboard import risk, soil_health, weather  # noqa: E402
from scripts.eda.grower_dashboard.dashboard import build_payload  # noqa: E402
from scripts.eda.grower_dashboard.findings import build_findings  # noqa: E402
from scripts.eda.grower_dashboard.load import discover_grower  # noqa: E402
from scripts.eda.grower_dashboard.ndvi import field_peak_ndvi  # noqa: E402
from scripts.eda.grower_dashboard.render import write_dashboard  # noqa: E402

LEFT, BOTTOM, RIGHT, TOP = -94.10, 43.16, -94.09, 43.17

SOIL_ROW = {
    "field_id": "test-csb-1",
    "avg_om_pct": "4.87",
    "avg_ph": "7.22",
    "total_aws_inches": "13.8",
    "drainage_class": "Poorly drained",
    "dominant_soil": "Webster",
    "avg_clay_pct": "33.0",
    "avg_sand_pct": "25.0",
}


def _weather_frame(year: int = 2023, days: int = 275) -> pd.DataFrame:
    start = date(year, 3, 1)
    dates = [start + timedelta(days=offset) for offset in range(days)]
    return pd.DataFrame(
        {
            "date": dates,
            "T2M": [20.0] * days,
            "T2M_MAX": [28.0] * days,
            "T2M_MIN": [12.0] * days,
            "PRECTOTCORR": [2.0] * days,
        }
    )


def _write_tif(path: Path, values: np.ndarray) -> Path:
    height, width = values.shape
    transform = from_bounds(LEFT, BOTTOM, RIGHT, TOP, width, height)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=values.dtype,
        crs="EPSG:4326",
        transform=transform,
    ) as dataset:
        dataset.write(values, 1)
    return path


def _scene(field_dir: Path, day: str, red: int, nir: int) -> Path:
    scene = field_dir / "satellite" / "sentinel" / day[:4] / f"sentinel_{day}"
    scene.mkdir(parents=True)
    _write_tif(scene / f"sentinel_{day}_red_epsg4326.tif", np.full((10, 10), red, dtype="uint16"))
    _write_tif(scene / f"sentinel_{day}_nir_epsg4326.tif", np.full((10, 10), nir, dtype="uint16"))
    return scene


def _boundary(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "field_id": "test-csb-1",
                            "field_slug": "test-csb-1",
                            "area_acres": 100.0,
                            "county": "Test",
                            "state": "IA",
                            "state_fips": "19",
                        },
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [LEFT, BOTTOM],
                                    [RIGHT, BOTTOM],
                                    [RIGHT, TOP],
                                    [LEFT, TOP],
                                    [LEFT, BOTTOM],
                                ]
                            ],
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def test_soil_components_score_independently():
    assert soil_health.organic_matter_score(0.5) == 0.0
    assert soil_health.organic_matter_score(5.0) == 100.0
    assert soil_health.ph_score(6.5) == 100.0
    assert soil_health.ph_score(7.2) == pytest.approx(68.5)
    assert soil_health.drainage_score("Well drained") == 100.0
    assert soil_health.drainage_score("Poorly drained") == 40.0
    assert soil_health.awc_score(12.0) == 100.0


def test_soil_score_renormalises_missing_components():
    scored = soil_health.score_soil(SOIL_ROW)
    assert scored is not None
    assert 0 < scored["score"] <= 100
    assert scored["components_missing"] == []
    # Two components present: weights still sum to 100 % of the score.
    partial = soil_health.score_soil({"avg_om_pct": "4.87", "avg_ph": "7.22"})
    assert partial is not None
    assert set(partial["components_missing"]) == {"drainage", "awc"}
    assert pytest.approx(sum(partial["components"][k]["weight"] for k in ("organic_matter", "ph"))) == 1.0


def test_soil_score_none_without_any_component():
    assert soil_health.score_soil({"field_id": "x"}) is None


def test_season_metrics_counts_rain_heat_and_dry_spells():
    frame = _weather_frame()
    may = frame.index[frame["date"].astype(str).str.startswith("2023-05")][:15]
    frame.loc[may, "PRECTOTCORR"] = 0.0
    frame.loc[10, "T2M_MAX"] = 35.0
    metrics = weather.season_metrics(frame, 2023)
    assert metrics["rain_mm"] == pytest.approx((275 - 15) * 2.0)
    assert metrics["hot_days"] == 1
    assert metrics["longest_dry_spell_days"] >= 14
    assert metrics["gdd_total"] > 0


def test_climatology_and_anomalies():
    years = {year: weather.season_metrics(_weather_frame(year), year) for year in (2021, 2022, 2023)}
    years[2023]["rain_mm"] = 700.0
    base = weather.climatology(years)
    assert base["years"] == [2021, 2022, 2023]
    diff = weather.anomalies(years, 2023)
    assert diff["rain_mm"] == pytest.approx(700.0 - base["rain_mm_mean"])


def test_risk_ranks_low_ndvi_low_soil_first_and_skips_gaps():
    records = [
        {"field_id": "a", "acres": 100.0, "crop": {"name": "Corn"},
         "ndvi": {"value": 0.85, "date": "2023-07-10"}, "soil": {"score": 80.0, "band": "good",
         "components": {"organic_matter": {"label": "Organic matter", "raw": 4.0, "unit": "%", "score": 80.0}}},
         "missing": []},
        {"field_id": "b", "acres": 100.0, "crop": {"name": "Soybeans"},
         "ndvi": {"value": 0.55, "date": "2023-07-20"}, "soil": {"score": 45.0, "band": "watch",
         "components": {"organic_matter": {"label": "Organic matter", "raw": 1.5, "unit": "%", "score": 20.0}}},
         "missing": []},
        {"field_id": "c", "acres": 100.0, "crop": None, "ndvi": None, "soil": None,
         "missing": ["Sentinel scenes", "SSURGO soil"]},
    ]
    weather_metrics = {
        "a": {"rain_mm": 600.0, "hot_days": 10, "longest_dry_spell_days": 8},
        "b": {"rain_mm": 400.0, "hot_days": 25, "longest_dry_spell_days": 20},
    }
    rows = risk.build_risk_rows(records, weather_metrics)
    assert [row["field_id"] for row in rows] == ["b", "a"]
    assert rows[0]["risk"] > rows[1]["risk"]
    assert rows[0]["reason"] and rows[0]["action"]
    gaps = risk.gap_rows(records)
    assert gaps == [{"field_id": "c", "acres": 100.0, "missing": "Sentinel scenes, SSURGO soil"}]


def test_findings_are_measured_and_disclose_gaps():
    records = [
        {"field_id": "a", "acres": 100.0, "ndvi": {"value": 0.85}, "soil": {"score": 80.0, "band": "good"}},
        {"field_id": "b", "acres": 100.0, "ndvi": None, "soil": None},
    ]
    sentences = build_findings(
        grower_name="test-grower",
        year=2023,
        field_count=2,
        acres=200.0,
        crops={"a": {"name": "Corn"}},
        records=records,
        correlation={"r": 0.5, "n": 2},
        weather={"a": {"rain_mm": 500.0, "hot_days": 5}, "b": {"rain_mm": 500.0, "hot_days": 5}},
        anomaly={"rain_mm": 20.0, "baseline_years": [2021, 2022, 2023]},
    )
    text = " ".join(sentences)
    assert "0.85" in text
    assert "Coverage caveat" in text


def test_field_peak_ndvi_prefers_peak_season(tmp_path: Path):
    field_dir = tmp_path / "fields" / "test-csb-1"
    _boundary(field_dir / "boundary" / "field_boundary.geojson")
    # June scene is higher than the March scene, so the peak must come from June.
    _scene(field_dir, "20230315", red=3000, nir=3500)
    _scene(field_dir, "20230610", red=1300, nir=5000)

    peak = field_peak_ndvi(field_dir, 2023)
    assert peak is not None
    assert peak["date"] == "2023-06-10"
    assert peak["window"] == "peak"
    assert peak["value"] == pytest.approx(0.8605, abs=0.001)


def test_discover_grower_reads_canonical_tree(tmp_path: Path):
    farm = tmp_path / "growers" / "test-grower" / "farms" / "test-farm"
    _boundary(farm / "boundary" / "field_boundaries.geojson")
    field_dir = farm / "fields" / "test-csb-1"
    _boundary(field_dir / "boundary" / "field_boundary.geojson")
    (field_dir / "weather").mkdir(parents=True)
    _weather_frame().to_csv(field_dir / "weather" / "daily_weather.csv", index=False)
    (field_dir / "soil").mkdir(parents=True)
    with (field_dir / "soil" / "ssurgo_summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SOIL_ROW))
        writer.writeheader()
        writer.writerow(SOIL_ROW)
    _scene(field_dir, "20230610", red=1300, nir=5000)
    table = farm / "derived" / "tables" / "ia_2023_cdl.csv"
    table.parent.mkdir(parents=True)
    table.write_text(
        "field_id,year,crop_code,crop_name,pixel_count,pct\n"
        "test-csb-1,2023,1,Corn,100,100\n",
        encoding="utf-8",
    )

    grower = discover_grower("test-grower", data_root=tmp_path)
    assert len(grower.fields) == 1
    assert grower.fields[0].soil is not None
    assert grower.total_acres == 100.0


def test_payload_and_html_are_self_contained(tmp_path: Path):
    farm = tmp_path / "growers" / "test-grower" / "farms" / "test-farm"
    _boundary(farm / "boundary" / "field_boundaries.geojson")
    field_dir = farm / "fields" / "test-csb-1"
    _boundary(field_dir / "boundary" / "field_boundary.geojson")
    (field_dir / "weather").mkdir(parents=True)
    _weather_frame().to_csv(field_dir / "weather" / "daily_weather.csv", index=False)
    (field_dir / "soil").mkdir(parents=True)
    with (field_dir / "soil" / "ssurgo_summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SOIL_ROW))
        writer.writeheader()
        writer.writerow(SOIL_ROW)
    _scene(field_dir, "20230610", red=1300, nir=5000)
    table = farm / "derived" / "tables" / "ia_2023_cdl.csv"
    table.parent.mkdir(parents=True)
    table.write_text(
        "field_id,year,crop_code,crop_name,pixel_count,pct\n"
        "test-csb-1,2023,1,Corn,100,100\n",
        encoding="utf-8",
    )

    grower = discover_grower("test-grower", data_root=tmp_path)
    payload = build_payload(grower, (2023,))
    block = payload["years"]["2023"]
    assert block["kpis"]["field_count"] == 1
    assert block["kpis"]["ndvi_n"] == 1
    assert block["risk_table"][0]["field_id"] == "test-csb-1"

    html_path = write_dashboard(payload, tmp_path / "out" / "dash.html", "Test dashboard")
    document = html_path.read_text(encoding="utf-8")
    for marker in ("Findings", "Key numbers", 'id="map"', 'id="ndvi"', 'id="scatter"',
                   'id="weather"', 'id="soil-table"', 'id="risk-table"', 'id="year"'):
        assert marker in document
    assert str(tmp_path) not in document
    assert "file://" not in json.dumps(payload)
    assert "Plotly.react" in document
