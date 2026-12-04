"""Offline tests for the field-season storyline subskill.

Covers the pure calculations (GDD, window metrics, events, caption), the NDVI
BOA-offset correction and polygon masking on synthetic rasters, and CDL table
parsing. No runtime grower data is touched.
"""

from __future__ import annotations

import csv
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
    str(Path(tempfile.gettempdir()) / "mfa-season-storyline-tests"),
)

from scripts.eda.field_season_storyline.cropland import crop_from_table  # noqa: E402
from scripts.eda.field_season_storyline.events import (  # noqa: E402
    build_caption,
    detect_ndvi_events,
    detect_weather_events,
)
from scripts.eda.field_season_storyline.ndvi import _from_bands, scene_stats  # noqa: E402
from scripts.eda.field_season_storyline.weather import (  # noqa: E402
    cumulative_gdd,
    daily_gdd,
    season_frame,
    window_metrics,
)

LEFT, BOTTOM, RIGHT, TOP = -94.10, 43.16, -94.09, 43.17


def _weather_frame(days: int = 30, year: int = 2023) -> pd.DataFrame:
    start = date(year, 5, 1)
    dates = [start + timedelta(days=offset) for offset in range(days)]
    return pd.DataFrame(
        {
            "date": dates,
            "T2M": [20.0] * days,
            "T2M_MAX": [30.0] * days,
            "T2M_MIN": [5.0] * days,
            "PRECTOTCORR": [0.0] * days,
        }
    )


def _write_tif(path: Path, values: np.ndarray, left=LEFT, bottom=BOTTOM, right=RIGHT, top=TOP):
    height, width = values.shape
    transform = from_bounds(left, bottom, right, top, width, height)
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


def test_daily_gdd_is_capped_and_floored():
    result = daily_gdd(pd.Series([40.0, 20.0, 5.0]), pd.Series([20.0, 10.0, -5.0]))
    assert result.tolist() == [15.0, 5.0, 0.0]


def test_window_metrics_counts_extremes():
    frame = _weather_frame(days=3)
    frame.loc[0, "PRECTOTCORR"] = 30.0
    frame.loc[2, "PRECTOTCORR"] = 5.0
    frame.loc[0, "T2M_MAX"] = 33.0
    frame.loc[2, "T2M_MAX"] = 40.0
    frame.loc[2, "T2M_MIN"] = -2.0

    metrics = window_metrics(frame, heavy_rain_mm=25.0, hot_day_c=32.0)

    assert metrics["precip_mm"] == 35.0
    assert metrics["heavy_rain_days"] == 1
    assert metrics["hot_days"] == 2
    assert metrics["frost_days"] == 1
    assert metrics["gdd"] == pytest.approx(30.0)
    assert metrics["tmax_max_c"] == 40.0
    assert metrics["tmax_max_date"] == "2023-05-03"


def test_cumulative_gdd_is_monotonic():
    frame = _weather_frame(days=20)
    frame["date"] = pd.to_datetime(frame["date"])
    cumulative = cumulative_gdd(frame, 2023)
    assert len(cumulative) == 20
    assert (cumulative["gdd_cum"].diff().dropna() >= 0).all()
    assert cumulative["gdd_cum"].iloc[-1] > 0


def test_season_frame_filters_window():
    frame = _weather_frame(days=30)
    window = season_frame(frame, 2023)
    assert len(window) == 30
    assert window["date"].min() == date(2023, 5, 1)


def test_weather_events_detect_rain_heat_dry_spell_and_frost():
    frame = _weather_frame(days=30)
    frame.loc[4, "PRECTOTCORR"] = 30.0
    frame.loc[9:11, "T2M_MAX"] = 35.0
    frame.loc[9, "T2M_MIN"] = -1.0

    events = detect_weather_events(
        frame,
        {
            "heavy_rain_mm": 25.0,
            "hot_day_c": 32.0,
            "frost_c": 0.0,
            "dry_spell_days": 14,
            "dry_spell_mm": 1.0,
        },
    )
    kinds = [event.type for event in events]

    assert "heavy_rain" in kinds
    assert "hot_spell" in kinds
    assert "dry_spell" in kinds
    assert "last_spring_frost" in kinds
    assert any(event.type == "dry_spell" and event.value == 25 for event in events)


