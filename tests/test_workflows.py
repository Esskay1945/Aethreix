import base64
import io
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from PIL import Image

from server.agent.fusion import calculate_calibrated_confidence
from server.agent.orchestrator import OrbitalAgent
from server.benchmarks.benchmark_runner import BenchmarkRunner
from server.data.stac_pipeline import CatalogUnavailable, query_stac_scenes
from server.main import agent, app


AOI = {"type": "Polygon", "coordinates": [[[0, 0], [0.01, 0], [0, 0.01], [0, 0]]]}
PAYLOAD = {"location": {"lat": 0, "lon": 0}, "aoi": AOI, "selectedYear": 2023,
           "query": "What changed between 2019 and 2023?"}
CATALOG = {"scenes": [], "status": "available", "truncated": False}
OPTICAL = {"status": "success", "data_quality": "real_multispectral", "findings": {}}


class APIWorkflows(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"MISSION_DB": os.path.join(folder, "test.sqlite3"),
                                                 "ORBITAL_PASSWORD": "", "EE_PROJECT_ID": ""}))
        self.enterContext(patch("server.services.earth_engine._ensure_initialized", return_value=False))
        self.catalog = self.enterContext(patch("server.agent.orchestrator.query_stac_scenes", return_value=CATALOG))
        self.client = self.enterContext(TestClient(app))

    def test_liveness_and_provider_status(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "online"})
        self.assertEqual(self.client.get("/api/status").json()["status"], "degraded")

    def test_quick_stats_passes_polygon_and_zero_coordinate(self):
        with patch("server.main.get_enhanced_indices", return_value={"status": "success"}) as compute:
            response = self.client.post("/api/ee/enhanced-indices", json={"lat": 0, "lon": 0, "year": 2023, "aoi": AOI})
        self.assertEqual(response.status_code, 200)
        compute.assert_called_once_with(0, 0, 2023, 5000, AOI)

    def test_invalid_aoi_is_rejected(self):
        response = self.client.post("/api/mission", json={**PAYLOAD, "aoi": {"type": "Point", "coordinates": [220, 0]}})
        self.assertEqual(response.status_code, 422)

    def test_mission_replay_uses_saved_geometry_and_runs_once(self):
        with patch.object(agent.optical_specialist, "execute", return_value=OPTICAL) as optical, \
             patch.object(agent.change_specialist, "execute", return_value={"status": "no_data"}) as change, \
             patch.object(agent.sar_specialist, "execute", return_value={"status": "not_available"}):
            created = self.client.post("/api/mission", json=PAYLOAD)
            self.assertEqual(created.status_code, 200)
            path = "/api/mission/" + created.json()["id"]
            first = self.client.get(path + "/stream").text
            second = self.client.get(path + "/stream").text
            self.assertEqual(first, second)
            self.assertIn("event: mission_complete", first)
            event_id = first.splitlines()[0].removeprefix("id: ")
            resumed = self.client.get(path + "/stream", headers={"Last-Event-ID": event_id}).text
            self.assertNotIn("event: mission_start", resumed)
            self.assertIn("event: mission_complete", resumed)
            result = self.client.get(path).json()["results"]
        self.assertEqual(result["observation"]["aoi"], AOI)
        self.assertEqual(result["observation"]["year"], 2023)
        self.assertEqual(result["observation"]["from_year"], 2019)
        self.assertEqual(change.call_args.args[1]["aoi"], AOI)
        optical.assert_called_once()
        change.assert_called_once()
        self.catalog.assert_called_once()

    def test_direct_change_is_multispectral_only(self):
        req = {"latitude": 0, "longitude": 0, "year_baseline": 2019, "year_target": 2023, "aoi": AOI}
        self.assertEqual(self.client.post("/api/orbital/change", json=req).json()["status"], "not_available")
        self.assertEqual(self.client.post("/api/orbital/change", json={**req, "year_baseline": 2023}).status_code, 422)

    def test_image_submission_without_gps_has_explanation(self):
        image = io.BytesIO()
        Image.new("RGB", (4, 4)).save(image, format="PNG")
        response = self.client.post("/api/orbital/query", json={
            **PAYLOAD, "image_base64": base64.b64encode(image.getvalue()).decode(),
        })
        self.assertIn("does not contain GPS", response.json()["text"])

    def test_remote_operator_sign_in(self):
        with patch.dict(os.environ, {"ORBITAL_PASSWORD": "local-test-secret"}):
            self.assertEqual(self.client.get("/api/status").status_code, 401)
            self.assertEqual(self.client.get("/api/status", auth=("orbital", "local-test-secret")).status_code, 200)


