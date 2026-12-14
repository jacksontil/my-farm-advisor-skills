"""Offline tests for the grower dashboard subskill.

Covers the soil score, weather aggregation, risk ranking, findings, peak-NDVI
selection, grower discovery, and the self-contained HTML render. Every fixture
is synthetic and built in a temporary directory; no runtime grower data is
read.
"""

from __future__ import annotations

import csv
import json
import math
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

from scripts.eda.grower_dashboard import (  # noqa: E402
    curves,
    dashboard,
    detail,
    findings,
    fieldpixels,
    monthly,
    qa,
    risk,
    soil_health,
    weather,
)
from scripts.eda.grower_dashboard.dashboard import build_payload  # noqa: E402
from scripts.eda.grower_dashboard.findings import build_findings  # noqa: E402
from scripts.eda.grower_dashboard.load import discover_grower  # noqa: E402
from scripts.eda.grower_dashboard.ndvi import field_peak_ndvi  # noqa: E402
from scripts.eda.grower_dashboard.render import write_dashboard  # noqa: E402
from scripts.eda.field_season_storyline import weather as storyline_weather  # noqa: E402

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
    rows = risk.build_risk_rows(records, {"a": 0.85, "b": 0.85})
    assert [row["field_id"] for row in rows] == ["b", "a"]
    assert rows[0]["risk"] > rows[1]["risk"]
    assert rows[0]["reason"] and rows[0]["action"]
    assert rows[0]["crop"] == "Soybeans"
    gaps = risk.gap_rows(records)
    assert gaps == [{"field_id": "c", "acres": 100.0, "missing": "Sentinel scenes, SSURGO soil"}]


def _soil(score: float, drainage: str = "Poorly drained") -> dict:
    return {
        "score": score,
        "band": soil_health.band_for(score),
        "components": {
            "organic_matter": {"label": "Organic matter", "raw": 3.0, "unit": "%", "score": 55.0},
            "drainage": {"label": "Drainage", "raw": drainage, "unit": "",
                         "score": soil_health.drainage_score(drainage)},
        },
    }


def test_risk_uses_own_history_not_weather():
    # Both fields have good soil; only "falling" is below its own multi-year mean.
    records = [
        {"field_id": "falling", "acres": 100.0, "crop": {"name": "Corn"},
         "ndvi": {"value": 0.80, "date": "2023-07-10"}, "soil": _soil(80.0), "missing": []},
        {"field_id": "steady", "acres": 100.0, "crop": {"name": "Corn"},
         "ndvi": {"value": 0.90, "date": "2023-07-10"}, "soil": _soil(70.0), "missing": []},
    ]
    rows = risk.build_risk_rows(records, {"falling": 0.90, "steady": 0.90})
    assert [row["field_id"] for row in rows] == ["falling", "steady"]
    assert rows[0]["dominant_driver"] == "ndvi"
    assert rows[0]["ndvi_delta"] == pytest.approx(-0.10)
    assert "+0.00" not in rows[1]["reason"]


def test_wet_year_flags_ponding_and_never_suggests_irrigation():
    records = [
        {"field_id": "dip", "acres": 100.0, "crop": {"name": "Corn"},
         "ndvi": {"value": 0.80, "date": "2023-07-10"}, "soil": _soil(75.0), "missing": []},
        {"field_id": "fine", "acres": 100.0, "crop": {"name": "Corn"},
         "ndvi": {"value": 0.92, "date": "2023-07-10"}, "soil": _soil(75.0), "missing": []},
    ]
    baselines = {"dip": 0.90, "fine": 0.90}
    dry = risk.build_risk_rows(records, baselines, wet_year=False)
    wet = risk.build_risk_rows(records, baselines, wet_year=True)
    assert dry[0]["flags"] == []
    assert wet[0]["field_id"] == "dip"
    assert wet[0]["flags"] == ["ponding"]
    assert "tile outlets" in wet[0]["action"]
    assert "ponding" in wet[0]["reason"]
    for row in wet + dry:
        assert "irrigation" not in row["action"].lower()
    assert risk.is_wet_year(173.0) and not risk.is_wet_year(-158.0)


def test_wet_year_caps_the_watch_and_marks_the_rest_monitor():
    # A year that pulled every field down: only the worst three get a ponding
    # watch, ranked against the year's median dip rather than a fixed number.
    drops = {"a": 0.12, "b": 0.10, "c": 0.07, "d": 0.05, "e": 0.03, "f": 0.025}
    records = [
        {"field_id": field_id, "acres": 100.0, "crop": {"name": "Corn"},
         "ndvi": {"value": 0.88 - drop, "date": "2023-07-10"},
         "soil": _soil(75.0), "missing": []}
        for field_id, drop in drops.items()
    ]
    baselines = {field_id: 0.88 for field_id in drops}
    rows = risk.build_risk_rows(records, baselines, wet_year=True)
    flags = {row["field_id"]: row["flags"] for row in rows}
    assert flags["a"] == ["ponding"] and flags["b"] == ["ponding"] and flags["c"] == ["ponding"]
    assert flags["d"] == ["monitor"] and flags["e"] == ["monitor"] and flags["f"] == ["monitor"]
    watched = [row for row in rows if row["flags"] == ["ponding"]]
    assert len(watched) == risk.PONDING_WATCH_LIMIT
    assert all("tile outlets" in row["action"] for row in watched)
    monitored = [row for row in rows if row["flags"] == ["monitor"]]
    assert all("tile outlets" not in row["action"] for row in monitored)
    assert risk.build_risk_rows(records, baselines, wet_year=False)[0]["flags"] == []


def test_scatter_zooms_labels_and_words_weak_correlation_plainly():
    records = [
        {"field_id": f"f{index}", "acres": 100.0, "crop": {"name": "Corn"},
         "ndvi": {"value": 0.84 + index * 0.005, "date": "2023-07-10"},
         "soil": _soil(60.0 + index * 3.0), "missing": []}
        for index in range(8)
    ]
    weak = {"r": -0.11, "n": 8, "slope": -0.001, "intercept": 0.90}
    figure = dashboard._scatter_figure(records, weak)
    layout = figure["layout"]
    assert "no clear relationship (n = 8)" in layout["title"]["text"]
    assert layout["xaxis"]["range"][0] > 50  # zoomed, not 0-105
    assert layout["xaxis"]["range"][1] < 95
    assert layout["yaxis"]["range"][0] > 0.5
    assert figure["data"][0]["mode"] == "markers+text"
    assert set(figure["data"][0]["text"]) == {record["field_id"] for record in records}
    # A flat line would imply a trend the data does not support.
    assert len(figure["data"]) == 1


