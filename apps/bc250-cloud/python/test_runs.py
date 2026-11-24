"""Workbench run history: bounded, in memory, newest first, never persisted."""
import unittest

import runs
import server


class RunLogTests(unittest.TestCase):
    def test_keeps_the_newest_runs_up_to_capacity(self):
        ticks = iter(range(1_800_000_000, 1_800_000_100))
        log = runs.RunLog(capacity=3, clock=lambda: next(ticks))
        for scenario in ("nominal_boot", "fan_tach_loss", "watchdog_timeout", "power_good_timeout"):
            result = server.simulate({"scenario": scenario})
            log.record("simulation", result["request"], result, runs.simulation_summary(result))
        view = log.view()
        self.assertIs(view["persisted"], False)
        self.assertEqual([r["id"] for r in view["runs"]], [4, 3, 2])
        self.assertEqual(view["runs"][0]["summary"]["scenario"], "power_good_timeout")
        self.assertNotIn("result", view["runs"][0])
        self.assertIsNone(log.get(1))
        self.assertEqual(log.get(2)["request"]["scenario"], "fan_tach_loss")
        self.assertRegex(view["runs"][0]["at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_rejects_unknown_kinds(self):
        with self.assertRaises(ValueError):
            runs.RunLog().record("shell", {}, {}, {})

    def test_settings_summary_counts_results_and_bytes(self):
        result = {"results": [{"accepted": True}, {"accepted": False}],
                  "variable_changes": [{"changed_bytes": [1, 2]}, {"changed_bytes": [7]}]}
        self.assertEqual(runs.settings_summary("p", result),
                         {"profile": "p", "changes": 2, "accepted": 1, "rejected": 1, "changed_bytes": 3})


if __name__ == "__main__":
    unittest.main()
