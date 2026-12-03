"""Offline tests for the grower-level interactive web map generator.

Run with the runtime or system interpreter (standard library only)::

    python -m unittest src/scripts/tests/test_grower_webmap.py

The test builds a synthetic runtime data root, so it never touches real grower
data and never requests basemap tiles.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "reporting" / "generate_grower_webmap.py"


def _square(west: float, south: float, east: float, north: float) -> dict:
    return {
        "type": "Polygon",
        "coordinates": [[
            [west, south],
            [east, south],
            [east, north],
            [west, north],
            [west, south],
        ]],
    }


def _feature(field_id: str, crop: str, acres: float, geometry: dict) -> dict:
    return {
        "type": "Feature",
        "properties": {
            "field_id": field_id,
            "crop": crop,
            "area_acres": acres,
            "area_ha_est": round(acres * 0.404686, 1),
            "county": "Test County",
            "state": "IA",
            "country": "US",
            "source": "synthetic_test",
        },
        "geometry": geometry,
    }


class GrowerWebMapTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pipeline_root = self.root / "data-pipeline"
        self.grower_dir = self.pipeline_root / "growers" / "test-grower"
        farm_dir = self.grower_dir / "farms" / "test-farm"
        boundary_dir = farm_dir / "boundary"
        boundary_dir.mkdir(parents=True)

        (self.grower_dir / "grower.json").write_text(
            json.dumps({"grower_slug": "test-grower", "display_name": "Test Grower"}),
            encoding="utf-8",
        )
        (farm_dir / "farm.json").write_text(
            json.dumps(
                {
                    "grower_slug": "test-grower",
                    "farm_slug": "test-farm",
                    "display_name": "Test Farm",
                    "state": "IA",
                    "country": "US",
                }
            ),
            encoding="utf-8",
        )
        collection = {
            "type": "FeatureCollection",
            "name": "field_boundaries",
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
            "features": [
                _feature("field-a", "Corn", 120.5, _square(-93.01, 42.01, -93.00, 42.02)),
                _feature("field-b", "Soybeans", 80.0, _square(-93.02, 42.01, -93.015, 42.015)),
            ],
        }
        (boundary_dir / "field_boundaries.geojson").write_text(
            json.dumps(collection), encoding="utf-8"
        )

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--data-root", str(self.root), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_generates_map_and_manifest(self) -> None:
        result = self._run("--grower", "test-grower")
        self.assertEqual(result.returncode, 0, result.stderr)

        html_path = self.grower_dir / "derived" / "maps" / "test-grower_fields_map.html"
        manifest_path = self.grower_dir / "manifests" / "grower_webmap.json"
        self.assertTrue(html_path.exists())
        self.assertTrue(manifest_path.exists())
        self.assertLess(html_path.stat().st_size, 200_000)

        html_text = html_path.read_text(encoding="utf-8")
        self.assertIn("unpkg.com/leaflet@1.9.4", html_text)
        self.assertIn("World_Imagery/MapServer/tile", html_text)
        self.assertIn("OpenStreetMap", html_text)

        match = re.search(
            r'<script id="map-data" type="application/json">(.*?)</script>',
            html_text,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        payload = json.loads(match.group(1))
        self.assertEqual(payload["type"], "FeatureCollection")
        self.assertEqual(len(payload["features"]), 2)
        properties = {feature["properties"]["field_id"]: feature["properties"] for feature in payload["features"]}
        self.assertEqual(set(properties), {"field-a", "field-b"})
        self.assertEqual(properties["field-a"]["grower_name"], "Test Grower")
        self.assertEqual(properties["field-a"]["farm_name"], "Test Farm")
        self.assertEqual(properties["field-a"]["field_name"], "field-a")
        self.assertEqual(properties["field-b"]["crop"], "Soybeans")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["grower_slug"], "test-grower")
        self.assertEqual(manifest["field_count"], 2)
        self.assertEqual(manifest["farm_count"], 1)
        self.assertEqual(manifest["output_html"], "growers/test-grower/derived/maps/test-grower_fields_map.html")
        self.assertIn("growers/test-grower/farms/test-farm/boundary/field_boundaries.geojson", manifest["inputs"])
        self.assertTrue(any("World_Imagery" in basemap["url"] for basemap in manifest["basemaps"]))

    def test_output_dir_override_keeps_manifest_beside_html(self) -> None:
        out_dir = self.root / "maps"
        result = self._run("--grower", "test-grower", "--output-dir", str(out_dir))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((out_dir / "test-grower_fields_map.html").exists())
        self.assertTrue((out_dir / "test-grower_fields_map.manifest.json").exists())

    def test_unknown_grower_fails(self) -> None:
        result = self._run("--grower", "missing-grower")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown grower slug", result.stderr)

    def test_non_wgs84_crs_is_rejected(self) -> None:
        boundary = (
            self.grower_dir
            / "farms"
            / "test-farm"
            / "boundary"
            / "field_boundaries.geojson"
        )
        document = json.loads(boundary.read_text(encoding="utf-8"))
        document["crs"] = {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:EPSG::3857"},
        }
        boundary.write_text(json.dumps(document), encoding="utf-8")
        result = self._run("--grower", "test-grower")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("EPSG:4326", result.stderr)


if __name__ == "__main__":
    unittest.main()