def test_scatter_labels_move_around_crowded_points():
    # Two fields at the same coordinates must not get identical label slots.
    rows = [
        {"field_id": "left", "acres": 300.0,
         "ndvi": {"value": 0.90}, "soil": {"score": 70.0}},
        {"field_id": "right", "acres": 300.0,
         "ndvi": {"value": 0.90}, "soil": {"score": 70.0}},
    ]
    positions = dashboard._label_positions(rows, [68.0, 72.0], [0.88, 0.92])
    assert positions[0] != positions[1]
    assert all(position in dashboard.LABEL_OFFSETS for position in positions)


def test_relationship_text_separates_noise_from_signal():
    assert "no clear relationship" in findings.relationship_text({"r": 0.1, "n": 10})
    assert "moderate positive" in findings.relationship_text({"r": 0.55, "n": 10})
    assert "strong negative" in findings.relationship_text({"r": -0.8, "n": 10})
    assert "too few fields" in findings.relationship_text({"r": 0.9, "n": 3})
    assert findings.relationship_is_meaningful({"r": 0.1, "n": 10}) is False
    assert findings.relationship_is_meaningful({"r": 0.55, "n": 10}) is True


def test_findings_add_actions_and_what_mattered():
    records = [
        {"field_id": "a", "acres": 100.0, "crop": {"name": "Corn"},
         "ndvi": {"value": 0.80, "date": "2023-07-10"}, "soil": _soil(55.0)},
        {"field_id": "b", "acres": 100.0, "crop": {"name": "Soybeans"},
         "ndvi": {"value": 0.92, "date": "2023-07-10"}, "soil": _soil(78.0)},
    ]
    rows = risk.build_risk_rows(records, {"a": 0.90, "b": 0.90})
    sentences = build_findings(
        grower_name="test-grower",
        year=2023,
        field_count=2,
        acres=200.0,
        crops={"a": {"name": "Corn"}, "b": {"name": "Soybeans"}},
        records=records,
        correlation={"r": 0.11, "n": 8},
        weather={"a": {"rain_mm": 560.0, "hot_days": 5}, "b": {"rain_mm": 540.0, "hot_days": 5}},
        anomaly={"rain_mm": 20.0, "baseline_years": [2021, 2022, 2023]},
        risk_rows=rows,
        ndvi_baselines={"a": 0.90, "b": 0.90},
        soil_note_text="All 2 fields are Webster, poorly drained (typically tile-drained).",
        wet_year=False,
    )
    text = " ".join(sentences)
    assert "Top actions:" in text
    assert "What mattered most:" in text
    assert "no clear relationship" in text
    assert "irrigation" not in text.lower()
    assert "+" in text  # positive anomalies carry a sign


def test_soil_note_explains_uniform_drainage():
    records = [
        {"field_id": "a", "soil": {**_soil(70.0), "dominant_soil": "Webster"}},
        {"field_id": "b", "soil": {**_soil(60.0), "dominant_soil": "Webster"}},
    ]
    note = findings.soil_note(records)
    assert "Webster" in note and "poorly drained" in note
    assert "does not separate fields" in note
    mixed = [
        {"field_id": "a", "soil": {**_soil(70.0), "dominant_soil": "Webster"}},
        {"field_id": "b", "soil": {**_soil(60.0, "Well drained"), "dominant_soil": "Clarion"}},
    ]
    assert findings.soil_note(mixed) is None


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


def _grower(tmp_path: Path):
    """A one-field, one-year grower on disk (2023 only, like the offline fixture)."""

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
    return discover_grower("test-grower", data_root=tmp_path)


def test_curves_clamp_outside_the_scene_span():
    scenes = [
        {"date": "2025-06-01", "mean": 0.40},
        {"date": "2025-07-01", "mean": 0.80},
    ]
    # Offsets are days since Mar 1: Jun 1 = 92, Jul 1 = 122.
    curve = curves.season_curve(scenes, 2025, [0, 92, 107, 122, 274])
    assert curve == pytest.approx([0.40, 0.40, 0.60, 0.80, 0.80])


def test_curves_single_scene_is_flat_not_extrapolated():
    curve = curves.season_curve([{"date": "2025-07-01", "mean": 0.70}], 2025, [0, 122, 274])
    assert curve == [0.7, 0.7, 0.7]
    assert curves.season_curve([], 2025, [0, 122]) is None


def test_curves_leave_one_out_never_includes_the_compared_year():
    offsets = [0, 7]
    curves_by_year = {2021: [0.2, 0.2], 2022: [0.4, 0.4], 2023: [9.9, 9.9]}
    assert curves.leave_one_out_mean(curves_by_year, offsets, exclude_year=2023) == [0.3, 0.3]
    # A year with no other years on disk has no baseline at all.
    assert curves.leave_one_out_mean({2023: [0.5, 0.5]}, offsets, 2023) is None


def test_storyline_events_reach_the_detail_record():
    frame = _weather_frame(2023)
    frame.loc[5, "PRECTOTCORR"] = 42.0
    season = storyline_weather.season_frame(
        frame, 2023, storyline_weather.WINDOW_START, storyline_weather.WINDOW_END
    )
    events = detail._events_for_season(season, 2023)
    assert any(event["type"] == "heavy_rain" and "42 mm" in event["label"] for event in events)
    assert all(0 <= event["offset"] <= 274 for event in events)


def test_payload_carries_a_drilldown_record_per_field(tmp_path: Path):
    grower = _grower(tmp_path)
    payload = build_payload(grower, (2023,))
    block = payload["years"]["2023"]
    record = block["field_detail"]["test-csb-1"]

    assert [row["year"] for row in record["crop_history"]] == [2021, 2022, 2023, 2024, 2025]
    assert record["crop_history"][2]["crop"] == "Corn"
    # Only 2023 has a page in this run, so only 2023 is a click target.
    assert [row["rendered"] for row in record["crop_history"]] == [False, False, True, False, False]
    assert len(record["weather"]["precip"]) == 275
    assert record["weather"]["gdd_cum"] == sorted(record["weather"]["gdd_cum"])
    # Only 2023 exists on disk, so the leave-one-out baseline must be absent
    # rather than equal to the year under review.
    assert record["ndvi"]["own_mean"] is None
    assert record["ndvi"]["scenes"]
    assert block["season"]["offsets"][0] == 0
    assert block["soil_farm_average"]["organic_matter"]["score"] > 0
    # Every field click target carries its id.
    assert set(block["figures"]["map"]["data"][0]["ids"]) == {"test-csb-1"}
    assert payload["meta"]["field_maps"]["test-csb-1"]["data"]