class EvidenceWorkflows(unittest.TestCase):
    def test_optical_measurements_have_no_automatic_abstention(self):
        self.assertFalse(calculate_calibrated_confidence(OPTICAL, None, None)[1])
        self.assertTrue(calculate_calibrated_confidence(OPTICAL, None, {"status": "no_data"})[1])

    def test_catalogue_preserves_zero_cloud_and_reports_truncation(self):
        item = {"id": "scene-a", "properties": {"eo:cloud_cover": 0, "datetime": "2023-01-01T00:00:00Z"}}
        next_link = {"rel": "next", "href": "https://stac.dataspace.copernicus.eu/v1/search?cursor=abc"}
        page = Mock(status_code=200)
        page.json.return_value = {"features": [item], "links": [next_link]}
        with patch("server.data.stac_pipeline.requests.get", return_value=page) as get:
            result = query_stac_scenes(0, 0, 2019, 2023)
        self.assertEqual(get.call_count, 3)
        self.assertEqual(len(result["scenes"]), 1)
        self.assertEqual(result["scenes"][0]["cloud_cover"], 0)
        self.assertTrue(result["truncated"])

    def test_catalogue_outage_is_distinct_from_no_scenes(self):
        with patch("server.data.stac_pipeline.requests.get", return_value=Mock(status_code=503)):
            with self.assertRaises(CatalogUnavailable):
                query_stac_scenes(0, 0, 2019, 2023)

    def test_timeline_provides_default_and_explicit_year_overrides(self):
        planner = OrbitalAgent()
        self.assertEqual(planner.plan_mission("Analyze changes", 2022)["temporal_params"]["to_year"], 2022)
        self.assertEqual(planner.plan_mission("Analyze changes from 2018 to 2020", 2022)["temporal_params"]["to_year"], 2020)
        self.assertEqual(planner.plan_mission("Inspect vegetation in 2021", 2022)["temporal_params"]["to_year"], 2021)

    def test_change_area_comes_from_measured_mask(self):
        measured = {"status": "success", "area_metrics": {"total_changed_area_sq_km": 1.5,
                    "total_change_percentage": 25, "valid_coverage_percentage": 75},
                    "baseline": {"ndvi": .8, "ndwi": 0, "ndbi": 0},
                    "target": {"ndvi": .1, "ndwi": 0, "ndbi": .55},
                    "deltas": {"ndvi_change": -.7, "ndwi_change": 0, "ndbi_change": .55}}
        with patch("server.agent.specialists.check_earth_engine_status", return_value={"status": "connected"}), \
             patch("server.agent.specialists.get_bitemporal_indices", return_value=measured):
            metrics = agent.change_specialist.execute("change", {})["metrics"]
        self.assertEqual(metrics["total_changed_area_sq_km"], 1.5)
        self.assertEqual(metrics["total_change_percentage"], 25)
        self.assertNotIn("built_up_expansion_ha", metrics)

    def test_benchmark_counts_zero_change_and_excludes_unknowns(self):
        simulated = Mock()
        test = {"query": "What changed?", "location": {"lat": 0, "lon": 0}, "expected": {"has_change": False}}
        simulated.execute_pipeline.return_value = {"quantitative_metrics": {"total_changed_area_sq_km": 0},
                                                   "geojson_mask": {"type": "FeatureCollection", "features": []}}
        self.assertTrue(BenchmarkRunner().run_single_test(test, simulated)["is_correct"])
        simulated.execute_pipeline.return_value = {"abstained": True}
        self.assertIsNone(BenchmarkRunner().run_single_test(test, simulated)["is_correct"])


if __name__ == "__main__":
    unittest.main()
