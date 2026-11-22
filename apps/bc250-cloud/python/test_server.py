"""Cloud-only Python API regressions (no Rust toolchain or hardware required)."""
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import server


class ModelTests(unittest.TestCase):
    def test_every_allowlisted_scenario_is_computed(self):
        for scenario in server.SCENARIOS:
            with self.subTest(scenario=scenario):
                run = server.simulate({"scenario": scenario})
                self.assertTrue(run["success"], run["missing_assertions"])
                self.assertEqual(run["mode"], "simulation")
                self.assertEqual(run["evidence"]["origin"], "synthetic_model")
                self.assertEqual(run["evidence"]["risk_level"], "L0")
                self.assertFalse(run["source_reference"]["physical_revision_verified"])
                self.assertEqual(run["authorized_hardware_operations"], [])
                self.assertEqual(len(run["trace_sha256"]), 64)
                self.assertEqual(run, server.simulate({"scenario": scenario}))

    def test_virtual_timeout_does_not_fake_fault(self):
        r = server.simulate({"scenario": "fan_tach_loss", "max_ticks": 3, "fault_tick": 6})
        self.assertFalse(r["success"])
        self.assertIn("fault_detected", r["missing_assertions"])
        self.assertNotIn("shutdown_modeled", [e["event"] for e in r["events"]])

    def test_rejects_unauthorized_or_unbounded_inputs(self):
        bad = (
            {"scenario": "nominal_boot", "target_environment": "physical"},
            {"scenario": "nominal_boot", "approval_id": "forged"},
            {"scenario": "nominal_boot", "max_ticks": True},
            {"scenario": "nominal_boot", "max_ticks": 33},
            {"scenario": "fan_tach_loss", "fault_tick": 2},
            {"scenario": "flash_identity_conflict", "fault_tick": 4},
            {"scenario": "arbitrary_script"},
            {"scenario": "nominal_boot", "variant_profile": "secret"},
            ["nominal_boot"],
        )
        for request in bad:
            with self.subTest(request=request), self.assertRaises(ValueError):
                server.simulate(request)

    def test_preserves_alternative_component_claims(self):
        catalog = {c["designator"]: c for c in server.component_catalog()}
        self.assertIn("Macronix", catalog["BIOS_A1"]["gencad_part"])
        self.assertIn("25Q168JVSQ", catalog["BIOS_A1"]["community_part"])
        self.assertEqual(catalog["SIO1_R"]["community_part"], "Macronix MX25L4006E")
        self.assertTrue(all(not c["physical_identity_verified"] for c in catalog.values()))
        c = server.simulate({"scenario": "flash_identity_conflict", "variant_profile": "community"})
        self.assertEqual(c["final_state"]["system"], "review_required")
        self.assertEqual(c["selected_flash_claims"]["SIO1_R"], "Macronix MX25L4006E (source claim)")

    def test_replay_uses_stable_semantic_focus(self):
        request = {"actions": ["navigate_right", "confirm", "navigate_right", "back", "navigate_left"]}
        r = server.replay_scene(request)
        self.assertEqual(r, server.replay_scene(request))
        self.assertEqual(r["events"][0]["focus_id"], "home.media")
        self.assertEqual(r["events"][2]["focus_id"], "home.media")
        self.assertEqual(r["final_state"]["focus_id"], "home.games")
        self.assertEqual(r["authorized_hardware_operations"], [])
        for req in ({"actions": ["firmware_flash"]}, {"actions": ["back"] * 65}, {"commands": []}):
            with self.subTest(req=req), self.assertRaises(ValueError):
                server.replay_scene(req)


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.httpd.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def get(self, path):
        with urlopen(self.base + path, timeout=4) as response:
            return response.status, response.headers, response.read()

    def post(self, path, obj):
        data = json.dumps(obj).encode()
        return urlopen(Request(self.base + path, data=data,
                               headers={"Content-Type": "application/json"},
                               method="POST"), timeout=4)

    def test_endpoints_and_workbench(self):
        _, _, html = self.get("/")
        self.assertIn(b"Engineering Workbench", html)
        self.assertIn(b"MODEL ONLY", html)
        for path in ("/healthz", "/v1/model", "/v1/components", "/v1/scenarios", "/v1/scene"):
            status, _, content = self.get(path)
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(content))
        _, _, body = self.get("/v1/self-test")
        result = json.loads(body)
        self.assertTrue(result["passed"])
        self.assertEqual(result["test_count"], 7)

    def test_http_simulation_and_scene_replay(self):
        with self.post("/v1/simulations", {"scenario": "fan_tach_loss"}) as response:
            result = json.loads(response.read())
        self.assertTrue(result["success"])
        self.assertEqual(result["final_state"]["system"], "shutdown")
        with self.post("/v1/scene/replay", {"actions": ["navigate_right", "confirm"]}) as response:
            state = json.loads(response.read())["final_state"]
        self.assertEqual(state["opened_id"], "home.media")

    def test_http_rejects_physical_attempt_and_excess_body(self):
        with self.assertRaises(HTTPError) as err:
            self.post("/v1/simulations", {"scenario": "nominal_boot", "target_environment": "physical"})
        self.assertEqual(err.exception.code, 400)
        request = Request(self.base + "/v1/simulations",
                          data=json.dumps({"scenario": "nominal_boot", "note": "x" * 9000}).encode(),
                          method="POST", headers={"Content-Type": "application/json"})
        with self.assertRaises(HTTPError) as err:
            urlopen(request, timeout=4)
        self.assertEqual(err.exception.code, 413)


if __name__ == "__main__":
    unittest.main()