def test_qa_flags_a_missing_drilldown(tmp_path: Path):
    grower = _grower(tmp_path)
    payload = build_payload(grower, (2023,))
    assert qa.check_payload(payload)["status"] == "pass"

    payload["years"]["2023"].pop("field_detail")
    report = qa.check_payload(payload)
    assert report["status"] == "fail"
    assert any(item["check"].endswith("field detail") and item["status"] == "fail" for item in report["checks"])


def test_html_wires_the_field_selector_and_drilldown(tmp_path: Path):
    grower = _grower(tmp_path)
    payload = build_payload(grower, (2023,))
    html_path = write_dashboard(payload, tmp_path / "out" / "dash.html", "Test dashboard")
    document = html_path.read_text(encoding="utf-8")

    for marker in (
        'id="field"',
        "All fields",
        'id="field-detail"',
        'id="detail-ndvi"',
        'id="detail-map"',
        'id="detail-crop"',
        'id="detail-soil"',
        'id="detail-rain"',
        'id="detail-temp"',
        'id="detail-gdd"',
        "data-year=",
        'addEventListener("plotly_click"',
        "plotly_click",
        "farm_mean",
        # Detail charts are rebuilt from scratch: emptying a div without a purge
        # leaves Plotly's cached layout and the redraw silently no-ops.
        "Plotly.purge",
        "Plotly.newPlot",
    ):
        assert marker in document
    # The drill-down must not carry a filesystem path.
    assert str(tmp_path) not in document
    assert "file://" not in json.dumps(payload)


def _grower_year(rain: dict, gdd: dict, hot: dict) -> dict:
    return {
        "monthly_rain": rain,
        "cumulative_gdd_by_month": gdd,
        "monthly_hot_days": hot,
    }


def test_month_ndvi_returns_null_when_no_scene_fell_that_month():
    scenes = [{"date": "2023-06-10", "mean": 0.5}, {"date": "2023-06-22", "mean": 0.7}]
    june = monthly.month_ndvi(scenes, 6)
    assert june["value"] == pytest.approx(0.6)
    assert june["n"] == 2
    assert june["dates"] == ["2023-06-10", "2023-06-22"]
    # A missing month is a real answer, not something to carry forward.
    assert monthly.month_ndvi(scenes, 7) is None


def test_through_month_ndvi_ignores_scenes_after_the_horizon():
    scenes = [{"date": "2023-06-10", "mean": 0.5}, {"date": "2023-08-20", "mean": 0.8}]
    assert monthly.through_month_ndvi(scenes, 2023, 5) is None
    assert monthly.through_month_ndvi(scenes, 2023, 6)["value"] == pytest.approx(0.5)
    assert monthly.through_month_ndvi(scenes, 2023, 8)["value"] == pytest.approx(0.8)
    assert monthly.through_month_ndvi(scenes, 2023, 8)["date"] == "2023-08-20"


def test_bare_soil_and_snow_never_enter_the_risk_input():
    # A real 2025-03-06 Iowa scene read 0.005 over snow. It is a measurement,
    # but it is not canopy, so the ranking must not treat it as a shortfall.
    snow = [{"date": "2025-03-06", "mean": 0.005}]
    assert monthly.through_month_ndvi(snow, 2025, 3)["value"] == pytest.approx(0.005)
    assert monthly.canopy_ndvi(snow, 2025, 3) is None
    assert monthly.canopy_ndvi([{"date": "2025-06-10", "mean": 0.55}], 2025, 6)["value"] == 0.55


def test_to_date_weather_sums_to_the_month_end():
    frame = _weather_frame()
    metrics = weather.season_metrics(frame, 2023)
    year = dashboard._grower_weather_year({"test-csb-1": metrics})
    may = monthly.to_date_weather(year, 5)
    # 2 mm/day for Mar 1 - May 31 (92 days); GDD is 10/day on this fixture.
    assert may["rain_mm"] == pytest.approx(184.0)
    assert may["gdd"] == pytest.approx(920.0)
    assert may["hot_days"] == 0
    assert monthly.to_date_weather(year, 11)["rain_mm"] == pytest.approx(550.0)


def test_month_baseline_averages_the_same_point_in_the_season():
    zeros = {month: 0.0 for month in range(3, 12)}
    a = _grower_year(
        rain={**zeros, 3: 10.0, 4: 10.0, 5: 500.0},
        gdd={**zeros, 3: 30.0, 4: 60.0, 5: 900.0},
        hot={**{month: 0 for month in range(3, 12)}, 5: 5},
    )
    b = _grower_year(
        rain={**zeros, 3: 20.0, 4: 20.0, 5: 0.0},
        gdd={**zeros, 3: 10.0, 4: 20.0, 5: 30.0},
        hot={**{month: 0 for month in range(3, 12)}, 5: 1},
    )
    base = monthly.month_baseline({2022: a, 2023: b})
    assert base["3"]["rain_mm"] == pytest.approx(15.0)
    # April compares April-to-date means (20 and 40), never the season totals.
    assert base["4"]["rain_mm"] == pytest.approx(30.0)
    assert base["4"]["gdd"] == pytest.approx(40.0)
    assert base["5"]["hot_days"] == pytest.approx(3.0)
    assert base["5"]["years"] == [2022, 2023]


def test_as_of_risk_reads_only_through_the_horizon():
    record = {
        "field_id": "f1",
        "acres": 10.0,
        "crop": {"name": "Corn"},
        "ndvi": {"value": 0.50, "date": "2023-06-10"},
        "soil": None,
    }
    rows = risk.build_risk_rows([record], {"f1": 0.80}, horizon="Jun 30")
    assert "highest NDVI through Jun 30" in rows[0]["reason"]
    assert "through-Jun 30 mean" in rows[0]["reason"]
    assert risk.risk_note(False, horizon="Jun 30").startswith("View as of Jun 30")
    # The full-season wording is untouched.
    season_rows = risk.build_risk_rows([record], {"f1": 0.80})
    assert "peak NDVI 0.50" in season_rows[0]["reason"]
    assert risk.risk_note(False).startswith("Ranked by NDVI shortfall")


