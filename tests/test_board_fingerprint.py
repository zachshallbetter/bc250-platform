"""Offline board-fingerprint fixture and source-variant contract tests."""
import copy
import json
import unittest
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/board-fingerprint.schema.json").read_text(encoding="utf-8"))
FIXTURE = json.loads((ROOT / "fixtures/board-fingerprint.example.json").read_text(encoding="utf-8"))
VARIANTS = json.loads((ROOT / "research/chips/VARIANTS.json").read_text(encoding="utf-8"))


class BoardFingerprintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Draft202012Validator.check_schema(SCHEMA)
        cls.validator = Draft202012Validator(SCHEMA)

    def test_synthetic_uninspected_fixture_valid(self):
        self.assertEqual(list(self.validator.iter_errors(FIXTURE)), [])
        self.assertEqual(FIXTURE["gates"]["installation"], "blocked")
        self.assertEqual(FIXTURE["gates"]["pre_power"], "unreviewed")
        self.assertEqual(FIXTURE["identity"]["pcb_revision"], None)

    def test_sources_are_pinned_and_variant_ids_known(self):
        self.assertEqual(FIXTURE["source_baseline"]["gencad_sha256"], VARIANTS["boardview_sha256"])
        self.assertEqual(FIXTURE["source_baseline"]["community_blob_sha"], VARIANTS["community_blob_sha"])
        known = {record["id"] for record in VARIANTS["records"]}
        self.assertTrue({d["variant_id"] for d in FIXTURE["discrepancies"]}.issubset(known))
        bios = next(c for c in FIXTURE["components"] if c["designator"] == "BIOS_A1")
        self.assertIn("Winbond 25Q168JVSQ", [x["part_literal"] for x in bios["candidates"]])

    def test_unobserved_component_cannot_claim_confirmed_part(self):
        invalid = copy.deepcopy(FIXTURE)
        invalid["components"][0]["resolution"] = "matches_community_candidate"
        self.assertTrue(list(self.validator.iter_errors(invalid)))

    def test_observed_part_requires_evidence(self):
        invalid = copy.deepcopy(FIXTURE)
        invalid["components"][0]["observation_method"] = "human_visual"
        invalid["components"][0]["observed_marking"] = "MX25L12872F"
        self.assertTrue(list(self.validator.iter_errors(invalid)))
        invalid["components"][0]["evidence_refs"] = ["photos/example-chip.jpg"]
        self.assertEqual(list(self.validator.iter_errors(invalid)), [])

    def test_unknown_fields_and_wrong_type_rejected(self):
        for field, value in (("source_baseline", {"gencad_sha256": "bad"}),
                             ("stage", "flash_the_bios"), ("redacted", False)):
            invalid = copy.deepcopy(FIXTURE)
            invalid[field] = value
            with self.subTest(field=field):
                self.assertTrue(list(self.validator.iter_errors(invalid)))
        invalid = copy.deepcopy(FIXTURE)
        invalid["command"] = "sudo flashrom"
        self.assertTrue(list(self.validator.iter_errors(invalid)))

    def test_pre_power_record_cannot_claim_install_approved(self):
        invalid = copy.deepcopy(FIXTURE)
        invalid["gates"]["installation"] = "human_review_claimed"
        self.assertTrue(list(self.validator.iter_errors(invalid)))

if __name__ == "__main__":
    unittest.main()
