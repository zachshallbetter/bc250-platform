"""Tests for the SMN consumption classifier (#183 smallest-next-experiment engine).

Validates the stored-identity vs polled-gate vs unused classification on
synthetic event streams. No firmware is read.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research/virt"))

import bringup_analysis as ba  # noqa: E402


class SmnConsumptionClassifierTests(unittest.TestCase):
    def test_stored_identity_read_then_consumed(self):
        c = ba.SmnConsumptionClassifier()
        c.smn_read(0xFFFF025C, 0x0145D014, 0xABCD1234)   # read a distinctive value
        c.mem_write(0xFFFF0260, 0x0007EF10, 0xABCD1234)  # store it into a struct
        c.mem_read(0xFFFF6540, 0x0007EF10)               # consumed much later
        v = c.classify()[0x0145D014]
        self.assertEqual(v["role"], "stored_identity")
        self.assertEqual(v["store_pc"], 0xFFFF0260)
        self.assertEqual(v["consume_pcs"], [0xFFFF6540])

    def test_polled_gate_read_in_place(self):
        c = ba.SmnConsumptionClassifier()
        # Same PC reads the register repeatedly (a wait loop), value settles.
        for _ in range(5):
            c.smn_read(0xFFFF0708, 0x0145E000, 0x1)
        v = c.classify()[0x0145E000]
        self.assertEqual(v["role"], "polled_gate")
        self.assertEqual(v["reads"], 5)

    def test_stored_but_never_consumed(self):
        c = ba.SmnConsumptionClassifier()
        c.smn_read(0xFFFF0300, 0x01025034, 0x55AA55AA)
        c.mem_write(0xFFFF0304, 0x0007EF20, 0x55AA55AA)
        v = c.classify()[0x01025034]
        self.assertEqual(v["role"], "stored_unread")

    def test_read_once_unused(self):
        c = ba.SmnConsumptionClassifier()
        c.smn_read(0xFFFF0400, 0x0145A300, 0x9)
        v = c.classify()[0x0145A300]
        self.assertEqual(v["role"], "read_once_unused")

    def test_zero_value_not_falsely_linked(self):
        # A later store of 0 must not be attributed to an SMN read that returned 0.
        c = ba.SmnConsumptionClassifier()
        c.smn_read(0xFFFF0500, 0x0145D3B8, 0x0)
        c.mem_write(0xFFFF0504, 0x0007EF30, 0x0)   # unrelated zero store
        c.mem_read(0xFFFF0600, 0x0007EF30)
        v = c.classify()[0x0145D3B8]
        self.assertNotEqual(v["role"], "stored_identity")
        self.assertTrue(v["ambiguous_zero"])

    def test_equal_values_from_two_addresses_are_ambiguous(self):
        # Regression (#185 review): two SMN addresses return the same value, which
        # is then stored and reloaded. The event stream cannot attribute the load
        # to either producer, so BOTH must be 'ambiguous' -- not one identity + one
        # unread (the old next(iter(producers)) bug).
        c = ba.SmnConsumptionClassifier()
        c.smn_read(0xFFFF0100, 0x0145D014, 0x44)
        c.smn_read(0xFFFF0200, 0x0145A32C, 0x44)   # same value, different address
        c.mem_write(0xFFFF0300, 0x0007EF00, 0x44)  # origin ambiguous
        c.mem_read(0xFFFF6540, 0x0007EF00)         # cannot attribute
        v = c.classify()
        for addr in (0x0145D014, 0x0145A32C):
            self.assertEqual(v[addr]["role"], "ambiguous", hex(addr))
            self.assertTrue(v[addr]["ambiguous"], hex(addr))
            self.assertNotEqual(v[addr]["role"], "stored_identity")
            self.assertNotEqual(v[addr]["role"], "stored_unread")

    def test_attribution_is_always_heuristic(self):
        # Value matching is kept separate from proven dataflow: every record says
        # so, even a clean unique match.
        c = ba.SmnConsumptionClassifier()
        c.smn_read(0xFFFF0100, 0x0145D014, 0xABCD1234)
        c.mem_write(0xFFFF0104, 0x0007EF00, 0xABCD1234)
        c.mem_read(0xFFFF6540, 0x0007EF00)
        v = c.classify()[0x0145D014]
        self.assertEqual(v["role"], "stored_identity")
        self.assertEqual(v["attribution"], "value_match_heuristic")
        self.assertFalse(v["ambiguous"])

    def test_overwrite_breaks_consumption_link(self):
        # If the holding slot is overwritten with an unrelated value, a later read
        # of it is not a consumption of the SMN read.
        c = ba.SmnConsumptionClassifier()
        c.smn_read(0xFFFF0700, 0x0145BA14, 0xFEEDFACE)
        c.mem_write(0xFFFF0704, 0x0007EF40, 0xFEEDFACE)  # stored
        c.mem_write(0xFFFF0708, 0x0007EF40, 0x12345678)  # overwritten, unrelated
        c.mem_read(0xFFFF0800, 0x0007EF40)               # reads the new value
        v = c.classify()[0x0145BA14]
        self.assertEqual(v["role"], "stored_unread")
        self.assertEqual(v["consume_pcs"], [])


if __name__ == "__main__":
    unittest.main()