def test_payload_carries_nine_months_and_gaps(tmp_path: Path):
    grower = _grower(tmp_path)
    payload = build_payload(grower, (2023,))
    block = payload["years"]["2023"]
    months = block["months"]

    assert sorted(months, key=int) == [str(month) for month in range(3, 12)]
    # The fixture's only scene is on 2023-06-10, so June has a value and the
    # shoulder months are honestly empty.
    assert months["6"]["ndvi"]["test-csb-1"]["value"] == pytest.approx(0.86, abs=0.01)
    assert months["3"]["ndvi"]["test-csb-1"] is None
    assert months["3"]["no_scene"] == ["test-csb-1"]
    assert months["3"]["weather"]["rain_mm"] == pytest.approx(62.0)
    assert months["3"]["delta"]["rain_mm"] == pytest.approx(0.0)
    assert isinstance(months["8"]["risk_table"], list)
    assert payload["meta"]["month_labels"]["8"] == "Aug"
    assert payload["meta"]["month_baseline"]["8"]["years"]

    record = block["field_detail"]["test-csb-1"]
    assert sorted(record["weather"]["monthly_rain"], key=int) == [str(m) for m in range(3, 12)]
    assert record["weather"]["monthly_gdd_cum"]["3"] == pytest.approx(310.0)
    assert sorted(record["ndvi"]["monthly"], key=int) == [str(m) for m in range(3, 12)]
    assert record["ndvi"]["monthly"]["3"] is None
    assert block["figures"]["monthly_ndvi"]["data"][0]["y"][0] is None


def test_qa_flags_a_missing_month(tmp_path: Path):
    grower = _grower(tmp_path)
    payload = build_payload(grower, (2023,))
    assert qa.check_payload(payload)["status"] == "pass"

    payload["years"]["2023"]["months"].pop("7")
    report = qa.check_payload(payload)
    assert report["status"] == "fail"
    assert any(item["check"].endswith("month view") and item["status"] == "fail" for item in report["checks"])


def test_html_wires_the_month_slider(tmp_path: Path):
    grower = _grower(tmp_path)
    payload = build_payload(grower, (2023,))
    html_path = write_dashboard(payload, tmp_path / "out" / "dash.html", "Test dashboard")
    document = html_path.read_text(encoding="utf-8")

    for marker in (
        'id="month"',
        'id="month-play"',
        'id="month-ticks"',
        'id="monthly-ndvi"',
        'id="detail-month-ndvi"',
        'id="detail-month-rain"',
        'id="detail-month-gdd"',
        'id="month-scope"',
        "Full season (Mar–Nov)",
        "connectgaps: false",
        "No clear Sentinel-2 scene",
        "canopy",
        "cloud-free",
    ):
        assert marker in document
    assert "file://" not in json.dumps(payload)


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
    # Crop reaches the table as a name, never a nested object.
    assert block["risk_table"][0]["crop"] == "Corn"
    assert block["soil_note"] and "poorly drained" in block["soil_note"]
    assert block["risk_note"] and "rain-fed" in block["risk_note"]
    scatter = block["figures"]["scatter"]
    assert scatter["data"][0]["mode"] == "markers+text"

    html_path = write_dashboard(payload, tmp_path / "out" / "dash.html", "Test dashboard")
    document = html_path.read_text(encoding="utf-8")
    for marker in ("Findings", "Key numbers", 'id="map"', 'id="ndvi"', 'id="scatter"',
                   'id="weather"', 'id="soil-table"', 'id="risk-table"', 'id="year"',
                   'id="soil-note"', 'id="risk-note"'):
        assert marker in document
    # Header text is written with textContent, so an HTML entity would be literal.
    assert "&middot;" not in document.split("function esc")[1].split("function renderKpis")[0]
    assert "signed(k.rain_anomaly_mm" in document
    assert str(tmp_path) not in document
    assert "file://" not in json.dumps(payload)
    assert "Plotly.react" in document


def test_map_offers_live_imagery_with_the_embedded_fallback(tmp_path: Path, monkeypatch):
    """The field map is a tile map when it can reach the imagery, and the mosaic
    embedded at build time when it cannot. Both draw the same fields."""
    grower = _grower(tmp_path)
    # This module runs with the basemap switched off; this test is the one that
    # checks what the page does when the mosaic is there.
    monkeypatch.delenv("GROWER_DASHBOARD_SKIP_BASEMAP", raising=False)
    # The fixture tree has no network, so stand in for the build-time mosaic.
    monkeypatch.setattr(
        dashboard,
        "fetch_basemap",
        lambda *args, **kwargs: {
            "data_uri": "data:image/jpeg;base64,AAAA",
            "extent": (-10_500_000.0, 5_300_000.0, -10_400_000.0, 5_390_000.0),
        },
    )
    payload = build_payload(grower, (2023,))
    figures = payload["years"]["2023"]["figures"]

    tiles = figures["map_tiles"]
    assert tiles["data"][0]["type"] == "scattermap"
    assert tiles["data"][0]["fill"] == "toself"
    # Fields are drawn in degrees, closed, with one click id per vertex.
    assert len(tiles["data"][0]["lon"]) == len(tiles["data"][0]["lat"])
    assert tiles["data"][0]["lon"][0] == tiles["data"][0]["lon"][-1]
    assert set(tiles["data"][0]["ids"]) == {"test-csb-1"}
    assert "xaxis" not in tiles["layout"]
    assert tiles["layout"]["hovermode"] is False  # the page draws its own tooltip
    assert tiles["layout"]["map"]["uirevision"]  # the camera survives a year change

    source = tiles["layout"]["map"]["style"]["sources"]["esri"]
    assert "World_Imagery" in source["tiles"][0]
    assert "Esri" in source["attribution"]
    # The scale is a legend under the map, not a colorbar inside it: a Plotly
    # colorbar reserves ~100 px of map width, which on a phone left ~240 px of
    # imagery for a map whose whole point is looking at imagery.
    assert not any(trace.get("marker", {}).get("showscale") for trace in tiles["data"])

    static = figures["map"]
    assert static["data"][0]["type"] == "scatter"
    # A scatter trace hovers its points, not the inside of a filled area, so
    # without this a click only lands on the field outline.
    assert static["data"][0]["hoveron"] == "fills"
    assert static["layout"]["xaxis"]["range"]
    images = payload["meta"]["basemap_images"]
    assert images and images[0]["source"].startswith("data:image/jpeg;base64,")
    assert images[0]["sizex"] > 0 and images[0]["sizey"] > 0


