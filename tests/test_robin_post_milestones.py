"""Check the P3.00 POST observations used to design VIRT-015 fixtures.

The expected codes come from the pinned one-board timeline and MRS3
observation linked in research/firmware/ROBIN-BOOT-EVIDENCE.md.
"""

import csv
import unittest
from decimal import Decimal
from pathlib import Path


MILESTONES = Path(__file__).resolve().parents[1] / "research/firmware/robin-p300-post-milestones.csv"


class RobinPostMilestoneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with MILESTONES.open(encoding="utf-8", newline="") as source:
            cls.rows = list(csv.DictReader(source))

    def codes(self, branch):
        return [row["post_codes"] for row in self.rows if row["branch"] == branch]

    def test_default_clock_common_prefix(self):
        self.assertEqual(
            self.codes("shared"),
            [
                "EA00E0FC", "EA00E0D4", "EA00E013", "EA00E0E8", "EA00E0FB",
                "EA00E0C0", "EA00E050", "EA00E0D3", "EA00E0C1",
            ],
        )

    def test_success_reaches_memory_test_then_x86_and_ami(self):
        self.assertEqual(
            self.codes("success"),
            ["EA000000-EA0000FF", "EA00E0D0 EA00E0FD", "B000xxxx"],
        )

    def test_post_key_halt_stops_before_the_memory_test(self):
        self.assertEqual(self.codes("post_key_halt"), ["EA00EE40"])
        halt = next(row for row in self.rows if row["branch"] == "post_key_halt")
        progress = next(row for row in self.rows if row["branch"] == "success")
        self.assertEqual(halt["reference"], "umc_key_marker")
        self.assertEqual(progress["reference"], "umc_key_marker")
        self.assertEqual(Decimal(halt["elapsed_ms"]), Decimal("79.5"))
        self.assertLess(Decimal(halt["elapsed_ms"]), Decimal(progress["elapsed_ms"]))

    def test_mrs3_halt_has_no_general_timing_or_later_milestones(self):
        mrs3 = [row for row in self.rows if row["branch"] == "mrs3_halt"]
        self.assertEqual(self.codes("mrs3_halt"), ["EA00DDFF"])
        self.assertEqual(mrs3[0]["reference"], "abl_start")
        self.assertEqual(mrs3[0]["elapsed_ms"], "")

    def test_timing_is_ordered_within_each_measured_branch(self):
        self.assertEqual(len(self.rows), 14)
        for branch, reference, expected in (
            ("shared", "abl_start", (0, 117, 118, 235, 412, 500, 523, 541, 632)),
            ("success", "umc_key_marker", (357, 405, 3100)),
        ):
            with self.subTest(branch=branch):
                rows = [row for row in self.rows if row["branch"] == branch]
                self.assertTrue(all(row["reference"] == reference for row in rows))
                times = [Decimal(row["elapsed_ms"]) for row in rows]
                self.assertEqual(times, list(expected))
