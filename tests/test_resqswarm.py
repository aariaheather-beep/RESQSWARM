"""End-to-end verification tests for RESQSWARM."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

from agents.coordinator_agent import CoordinatorAgent
from agents.weather_agent import WeatherAgent
import database as db
from engine.simulation import trigger_hyderabad_flood_scenario
from utils.map_utils import build_hyderabad_map


class TestResqswarmEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_resqswarm.db"
        db.init_db(self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_weather_agent_simulated_and_fallback(self) -> None:
        agent = WeatherAgent()
        sim = agent.evaluate(force_simulated=True, simulated_rainfall_override=50.0)
        self.assertEqual(sim.risk_level, "SEVERE")
        self.assertIn("SIMULATED", sim.data_source)
        self.assertTrue(sim.requires_flood_capable_fleet)

        with patch("agents.weather_agent.requests.get", side_effect=OSError("offline")):
            fb = agent.evaluate(force_simulated=False)
            self.assertIn("SIMULATED_FALLBACK", fb.data_source)
            self.assertEqual(fb.risk_level, "SEVERE")

        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "current": {
                "temperature_2m": 29.0,
                "rain": 0.0,
                "wind_speed_10m": 8.0,
                "weather_code": 1,
            }
        }
        mock_resp.raise_for_status.return_value = None
        with patch("agents.weather_agent.requests.get", return_value=mock_resp):
            live = agent.evaluate(force_simulated=False)
            self.assertEqual(live.data_source, "LIVE_API (Open-Meteo)")
            self.assertEqual(live.risk_level, "LOW")

    def test_full_hyderabad_flood_swarm_and_approval_lifecycle(self) -> None:
        report = trigger_hyderabad_flood_scenario(
            rainfall_mm_h=45.0,
            block_musi_bridge=True,
            block_begumpet_underpass=True,
            reset_baseline=True,
            force_simulated_weather=True,
            db_path=self.db_path,
        )
        self.assertTrue(report.validation_passed, report.validation_errors)
        self.assertEqual(len(report.demands), 3)
        self.assertEqual(len(report.delivery_plans), 3)

        # Ensure flooded roads were explicitly rejected and not used in any plan
        rejected_ids = {r["road_id"] for r in report.rejected_routes}
        self.assertIn("RD-01", rejected_ids)
        self.assertIn("RD-04", rejected_ids)
        for p in report.delivery_plans:
            self.assertNotIn(p["road_id"], rejected_ids)

        # Check top priority plan goes to Chaderghat (CRITICAL)
        top_plan = report.delivery_plans[0]
        self.assertEqual(top_plan["community_id"], "COM-HYD-01")

        # Check Event Occurrence Probabilities & Agent Explanations/Timestamps
        self.assertEqual(len(report.event_probabilities), 3)
        top_prob = report.event_probabilities[0]
        self.assertGreater(top_prob["overall_escalation_probability_pct"], 50.0)
        self.assertTrue(report.timestamp_utc)
        self.assertTrue(report.decision_explanation)
        self.assertTrue(report.weather["decision_explanation"])
        self.assertTrue(report.demands[0]["decision_explanation"])

        # Record pre-approval supplier inventory
        suppliers_before = {
            s["id"]: s["inventory"]
            for s in db.fetch_suppliers_with_inventory(self.db_path)
        }
        sup_id = top_plan["supplier_id"]
        water_before = suppliers_before[sup_id]["water_liters"]

        # Approve & dispatch top plan
        res_app = db.approve_delivery_plan(top_plan["id"], db_path=self.db_path)
        self.assertTrue(res_app["ok"], res_app["message"])

        suppliers_after = {
            s["id"]: s["inventory"]
            for s in db.fetch_suppliers_with_inventory(self.db_path)
        }
        expected_water = water_before - top_plan["allocated_items"]["water_liters"]
        self.assertEqual(suppliers_after[sup_id]["water_liters"], expected_water)

        vehicles = {v["id"]: v for v in db.fetch_vehicles(self.db_path)}
        self.assertEqual(vehicles[top_plan["vehicle_id"]]["status"], "DISPATCHED")

        # Mark delivered -> frees vehicle and resolves incident
        res_del = db.mark_plan_delivered(top_plan["id"], db_path=self.db_path)
        self.assertTrue(res_del["ok"], res_del["message"])
        vehicles_after = {v["id"]: v for v in db.fetch_vehicles(self.db_path)}
        self.assertEqual(vehicles_after[top_plan["vehicle_id"]]["status"], "AVAILABLE")

        incidents = {i["id"]: i for i in db.fetch_incidents(self.db_path)}
        self.assertEqual(incidents[top_plan["incident_id"]]["status"], "RESOLVED")

        # Reject second plan -> stock untouched
        second_plan = report.delivery_plans[1]
        res_rej = db.reject_delivery_plan(second_plan["id"], db_path=self.db_path)
        self.assertTrue(res_rej["ok"])

    def test_map_generation(self) -> None:
        report = CoordinatorAgent(db_path=self.db_path).run_swarm(force_simulated_weather=True)
        fmap = build_hyderabad_map(
            communities=db.fetch_communities(self.db_path),
            suppliers=db.fetch_suppliers_with_inventory(self.db_path),
            roads=db.fetch_roads(self.db_path),
            delivery_plans=report.delivery_plans,
        )
        html = fmap.get_root().render()
        self.assertIn("Chaderghat", html)
        self.assertIn("RESQSWARM TACTICAL LEGEND", html)

    def test_streamlit_all_pages_render_without_exception(self) -> None:
        app_path = str(Path(__file__).resolve().parent.parent / "app.py")
        at = AppTest.from_file(app_path, default_timeout=20).run()
        self.assertFalse(at.exception, at.exception)

        pages = [
            "Disaster Simulation & Intake",
            "Multi-Agent Intelligence",
            "Logistics, Inventory & Fleet",
            "Delivery Dispatch & Approvals",
            "Command Overview",
        ]
        for page_name in pages:
            at.radio[0].set_value(page_name).run()
            self.assertFalse(at.exception, f"Exception on {page_name}: {at.exception}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