def test_html_wires_the_interactive_map(tmp_path: Path):
    grower = _grower(tmp_path)
    payload = build_payload(grower, (2023,))
    document = write_dashboard(payload, tmp_path / "m.html", "Test").read_text(encoding="utf-8")

    for marker in (
        'id="map-zoom-in"', 'id="map-zoom-out"', 'id="map-reset"',
        'aria-label="Zoom in"', 'aria-label="Zoom out"',
        'aria-label="Reset view to every field"',
        'id="map-labels"', 'id="map-tip"', 'id="map-legend"',
        'id="map-credit"', 'id="map-hint"', 'id="map-offline"',
    ):
        assert marker in document
    # The mode is chosen before the first draw, and a file:// copy always falls
    # back: MapLibre's GeoJSON worker never runs on a file origin, so the raster
    # would paint and the fields would silently vanish.
    assert "function initialMapMode" in document
    assert 'location.protocol === "file:"' in document
    assert "function probeTileAccess" in document
    assert "function fallBackToStatic" in document
    assert document.index("function probeTileAccess") < document.index("function fallBackToStatic")
    # Interaction that Plotly cannot provide on a map trace.
    assert "function wireTileMap" in document
    assert "cooperativeGestures.enable()" in document
    assert "function fieldAtLonLat" in document and "function fieldAtPixel" in document
    assert "function zoomToField" in document and "function resetMapView" in document
    assert "cameraForBounds" in document
    # The map is drawn at the size of its card: reacting at the design height
    # and shrinking afterwards quietly inflated the zoom on every year change.
    assert "mapLayout.height = mapHeight()" in document
    # Plotly turns MapLibre's own wheel handler off and zooms the camera itself.
    assert "scrollZoom: true" in document


# ------------------------------------------------------------------ publish


def _fake_artifact(root: Path, slug: str = "test-grower", *, size: int = 2048) -> Path:
    """Write a minimal artifact shaped like the real render output."""

    folder = root / slug
    folder.mkdir(parents=True)
    filler = "x" * max(0, size - 200)
    (folder / f"{slug}_dashboard.html").write_text(
        f"<!DOCTYPE html><html><head><title>{slug}</title></head><body>"
        f'<img src="data:image/jpeg;base64,AAAA">{filler}'
        "<script>const PAYLOAD = {};</script></body></html>",
        encoding="utf-8",
    )
    (folder / f"{slug}_dashboard_manifest.json").write_text(
        json.dumps(
            {
                "grower": slug,
                "farm": f"{slug} farm",
                "years": [2021, 2022, 2023, 2024, 2025],
                "field_count": 3,
                "generated_at": "2026-12-12T19:32:08Z",
                "qa": {"status": "pass"},
            }
        ),
        encoding="utf-8",
    )
    return folder


def test_publish_stages_index_robots_and_one_folder_per_grower(tmp_path: Path):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    root = tmp_path / "dashboards"
    _fake_artifact(root, "ia-grower")
    _fake_artifact(root, "il-grower")
    sites = publish.discover_sites(root)
    assert [site.grower for site in sites] == ["ia-grower", "il-grower"]

    out = tmp_path / "site"
    publish.stage_site(sites, out, "dashboard.example.com")

    assert (out / "index.html").is_file()
    assert (out / "robots.txt").read_text() == "User-agent: *\nDisallow: /\n"
    assert (out / "ia-grower" / "index.html").is_file()
    index = (out / "index.html").read_text()
    assert 'href="ia-grower/"' in index and 'href="il-grower/"' in index
    assert "2021–2025 · 3 fields" in index
    assert "noindex" in index


def test_publish_index_escapes_names(tmp_path: Path):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    root = tmp_path / "dashboards"
    folder = _fake_artifact(root, "ia-grower")
    site = publish.discover_sites(root)[0]
    site.manifest["farm"] = "North <Farm> & Co"
    # The farm name reaches the index through the manifest, so escape it.
    page = publish.render_index([site], "dashboard.example.com")
    assert "North &lt;Farm&gt; &amp; Co" in page


def test_publish_refuses_artifacts_that_would_ship_broken(tmp_path: Path, monkeypatch):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    monkeypatch.setattr(publish, "MIN_HTML_BYTES", 100)
    root = tmp_path / "dashboards"

    _fake_artifact(root, "ia-grower")
    assert publish.validate_site(publish.discover_sites(root)[0]) == []

    # Missing basemap (the page would show a black map panel).
    html = root / "ia-grower" / "ia-grower_dashboard.html"
    html.write_text(
        "<title>x</title><script>const PAYLOAD = {};</script>" + "x" * 400, encoding="utf-8"
    )
    errors = publish.validate_site(publish.discover_sites(root)[0])
    assert any("basemap" in error for error in errors)
    # ...unless the operator explicitly accepts the degraded page.
    assert publish.validate_site(publish.discover_sites(root)[0], allow_degraded=True) == []

    # QA failure travels with the artifact.
    _fake_artifact(tmp_path / "other", "ia-grower")
    manifest = tmp_path / "other" / "ia-grower" / "ia-grower_dashboard_manifest.json"
    data = json.loads(manifest.read_text())
    data["qa"]["status"] = "fail"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    errors = publish.validate_site(publish.discover_sites(tmp_path / "other")[0])
    assert any("QA status" in error for error in errors)


def test_publish_refuses_missing_grower_and_missing_manifest(tmp_path: Path):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    root = tmp_path / "dashboards"
    (root / "empty-grower").mkdir(parents=True)
    with pytest.raises(publish.PublishError):
        publish.discover_sites(root)
    _fake_artifact(root, "ia-grower")
    with pytest.raises(publish.PublishError):
        publish.discover_sites(root, ["il-grower"])

    (root / "ia-grower" / "ia-grower_dashboard_manifest.json").unlink()
    errors = publish.validate_site(publish.discover_sites(root)[0])
    assert any("manifest is missing" in error for error in errors)


