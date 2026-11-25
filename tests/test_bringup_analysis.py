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


ALU = dict(reads_flags=False, writes_flags=False, conditional=False, is_branch=False)


class RegisterTaintTrackerTests(unittest.TestCase):
    """Register-level dataflow: classifies reads even when every value is 0."""

    def test_zero_value_identity_is_followed_through_registers(self):
        t = ba.RegisterTaintTracker()
        t.load(0xFFFF025C, [(3, ("smn", 0x0145D014))])      # ldr r3, [smn]  (= 0)
        t.alu(0xFFFF0260, [3], [2], **ALU)                   # mov r2, r3
        t.store(0xFFFF0264, [(2, ("mem", 0x0007EF10))], stack=False)
        t.alu(0xFFFF0268, [], [2], **ALU)                    # mov r2, #0 clears r2
        t.load(0xFFFF6540, [(0, ("mem", 0x0007EF10))])       # consumed later
        v = t.classify()[0x0145D014]
        self.assertEqual(v["role"], "stored_identity")
        self.assertEqual(v["store_sites"], [(0xFFFF0264, 0x0007EF10)])
        self.assertEqual(v["consume_pcs"], [0xFFFF6540])
        self.assertEqual(v["attribution"], "register_dataflow_overapprox")

    def test_wait_loop_is_polled_gate(self):
        t = ba.RegisterTaintTracker()
        for _ in range(4):
            t.load(0xFFFF0708, [(3, ("smn", 0x0145E000))])
            t.alu(0xFFFF070C, [3], [], **{**ALU, "writes_flags": True})   # tst r3, #1
            t.alu(0xFFFF0710, [], [], **{**ALU, "reads_flags": True,
                                         "conditional": True, "is_branch": True})  # beq
        v = t.classify()[0x0145E000]
        self.assertEqual(v["role"], "polled_gate")
        self.assertEqual(v["compare_pcs"], [0xFFFF070C])
        self.assertEqual(v["branch_pcs"], [0xFFFF0710])

    def test_stack_spill_is_not_a_stored_identity(self):
        t = ba.RegisterTaintTracker()
        t.load(0xFFFF0100, [(4, ("smn", 0x0145A300))])
        t.store(0xFFFF0104, [(4, ("mem", 0x0007EFF0))], stack=True)   # push {r4}
        t.load(0xFFFF0200, [(4, ("mem", 0x0007EFF0))])                # pop {r4}
        v = t.classify()[0x0145A300]
        self.assertEqual(v["role"], "read_unused")
        self.assertEqual(v["spill_pcs"], [0xFFFF0104])
        self.assertEqual(v["reload_pcs"], [0xFFFF0200])

    def test_io_writes_are_rmw_or_forwarded_not_stored(self):
        t = ba.RegisterTaintTracker()
        t.load(0xFFFF02A8, [(3, ("smn", 0x0145A32C))])
        t.alu(0xFFFF02AC, [3], [3], **ALU)                            # orr r3, r3, #bit
        t.store(0xFFFF02B8, [(3, ("smn", 0x0145A32C))], stack=False)
        t.load(0xFFFF025C, [(2, ("smn", 0x0145D014))])
        t.store(0xFFFF0264, [(2, ("io", 0x03200050))], stack=False)
        v = t.classify()
        self.assertEqual(v[0x0145A32C]["role"], "read_modify_write")
        self.assertEqual(v[0x0145D014]["role"], "forwarded_to_io")
        self.assertEqual(v[0x0145D014]["io_write_sites"], [(0xFFFF0264, 0x03200050)])
        self.assertEqual(v[0x0145D014]["store_sites"], [])

    def test_conditional_instruction_merges_instead_of_clearing(self):
        t = ba.RegisterTaintTracker()
        t.load(0xFFFF0300, [(1, ("smn", 0x01025034))])
        t.alu(0xFFFF0304, [], [1], **{**ALU, "reads_flags": True, "conditional": True})  # movne r1, #0
        t.store(0xFFFF0308, [(1, ("mem", 0x0007EF20))], stack=False)
        self.assertEqual(t.classify()[0x01025034]["role"], "stored_unread")

    def test_overwritten_slot_is_not_consumed(self):
        t = ba.RegisterTaintTracker()
        t.load(0xFFFF0400, [(3, ("smn", 0x0145BA14))])
        t.store(0xFFFF0404, [(3, ("mem", 0x0007EF40))], stack=False)
        t.store(0xFFFF0408, [(5, ("mem", 0x0007EF40))], stack=False)  # untainted r5
        t.load(0xFFFF0500, [(0, ("mem", 0x0007EF40))])
        v = t.classify()[0x0145BA14]
        self.assertEqual(v["role"], "stored_unread")
        self.assertEqual(v["consume_pcs"], [])


if __name__ == "__main__":
    unittest.main()
