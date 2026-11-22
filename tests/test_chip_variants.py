"""Ensure conflicting BC-250 source claims are retained, not silently normalized."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHIPS = ROOT / "research/chips"
VARIANTS = json.loads((CHIPS / "VARIANTS.json").read_text(encoding="utf-8"))


class VariantProvenanceTests(unittest.TestCase):
    def test_variant_claims_are_complete_and_source_pinned(self):
        records = VARIANTS["records"]
        ids = [r["id"] for r in records]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(records), 7)
        self.assertEqual(len(VARIANTS["boardview_sha256"]), 64)
        self.assertEqual(len(VARIANTS["community_blob_sha"]), 40)
        for entry in records:
            with self.subTest(entry=entry["id"]):
                self.assertIn(entry["state"], ("unresolved", "evidence_review_pending", "resolved_for_this_board"))
                if entry["state"] == "resolved_for_this_board":
                    self.assertTrue(entry.get("resolution_evidence"), "Resolved variants must cite evidence")
                self.assertIn("raw", entry["primary"])
                self.assertIn("raw", entry["community"])
                self.assertEqual(entry["primary"]["source_id"], "BOARDVIEW-001")
                self.assertEqual(entry["community"]["source_id"], "HARDWARE-001")
                self.assertTrue(entry["requirements"])

    def test_literal_community_claims_not_rewritten(self):
        by = {r["id"]: r for r in VARIANTS["records"]}
        self.assertIn("25Q168JVSQ", by["FLASH-BIOS-001"]["community"]["raw"])
        self.assertIn("25Q128", by["FLASH-BIOS-001"]["community"]["interpretation"])
        self.assertIn("MX25L4006E", by["FLASH-SIO-001"]["community"]["raw"])
        self.assertIn("MX25V4035F", by["FLASH-SIO-001"]["primary"]["raw"])
        self.assertIn("PWR_SW", by["CONNECTOR-J2001-004"]["primary"]["raw"])
        self.assertIn("PGD", by["CONNECTOR-J2001-004"]["community"]["raw"])
        self.assertIn("SMB0_DA_ISO", by["CONNECTOR-I2C-001"]["primary"]["raw"])
        self.assertIn("SCL SDA GND", by["CONNECTOR-I2C-001"]["community"]["raw"])

    def test_variant_docs_and_index_exist(self):
        for fname in (
            "VARIANTS.md", "winbond-w25q128jv-community.md",
            "macronix-mx25l4006e-community.md",
            "macronix-mx25l12872f.md", "macronix-mx25v4035f.md",
            "nuvoton-nct6686d.md",
        ):
            self.assertTrue((CHIPS / fname).is_file(), fname)
        index = (CHIPS / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("VARIANTS.md", index)
        self.assertIn("winbond-w25q128jv-community.md", index)
        self.assertIn("macronix-mx25l4006e-community.md", index)


if __name__ == "__main__":
    unittest.main()