def test_publish_archive_is_rooted_at_the_site(tmp_path: Path):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    root = tmp_path / "dashboards"
    _fake_artifact(root, "ia-grower")
    out = tmp_path / "site"
    publish.stage_site(publish.discover_sites(root), out, "dashboard.example.com")
    archive = publish.build_archive(out, tmp_path / "site.zip")
    with __import__("zipfile").ZipFile(archive) as bundle:
        names = sorted(bundle.namelist())
    assert names == ["ia-grower/index.html", "index.html", "robots.txt"]


def test_publish_dry_run_keeps_the_staged_site(tmp_path: Path, monkeypatch):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    monkeypatch.setattr(publish, "MIN_HTML_BYTES", 100)
    root = tmp_path / "dashboards"
    _fake_artifact(root, "ia-grower")
    out = tmp_path / "site"
    code = publish.main(
        ["--site-dir", str(root), "--output-dir", str(out), "--dry-run"],
        env={"DASHBOARD_ENV_FILE": str(tmp_path / "absent.env")},
    )
    assert code == 0
    assert (out / "ia-grower" / "index.html").is_file()


def test_publish_uploads_then_verifies(tmp_path: Path, monkeypatch):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    monkeypatch.setattr(publish, "MIN_HTML_BYTES", 100)
    root = tmp_path / "dashboards"
    _fake_artifact(root, "ia-grower")

    seen: dict[str, object] = {}

    class FakeClient:
        def __init__(self, base_url, api_key):
            seen["base"] = base_url
            seen["key"] = api_key

        def ensure_project(self, name):
            seen["project"] = name
            return "project-1", "env-1"

        def ensure_application(self, name, environment_id, host):
            seen["application"] = (name, environment_id, host)
            return {"applicationId": "app-1"}

        def deploy(self, application_id, archive):
            import zipfile

            seen["deploy"] = (application_id, archive.name)
            with zipfile.ZipFile(archive) as bundle:
                seen["zip"] = sorted(bundle.namelist())

        def wait_for_deploy(self, application_id, timeout):
            return {"deploymentId": "dep-1", "status": "done"}

    monkeypatch.setattr(publish, "Dokploy", FakeClient)
    monkeypatch.setattr(
        publish,
        "verify",
        lambda base_url, expect, timeout=0: seen.update(urls=[(base_url, expect)]) or [],
    )
    code = publish.main(
        ["--site-dir", str(root)],
        env={
            "DOKPLOY_URL": "https://dokploy.example.com",
            "DOKPLOY_API_KEY": "key",
            "DASHBOARD_HOST": "dashboard.example.com",
            "DASHBOARD_ENV_FILE": str(tmp_path / "absent.env"),
        },
    )
    assert code == 0
    assert seen["application"] == ("dashboards-web", "env-1", "dashboard.example.com")
    assert seen["deploy"][0] == "app-1"
    assert str(seen["deploy"][1]).endswith(".zip")
    assert seen["zip"] == ["ia-grower/index.html", "index.html", "robots.txt"]
    assert seen["urls"][0][0] == "https://dashboard.example.com"


def test_publish_dokploy_creates_only_missing_resources(tmp_path: Path):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    calls: list[tuple[str, str, object]] = []

    def transport(method, url, headers, body):
        route = url.split("/api/", 1)[1]
        calls.append((method, route, json.loads(body) if body else None))
        if route == "project.all":
            return 200, b"[]"
        if route == "project.create":
            return 200, json.dumps(
                {"projectId": "p1", "environments": [{"environmentId": "e1", "isDefault": True}]}
            ).encode()
        if route == "application.create":
            return 200, json.dumps({"applicationId": "a1"}).encode()
        if route == "domain.byApplicationId?applicationId=a1":
            return 200, b'[{"host": "dashboard.example.com"}]'
        if route == "application.dropDeployment":
            assert headers["content-type"].startswith("multipart/form-data; boundary=")
            return 200, b"{}"
        if route.startswith("deployment.all"):
            return 200, json.dumps([{"deploymentId": "d1", "status": "done"}]).encode()
        return 200, b"{}"

    client = publish.Dokploy("https://dokploy.example.com", "key", transport=transport)
    _, environment = client.ensure_project("dashboards")
    application = client.ensure_application("dashboards-web", environment, "dashboard.example.com")
    assert application["applicationId"] == "a1"
    routes = [route for _, route, _ in calls]
    assert "project.create" in routes
    assert "application.create" in routes
    assert "application.saveBuildType" in routes
    # The domain already exists on the application, so it is not created twice.
    assert "domain.create" not in routes


def test_publish_wait_for_deploy_reports_failure():
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")

    def transport(method, url, headers, body):
        return 200, json.dumps([{"deploymentId": "d1", "status": "error"}]).encode()

    client = publish.Dokploy("https://dokploy.example.com", "key", transport=transport)
    with pytest.raises(publish.PublishError, match="see Dokploy"):
        client.wait_for_deploy("a1", timeout=5)


def test_publish_verify_retries_then_passes(monkeypatch):
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")
    attempts = {"n": 0}

    def fetch(url):
        attempts["n"] += 1
        if attempts["n"] == 1:
            return 502, b""
        return 200, b"x" * 5000

    failures = publish.verify(
        "https://dashboard.example.com",
        [("/ia-grower/", 5000)],
        timeout=5,
        poll=0.01,
        fetch=fetch,
    )
    assert failures == []
    assert attempts["n"] >= 2


def test_publish_verify_names_a_wrong_page():
    publish = pytest.importorskip("scripts.eda.grower_dashboard.publish")

    failures = publish.verify(
        "https://dashboard.example.com",
        [("/ia-grower/", 5000)],
        timeout=0,
        poll=0,
        fetch=lambda url: (200, b"x" * 10),
    )
    assert failures and "expected about 5000" in failures[0]


