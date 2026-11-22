"""Source/verification/availability axes cannot mislabel synthetic results."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
CLAIM = json.loads((ROOT / "schemas/evidence-classification.schema.json").read_text())
EVIDENCE = json.loads((ROOT / "schemas/evidence.schema.json").read_text())
MODULE = importlib.util.spec_from_file_location("sim_experiment", ROOT / "tools/sim_experiment.py")
SIM = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(SIM)


class EvidenceContractTests(unittest.TestCase):
    def test_schema_and_valid_classification(self):
        Draft202012Validator.check_schema(CLAIM)
        Draft202012Validator.check_schema(EVIDENCE)
        classification = {"origin": "synthetic_model", "verification": "unverified",
                          "availability": "not_assessed", "risk_level": "L0"}
        self.assertEqual(list(Draft202012Validator(CLAIM).iter_errors(classification)), [])

    def test_model_can_never_be_promoted_by_json(self):
        valid = {"origin": "synthetic_model", "verification": "unverified",
                 "availability": "not_assessed", "risk_level": "L0"}
        for key, value in (("verification", "independently_verified"),
                           ("availability", "supported"), ("risk_level", "L2")):
            bad = copy.deepcopy(valid)
            bad[key] = value
            with self.subTest(key=key):
                self.assertTrue(list(Draft202012Validator(CLAIM).iter_errors(bad)))

    def test_failure_report_still_model_only(self):
        manifest = json.loads((ROOT / "experiments/examples/fan-tach-loss.json").read_text())
        manifest["simulation_inputs"] = {"fault": "none"}
        report = SIM.run_simulation(manifest)
        self.assertFalse(report["success"])
        self.assertTrue(report["missing_assertions"])
        self.assertEqual(report["classification"]["origin"], "synthetic_model")
        self.assertEqual(list(Draft202012Validator(EVIDENCE).iter_errors(report)), [])
        self.assertEqual(list(Draft202012Validator(CLAIM).iter_errors(report["classification"])), [])


if __name__ == "__main__":
    unittest.main()
