"""Simulation-only schema, policy, state-machine, provenance and CLI tests."""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("sim_experiment", ROOT / "tools/sim_experiment.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SimulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads((ROOT / "schemas/experiment.schema.json").read_text())
        cls.evidence_schema = json.loads((ROOT / "schemas/evidence.schema.json").read_text())
        Draft202012Validator.check_schema(cls.schema)
        Draft202012Validator.check_schema(cls.evidence_schema)

    def fixture(self, name="nominal-boot.json"):
        return json.loads((ROOT / "experiments/examples" / name).read_text())

    def test_schema_validates_original_and_simulation_fixtures(self):
        for name in ("read-only-inventory.json", "nominal-boot.json", "fan-tach-loss.json", "power-good-timeout.json"):
            data = self.fixture(name)
            self.assertFalse(list(Draft202012Validator(self.schema).iter_errors(data)), name)

    def test_trace_deterministic_and_evidence_schema_valid(self):
        manifest = self.fixture()
        first = module.run_simulation(manifest)
        second = module.run_simulation(manifest)
        self.assertEqual(first, second)
        self.assertEqual(first["mode"], "simulation")
        self.assertEqual(first["evidence_grade"], "MODEL_ONLY")
        self.assertEqual(len(first["manifest_sha256"]), 64)
        self.assertFalse(list(Draft202012Validator(self.evidence_schema).iter_errors(first)))

    def test_failure_modes_modeled_not_hardware(self):
        for name in ("fan-tach-loss.json", "power-good-timeout.json"):
            report = module.run_simulation(self.fixture(name))
            self.assertTrue(report["success"])
            self.assertIn("safe_shutdown", report["assertions"])
            self.assertEqual(report["events"][-1]["event"], "shutdown_modeled")

    def test_invalid_schemas_rejected(self):
        for change in (
            {"permission_level": "0"},
            {"unexpected_command": "sudo flashrom"},
            {"timeout_seconds": -10},
            {"scenario": "arbitrary_shell"},
        ):
            bad = self.fixture()
            bad.update(change)
            with self.subTest(change=change), self.assertRaises(module.ExperimentRejected):
                module.run_simulation(bad)

    def test_fail_closed_authorization(self):
        for change in (
            {"permission_level": 1},
            {"permission_level": 3},
            {"target_environment": "experimental"},
            {"approval_id": "fake-authorization"},
            {"success_criteria": ["no_hardware_writes"]},
            {"success_criteria": ["powered_on", "fan_ok", "no_hardware_writes", "anything"]},
        ):
            bad = self.fixture()
            bad.update(change)
            with self.subTest(change=change), self.assertRaises(module.ExperimentRejected):
                module.run_simulation(bad)

    def test_legacy_inventory_requires_explicit_scenario(self):
        with self.assertRaises(module.ExperimentRejected):
            module.run_simulation(self.fixture("read-only-inventory.json"))

    def test_fault_is_computed_not_replayed_from_scenario_name(self):
        """Disabling an expected synthetic fault must fail the experiment."""
        manifest = self.fixture("fan-tach-loss.json")
        manifest["simulation_inputs"] = {"fault": "none"}
        report = module.run_simulation(manifest)
        self.assertFalse(report["success"])
        self.assertEqual(report["missing_assertions"], ["fault_detected", "safe_shutdown"])
        self.assertNotIn("shutdown_modeled", [event["event"] for event in report["events"]])
        self.assertEqual(report["classification"]["origin"], "synthetic_model")
        self.assertFalse(list(Draft202012Validator(self.evidence_schema).iter_errors(report)))

    def test_virtual_timeout_fails_expected_fault_assertions(self):
        manifest = self.fixture("power-good-timeout.json")
        manifest["timeout_seconds"] = 1
        result = module.run_simulation(manifest)
        self.assertFalse(result["success"])
        self.assertIn("fault_detected", result["missing_assertions"])
        self.assertEqual([event["tick"] for event in result["events"]], [0])

    def test_fault_tick_changes_real_event_order(self):
        manifest = self.fixture("fan-tach-loss.json")
        manifest["simulation_inputs"] = {"fault": "fan_tach_loss", "fault_tick": 4}
        report = module.run_simulation(manifest)
        self.assertTrue(report["success"])
        self.assertEqual(report["events"][-1]["tick"], 4)
        self.assertIn("ready", [event["event"] for event in report["events"]])
        self.assertEqual(report, module.run_simulation(manifest))

    def test_simulation_options_cannot_escape_allowlist(self):
        manifest = self.fixture()
        manifest["simulation_inputs"] = {"fault": "write_flash", "fault_tick": 2}
        with self.assertRaises(module.ExperimentRejected):
            module.run_simulation(manifest)
        manifest["simulation_inputs"] = {"fault": "none", "command": "sudo"}
        with self.assertRaises(module.ExperimentRejected):
            module.run_simulation(manifest)

    def test_cli_write_once(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "result.json"
            cmd = [sys.executable, str(ROOT / "tools/sim_experiment.py"),
                   str(ROOT / "experiments/examples/nominal-boot.json"), "--output", str(path)]
            done = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(json.loads(path.read_text())["evidence_grade"], "MODEL_ONLY")
            again = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(again.returncode, 2)
            self.assertIn("File exists", again.stderr)


if __name__ == "__main__":
    unittest.main()