def test_render_carries_the_mobile_layout(tmp_path: Path):
    """The page has to survive a phone: no side-scroll, scrollable tables, a
    map that keeps its aspect, and controls that stack."""
    payload = {"meta": {"years": [2025], "month_labels": {}}, "years": {}}
    document = write_dashboard(payload, tmp_path / "d.html", "Test").read_text(encoding="utf-8")

    assert "@media (max-width: 760px)" in document
    assert 'id="month-row"' in document
    # The as-of caption is long; as a max-content grid column it widened the
    # page to 1024 px in month mode. It has to be allowed to shrink and wrap.
    assert "grid-template-columns: max-content minmax(0, 1fr)" in document
    # Every table scrolls inside its card instead of widening the page.
    # Five farm-level tables plus the within-field zone table.
    assert document.count('class="table-wrap"') == 6
    for table_id in ("detail-crop", "detail-soil", "soil-table", "risk-table", "gap-table"):
        assert f'<div class="table-wrap"><table id="{table_id}">' in document
    # The map's designed ranges are captured before Plotly can mutate them, and
    # both maps are re-fitted on load and on resize.
    assert document.index('mapGeometry("map:" + year') < document.index('Plotly.react("map"')
    assert "function fitMap(" in document and "function adaptFigures()" in document
    assert document.count("chartHeight(") >= 8
    assert 'window.addEventListener("resize"' in document
    # Map controls are thumb-sized on a phone, and the legend is a hyphen of
    # CSS rather than a Plotly colorbar that would eat a third of the width.
    assert "#map-reset { height: 34px;" in document
    assert ".map-legend-bar { width: 104px; }" in document


# ------------------------------------------------------- inside the field


def _scene_with_clouds(field_dir: Path, day: str, red: int, nir: int, cloudy: int = 0) -> Path:
    """A scene whose western half is cloud in the SCL layer."""

    scene = _scene(field_dir, day, red=red, nir=nir)
    if cloudy:
        scl = np.zeros((10, 10), dtype="uint8")
        scl[:, :5] = cloudy
        _write_tif(scene / f"sentinel_{day}_scl_epsg4326.tif", scl)
    return scene


def _soil_layer_fixture(field_dir: Path) -> None:
    """Two map units covering the field's west and east halves."""

    middle = (LEFT + RIGHT) / 2
    features = []
    for index, (west, east, mukey, name) in enumerate(
        [
            (LEFT, middle, "111", "Webster"),
            (middle, RIGHT, "222", "Clarion"),
        ]
    ):
        features.append(
            {
                "type": "Feature",
                "properties": {"mukey": mukey, "field_id_1": "test-csb-1"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [west, BOTTOM], [east, BOTTOM], [east, TOP], [west, TOP], [west, BOTTOM],
                    ]],
                },
            }
        )
    path = field_dir / "soil" / "ssurgo_soil_types.geojson"
    path.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8"
    )
    with (field_dir / "soil" / "ssurgo_full.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["field_id", "mukey", "compname", "comppct_r", "drainagecl", "hzdept_r", "hzdepb_r",
             "om_r", "ph1to1h2o_r"]
        )
        writer.writerow(["test-csb-1", "111", "WEBSTER", 85, "Poorly drained", 0, 30, 5.0, 6.6])
        writer.writerow(["test-csb-1", "222", "CLARION", 85, "Well drained", 0, 30, 2.5, 6.9])


def test_field_frame_is_ten_metres_on_the_ground():
    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [LEFT, BOTTOM], [RIGHT, BOTTOM], [RIGHT, TOP], [LEFT, TOP], [LEFT, BOTTOM],
        ]],
    }
    frame = fieldpixels._frame(geometry)
    expected = 10.0 / math.cos(math.radians(frame["lat"]))
    assert frame["px"] == pytest.approx(expected, rel=1e-6)
    assert 40 < frame["n"] < 200
    assert frame["cell_acres"] == pytest.approx(100.0 / 4046.8564224, abs=1e-5)
    # Square, and big enough to hold the field with padding on every side.
    width = frame["n"] * frame["px"]
    west, south, east, north = frame["lonlat_bbox"]
    assert west < LEFT and east > RIGHT and south < BOTTOM and north > TOP
    assert width > 0


def test_pixel_grid_applies_the_boa_offset_and_masks_clouds(tmp_path: Path):
    grower = _grower(tmp_path)
    item = grower.fields[0]
    scene = _scene_with_clouds(item.field_dir, "20230720", red=1300, nir=5000, cloudy=8)
    frame = fieldpixels._frame(item.geometry)
    grid = fieldpixels.scene_grid(scene, item.geometry, frame)

    # 2023 scenes carry the L2A BOA offset: (0.4 - 0.03) / 0.43.
    assert np.nanmax(grid["ndvi"]) == pytest.approx(0.860, abs=0.01)
    # The clouded half is a mask, not a low reading.
    assert grid["cloud"].sum() > 0
    assert not np.isfinite(grid["ndvi"][grid["cloud"]]).any()
    assert grid["ndvi"][~grid["inside"]].size == 0 or not np.isfinite(
        grid["ndvi"][~grid["inside"]]
    ).any()
    # The outer cell ring is dropped from the judged area, so a mixed edge pixel
    # cannot ring every field with an artificial weak strip.
    assert grid["core"].sum() < grid["inside"].sum()


def test_zone_acres_add_up_to_the_field(tmp_path: Path):
    grower = _grower(tmp_path)
    item = grower.fields[0]
    scene = _scene_with_clouds(item.field_dir, "20230720", red=1300, nir=5000, cloudy=8)
    frame = fieldpixels._frame(item.geometry)
    record = fieldpixels._scene_record(scene, fieldpixels.scene_grid(scene, item.geometry, frame),
                                       frame, peak=True)
    acres = record["acres"]
    assert acres["field"] > 0
    assert acres["below"] + acres["near"] + acres["above"] == pytest.approx(acres["clear"], abs=0.2)
    assert acres["clear"] <= acres["field"]
    assert record["overlay"].startswith("data:image/webp;base64,")
    # A uniform fixture image is all one zone; the median is that value.
    assert record["median"] == pytest.approx(0.860, abs=0.01)
    assert record["lo"] <= record["median"] <= record["hi"]


def test_consistency_needs_three_clear_years_before_it_judges():
    import numpy as np

    counts = np.zeros((4, 4), dtype="float32")
    clear = np.zeros((4, 4), dtype="float32")
    inside = np.ones((4, 4), dtype=bool)
    counts[0, :] = 5  # weak every year
    clear[0, :] = 5
    counts[1, :] = 1  # weak once
    clear[1, :] = 5
    counts[2, :] = 4  # weak in four years, but only two clear years
    clear[2, :] = 2
    counts[3, :] = 3
    clear[3, :] = 3
    result = fieldpixels._consistency(counts, clear, inside, [2021, 2022, 2023, 2024, 2025])

    acres = result["acres"]
    assert result["years"] == 5
    assert result["span"] == [2021, 2025]
    assert acres["weak_5"] == pytest.approx(4 * fieldpixels.CELL_ACRES, abs=0.2)
    assert acres["once"] == pytest.approx(4 * fieldpixels.CELL_ACRES, abs=0.2)
    # Two clear years is not evidence: that row is unknown, not "weak in 4".
    assert acres["persistent"] == pytest.approx(8 * fieldpixels.CELL_ACRES, abs=0.2)
    assert acres["unknown"] == pytest.approx(4 * fieldpixels.CELL_ACRES, abs=0.2)


