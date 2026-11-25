"""Test ordered SPI comparison with synthetic captures."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import psp_spi_compare


FIRST = "10,0x03,0x100,16\n"
SECOND = "20,0x03,0x120,8\n"
STATS = "# stats: txn_dropped=0 pio_overflow=0\n"
IMAGE = "a" * 64
RECORD = {
    "origin": "synthetic", "boot": "cold", "window": "reset-to-loader",
    "window_complete": True, "flash_bytes": 16777216, "spi_sha256": IMAGE,
}


class PspSpiCompareTests(unittest.TestCase):
    def compare(self, reference, candidate, **overrides):
        with tempfile.TemporaryDirectory() as directory:
            left = Path(directory) / "reference.csv"
            right = Path(directory) / "candidate.csv"
            left.write_text(reference, encoding="utf-8")
            right.write_text(candidate, encoding="utf-8")
            return psp_spi_compare.compare(left, RECORD, right, {**RECORD, **overrides})

    def test_matching_reads_ignore_timestamps(self):
        result = self.compare(FIRST + SECOND + STATS, FIRST.replace("10,", "1,", 1) + SECOND + STATS)
        self.assertEqual(result["verdict"], "match")
        self.assertEqual(result["last_matching_read"]["index"], 2)
        self.assertIsNone(result["first_observed_difference"])

    def test_reports_changed_read_or_missing_suffix(self):
        for suffix, length in ((SECOND.replace(",8", ",7"), 7), ("", None)):
            with self.subTest(length=length):
                result = self.compare(FIRST + SECOND + STATS, FIRST + suffix + STATS)
                self.assertEqual(result["verdict"], "mismatch")
                self.assertEqual(result["last_matching_read"]["index"], 1)
                difference = result["first_observed_difference"]
                self.assertEqual(difference["index"], 2)
                self.assertEqual(difference["candidate"], None if length is None else {
                    "opcode": 3, "address": 0x120, "length": length,
                })

    def test_loss_or_unknown_identity_prevents_a_match_claim(self):
        for candidate, options, reason in (
            (FIRST + STATS.replace("overflow=0", "overflow=1"), {}, "reported_capture_losses"),
            (STATS + FIRST, {}, "unknown_capture_losses"),
            (FIRST + STATS, {"spi_sha256": None}, "unknown_spi_digest"),
            (FIRST + STATS, {"origin": "board"}, "missing_matching_spi_backups"),
        ):
            with self.subTest(reason=reason):
                result = self.compare(FIRST + STATS, candidate, **options)
                self.assertEqual(result["verdict"], "incomplete")
                self.assertIn(reason, result["candidate"]["incomplete"])

    def test_different_boot_or_flash_is_incomparable(self):
        result = self.compare(FIRST + STATS, FIRST + STATS, boot="warm", spi_sha256="b" * 64)
        self.assertEqual(result["verdict"], "incomparable")
        self.assertEqual(result["incompatible"], ["different_boot", "different_spi_sha256"])
        self.assertIsNone(result["last_matching_read"])