def test_ndvi_caption_mentions_measured_values():
    scenes = [
        {"date": date(2023, 6, 1), "mean": 0.2},
        {"date": date(2023, 7, 1), "mean": 0.6},
        {"date": date(2023, 8, 22), "mean": 0.89},
        {"date": date(2023, 10, 21), "mean": 0.16},
    ]
    events = detect_ndvi_events(scenes, {"greenup_delta": 0.08, "decline_delta": 0.06, "dip_delta": 0.05})
    metrics = {
        "precip_mm": 533.0,
        "hot_days": 37,
        "tmax_max_c": 40.2,
        "tmax_max_date": "2023-08-23",
    }
    caption = build_caption(2023, "Soybeans", metrics, {"precip_mm": 352, "gdd": 1758}, scenes, events)

    assert "533 mm" in caption
    assert "37 days" in caption
    assert "NDVI peaked at 0.89" in caption
    assert "°C" in caption


def test_ndvi_bands_apply_boa_offset(tmp_path: Path):
    red = np.full((10, 10), 1300, dtype="uint16")
    nir = np.full((10, 10), 5000, dtype="uint16")
    red_path = _write_tif(tmp_path / "red.tif", red)
    nir_path = _write_tif(tmp_path / "nir.tif", nir)
    geometry = {
        "type": "Polygon",
        "coordinates": [[[LEFT, BOTTOM], [RIGHT, BOTTOM], [RIGHT, TOP], [LEFT, TOP], [LEFT, BOTTOM]]],
    }

    offset_stats = _from_bands(red_path, nir_path, geometry, offset=1000.0)
    legacy_stats = _from_bands(red_path, nir_path, geometry, offset=0.0)

    assert offset_stats is not None and legacy_stats is not None
    assert offset_stats["mean"] == pytest.approx(0.8605, abs=0.001)
    assert legacy_stats["mean"] == pytest.approx(0.5873, abs=0.001)
    assert "offset -1000" in offset_stats["method"]


def test_ndvi_masks_to_field_polygon(tmp_path: Path):
    red = np.full((10, 10), 3000, dtype="uint16")
    nir = np.full((10, 10), 3500, dtype="uint16")
    red[:, :5] = 1100
    nir[:, :5] = 8000
    red_path = _write_tif(tmp_path / "red.tif", red)
    nir_path = _write_tif(tmp_path / "nir.tif", nir)

    mid = (LEFT + RIGHT) / 2
    left_half = {
        "type": "Polygon",
        "coordinates": [[[LEFT, BOTTOM], [mid, BOTTOM], [mid, TOP], [LEFT, TOP], [LEFT, BOTTOM]]],
    }
    stats = _from_bands(red_path, nir_path, left_half, offset=1000.0)

    assert stats is not None
    assert stats["mean"] > 0.8
    assert stats["coverage"] > 0.4


def test_scene_stats_prefers_bands_over_stored_ndvi(tmp_path: Path):
    scene = tmp_path / "sentinel_20230710"
    scene.mkdir()
    _write_tif(scene / "sentinel_20230710_red_epsg4326.tif", np.full((10, 10), 1300, dtype="uint16"))
    _write_tif(scene / "sentinel_20230710_nir_epsg4326.tif", np.full((10, 10), 5000, dtype="uint16"))
    _write_tif(scene / "sentinel_20230710_ndvi.tif", np.full((10, 10), 0.2, dtype="float32"))

    geometry = {
        "type": "Polygon",
        "coordinates": [[[LEFT, BOTTOM], [RIGHT, BOTTOM], [RIGHT, TOP], [LEFT, TOP], [LEFT, BOTTOM]]],
    }
    stats = scene_stats(scene, geometry)

    assert stats is not None
    assert stats["method"].startswith("red/nir")
    assert stats["mean"] == pytest.approx(0.8605, abs=0.001)


def test_crop_from_table_picks_dominant_class(tmp_path: Path):
    table = tmp_path / "ia_2023_cdl.csv"
    with table.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["field_id", "year", "crop_code", "crop_name", "pixel_count", "pct"],
        )
        writer.writeheader()
        writer.writerow(
            {"field_id": "ia-csb-3", "year": 2023, "crop_code": 5, "crop_name": "Soybeans", "pixel_count": 90, "pct": 90.0}
        )
        writer.writerow(
            {"field_id": "ia-csb-3", "year": 2023, "crop_code": 1, "crop_name": "Corn", "pixel_count": 10, "pct": 10.0}
        )

    result = crop_from_table(table, "ia-csb-3")

    assert result is not None
    assert result["name"] == "Soybeans"
    assert result["purity_pct"] == 90.0
    assert result["source"] == "derived table"


def test_crop_from_table_returns_none_for_other_field(tmp_path: Path):
    table = tmp_path / "ia_2023_cdl.csv"
    table.write_text("field_id,year,crop_code,crop_name,pixel_count,pct\nia-csb-1,2023,1,Corn,10,100\n")
    assert crop_from_table(table, "ia-csb-3") is None