def test_soil_units_are_dissolved_clipped_and_labelled(tmp_path: Path):
    grower = _grower(tmp_path)
    item = grower.fields[0]
    _soil_layer_fixture(item.field_dir)
    frame = fieldpixels._frame(item.geometry)
    layer, raster = fieldpixels._soil_layer(item.field_dir, item.geometry, frame)

    assert layer is not None and raster is not None
    units = layer["units"]
    assert [unit["name"] for unit in units] == ["Webster", "Clarion"]
    assert units[0]["drainage"] == "Poorly drained"
    assert units[0]["om_pct"] == pytest.approx(5.0)
    # Clipped to the polygon and measured on the ellipsoid: a 0.01 degree box at
    # 43 N is 223 ac on the ground, not the 420 that Web Mercator's inflated
    # plane would report, and not the 100 the fixture metadata claims.
    assert units[0]["acres"] + units[1]["acres"] == pytest.approx(223.0, rel=0.03)
    assert units[0]["label"].startswith("Webster")
    assert len(layer["labels"]) == 2
    # Boundaries are stroked once, not once per polygon, so shared edges do not
    # draw twice as thick.
    assert layer["lines"] and len(layer["lines"][0]) >= 4
    # The raster ids are positional: 1 is units[0], 2 is units[1].
    assert set(np.unique(raster)) <= {0, 1, 2}


def test_notes_name_the_zone_the_recurrence_and_the_soil():
    import numpy as np

    shape = (60, 60)
    counts = np.zeros(shape, dtype="float32")
    clear = np.full(shape, 5.0, dtype="float32")
    inside = np.ones(shape, dtype=bool)
    shortfall = np.zeros(shape, dtype="float32")
    # A 12 x 12 weak block in the south-west, a second in the north-east.
    counts[30:42, 6:18] = 4
    shortfall[30:42, 6:18] = 0.18
    counts[4:12, 40:52] = 3
    shortfall[4:12, 40:52] = 0.13
    unit_raster = np.zeros(shape, dtype="uint8")
    unit_raster[:, :30] = 1
    unit_raster[:, 30:] = 2
    units = [
        {"name": "Webster", "drainage": "Poorly drained", "om_pct": 5.0},
        {"name": "Clarion", "drainage": "Well drained", "om_pct": 2.5},
    ]
    geometry = {
        "type": "Polygon",
        "coordinates": [[
            [LEFT, BOTTOM], [RIGHT, BOTTOM], [RIGHT, TOP], [LEFT, TOP], [LEFT, BOTTOM],
        ]],
    }
    frame = fieldpixels._frame(geometry)
    notes = fieldpixels._notes(counts, clear, inside, shortfall, unit_raster, units, geometry, frame)

    assert len(notes) == 2
    first = notes[0]
    assert "ac" in first["text"] and "of 5 years" in first["text"]
    assert "below the field median" in first["text"]
    assert "Webster" in first["text"] or "Clarion" in first["text"]
    assert first["suggestion"]
    assert first["years_weak"] in (3, 4)
    assert first["shortfall_pct"] >= 10


def test_payload_carries_the_field_pixel_view_once(tmp_path: Path, monkeypatch):
    grower = _grower(tmp_path)
    monkeypatch.delenv("GROWER_DASHBOARD_SKIP_BASEMAP", raising=False)
    monkeypatch.setattr(
        dashboard,
        "fetch_basemap",
        lambda *args, **kwargs: {
            "data_uri": "data:image/jpeg;base64,AAAA",
            "extent": (-10_500_000.0, -10_400_000.0, 5_300_000.0, 5_390_000.0),
        },
    )
    payload = build_payload(grower, (2023,))
    record = payload["meta"]["fieldpixels"]["test-csb-1"]

    assert record["available"] is True
    assert record["levels"] == fieldpixels.LEVELS
    assert record["scenes"]["2023"][0]["overlay"].startswith("data:image/webp;base64,")
    assert record["consistency"]["overlay"].startswith("data:image/webp;base64,")
    # Named basemap edges: contextily's positional extent is (left, right,
    # bottom, top), and handing that tuple to the page drew the imagery nowhere.
    assert record["basemap"]["west"] < record["basemap"]["east"]
    assert record["basemap"]["south"] < record["basemap"]["north"]
    assert record["frame"]["px"] > 0 and record["frame"]["n"] > 0
    # The overlays are year-independent, so they are not repeated per year.
    assert "fieldpixels" not in payload["years"]["2023"]
    # A missing overlay is a build fault, so the QA gate checks for it.
    checks = {item["check"]: item for item in qa.check_payload(payload)["checks"]}
    assert checks["within-field pixels"]["status"] == "pass"


def test_html_wires_the_within_field_view(tmp_path: Path):
    grower = _grower(tmp_path)
    payload = build_payload(grower, (2023,))
    document = write_dashboard(payload, tmp_path / "m.html", "Test").read_text(encoding="utf-8")

    for marker in (
        'id="pixel-map"', 'id="pixel-canvas"', 'id="pixel-base"', 'id="pixel-soil-svg"',
        'id="pixel-scene"', 'id="pixel-modes"', 'id="pixel-soil"', 'id="pixel-export"',
        'id="pixel-table"', 'id="pixel-notes"', 'id="pixel-legend"', 'id="pixel-tip"',
        'aria-label="Within-field layer"',
    ):
        assert marker in document
    for function in (
        "function renderFieldPixels", "function pixelDraw", "function paintPixels",
        "function drawPixelBase", "function drawSoil", "function pixelExport",
        "function pixelScene", "function wirePixelHover",
    ):
        assert function in document
    # Alpha names three states and the page paints all three.
    assert "alpha === 120" in document and "alpha === 0" in document
    # Exact merged cells, in lon/lat, from the frame the analysis used.
    assert "application/geo+json" in document
    assert "EPSG:4326" in document
