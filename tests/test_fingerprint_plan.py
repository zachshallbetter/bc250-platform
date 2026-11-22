"""Fingerprints cannot self-authorize physical operations."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("fingerprint_plan", ROOT / "tools/fingerprint_plan.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
EXAMPLE = json.loads((ROOT / "fixtures/board-fingerprint.example.json").read_text())


class FingerprintPlanTests(unittest.TestCase):
    def test_default_uninspected_is_review_only(self):
        result = MODULE.advise(EXAMPLE)
        self.assertEqual(result["authorized_operations"], [])
        self.assertTrue(result["review_required"])
        self.assertIsNone(result["hardware_safe"])
        self.assertTrue(any("J2001" in s for s in result["review_reasons"]))

    def test_self_claimed_external_review_never_authorizes(self):
        specimen = copy.deepcopy(EXAMPLE)
        specimen["stage"] = "post_commission_inventory"
        specimen["gates"] = {
            "pre_power": "human_review_claimed",
            "live_inventory": "human_review_claimed",
            "installation": "human_review_claimed",
        }
        result = MODULE.advise(specimen)
        self.assertEqual(result["authorized_operations"], [])
        self.assertTrue(result["review_required"])
        self.assertIsNone(result["hardware_safe"])

    def test_unverified_source_revision_is_not_accepted_as_known(self):
        specimen = copy.deepcopy(EXAMPLE)
        specimen["source_baseline"]["gencad_sha256"] = "f" * 64
        report = MODULE.advise(specimen)
        self.assertTrue(any("GenCAD SHA" in x for x in report["review_reasons"]))

    def test_invalid_record_is_rejected(self):
        specimen = copy.deepcopy(EXAMPLE)
        specimen["unknown_command"] = "flash_spi"
        with self.assertRaises(ValueError):
            MODULE.advise(specimen)

    def test_observed_exact_text_is_candidate_not_approval(self):
        specimen = copy.deepcopy(EXAMPLE)
        part = specimen["components"][0]
        part["observed_marking"] = "MX25L12872FM2I-10G"
        part["observation_method"] = "human_visual"
        part["resolution"] = "matches_gencad_candidate"
        part["evidence_refs"] = ["photo://example-not-real"]
        report = MODULE.advise(specimen)
        matched = report["candidate_components"][0]
        self.assertEqual(matched["matching_source_ids_exact_text_only"], ["BOARDVIEW-001"])
        self.assertFalse(matched["independently_verified"])
        self.assertEqual(report["authorized_operations"], [])


if __name__ == "__main__":
    unittest.main()
