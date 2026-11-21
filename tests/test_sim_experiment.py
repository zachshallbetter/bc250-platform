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
