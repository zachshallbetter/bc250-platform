"""LAB-014: no simulated hardware outcome without a stage citation or an explicit modeled/synthetic label.

Covers every event, final_state value and modeled assertion of all six scenarios, plus
fault-tick and short-run variants. Nothing here touches hardware.
"""
import unittest

import server

BOOT_OUTCOMES = {("firmware", "synthetic_ready"), ("memory", "trained"), ("apu", "enumerated"), ("system", "ready")}
STAGE_ASSERTIONS = {"memory_trained", "ready"}


def requests():
    out = [{"scenario": s} for s in server.SCENARIOS]
    out += [{"scenario": "fan_tach_loss", "fault_tick": t} for t in (3, 4, 5, 6)]
    out += [{"scenario": "watchdog_timeout", "fault_tick": t} for t in (5, 6, 9)]
    out += [{"scenario": "power_good_timeout", "fault_tick": 3}]
    out += [{"scenario": s, "max_ticks": n} for s in ("nominal_boot", "fan_tach_loss") for n in (1, 3, 5)]
    out += [{"scenario": s, "variant_profile": "community"} for s in server.SCENARIOS]
    return out


def cited_stages(result):
    return {e["boot_chain"]["stage"] for e in result["events"] if "boot_chain" in e}


class OutcomeLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = [(r, server.simulate(r)) for r in requests()]

    def test_every_event_has_a_basis(self):
        for request, result in self.results:
            for event in result["events"]:
                with self.subTest(request=request, event=event["event"]):
                    self.assertIn(event["basis"], server.OUTCOME_BASES)
                    self.assertNotEqual(event["basis"], "initial")
                    chain = event.get("boot_chain")
                    if event["basis"] == "cited_stage":
                        self.assertEqual(chain["status"], "modeled_unverified")
                    if chain is not None and chain["status"] == "synthetic_fault_injected":
                        self.assertEqual(event["basis"], "synthetic_fault")
                    if chain is None:
                        self.assertNotEqual(event["basis"], "cited_stage")

    def test_every_final_state_value_is_labeled(self):
        initial = {"system": "starting", "rails": "off", "firmware": "unknown", "fan": "unknown",
                   "memory": "unknown", "apu": "unknown"}
        for request, result in self.results:
            basis = result["final_state_basis"]
            self.assertEqual(set(basis), set(result["final_state"]), request)
            stages = cited_stages(result)
            for key, value in result["final_state"].items():
                with self.subTest(request=request, key=key, value=value):
                    entry = basis[key]
                    self.assertIn(entry["basis"], server.OUTCOME_BASES)
                    if value != initial[key]:
                        self.assertNotEqual(entry["basis"], "initial")
                    self.assertLessEqual(set(entry["stages"]), stages)
                    if (key, value) in BOOT_OUTCOMES:
                        self.assertEqual(entry["basis"], "cited_stage")
                        self.assertTrue(entry["stages"])

    def test_every_modeled_assertion_is_labeled(self):
        for request, result in self.results:
            self.assertEqual(result["observed_assertions"], result["modeled_assertions"], request)
            self.assertEqual(list(result["assertion_basis"]), result["modeled_assertions"], request)
            stages = cited_stages(result)
            for name, entry in result["assertion_basis"].items():
                with self.subTest(request=request, assertion=name):
                    self.assertIn(entry["basis"], server.OUTCOME_BASES)
                    self.assertNotEqual(entry["basis"], "initial")
                    self.assertLessEqual(set(entry["stages"]), stages)
                    if name in STAGE_ASSERTIONS:
                        self.assertEqual(entry["basis"], "cited_stage")
                        self.assertTrue(entry["stages"])

    def test_envelope_and_scenarios_unchanged(self):
        for request, result in self.results:
            self.assertEqual(result["evidence"]["origin"], "synthetic_model")
            self.assertEqual(result["authorized_hardware_operations"], [])
            self.assertEqual(result["model_version"], "python-control-v0.4")
        for scenario in server.SCENARIOS:
            self.assertTrue(server.simulate({"scenario": scenario})["success"], scenario)
        st = server.self_test()
        self.assertEqual((st["passed"], st["test_count"]), (True, 7))

    def test_traces_stay_deterministic(self):
        for scenario in server.SCENARIOS:
            a, b = server.simulate({"scenario": scenario}), server.simulate({"scenario": scenario})
            self.assertEqual(a["trace_sha256"], b["trace_sha256"], scenario)


if __name__ == "__main__":
    unittest.main()
