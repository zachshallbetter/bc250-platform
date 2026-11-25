"""End-to-end composition test for the pre-flash bring-up pieces (#183).

Drives the device models and the SMN consumption classifier together the way
the ROM harness will: a counter poll that must settle, a self-clearing command
that must complete, an SMN identity read (stored then consumed) and an SMN gate
(polled in place). This proves the components COMPOSE; it is a synthetic
stand-in for the mask ROM's access pattern, not the ROM itself, and makes no
hardware claim. The only missing ingredient for the real run is the authenticated
ROM to produce the true event stream.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research/virt"))

import robin_bringup_devices as dev   # noqa: E402
import bringup_analysis as ba         # noqa: E402


class BringupCompositionTest(unittest.TestCase):
    def test_mini_bringup_sequence_composes(self):
        """A synthetic reset sequence that touches each modeled behaviour once."""
        clf = ba.SmnConsumptionClassifier()

        # 1. Early-init counter poll (0x03200420): must settle, like the ROM's
        #    cmp #0x4b0; bls loop. A faithful counter terminates it.
        counter = dev.FreeRunningCounter(step=0x40)
        self.assertEqual(counter.wait_exceeds(0x4B0), 19)

        # 2. SMN identity read (0x0145d014): read once, stored into a struct slot,
        #    consumed much later -> must classify as stored_identity.
        IDENT = 0x0145D014
        clf.smn_read(0xFFFF025C, IDENT, 0xC0FFEE01)
        clf.mem_write(0xFFFF0260, 0x0007EF10, 0xC0FFEE01)

        # 3. SMN gate (0x0145e000): polled in place until a bit settles -> must
        #    classify as polled_gate.
        GATE = 0x0145E000
        for _ in range(4):
            clf.smn_read(0xFFFF0708, GATE, 0x1)

        # 4. Self-clearing command register (0xffff4f38): write 1, poll until
        #    bit0 clears. A faithful busy-then-clear model completes; the earlier
        #    wait-for-set polls and this wait-for-clear cannot share one blanket
        #    value (the reason bit-forcing fails).
        cmd = dev.SelfClearingCommandRegister(latency=3)
        self.assertEqual(cmd.run_command(), 4)
        self.assertTrue(dev.blanket_value_cannot_satisfy_both(0xFFFFFFFF, bit=0))

        # 5. Late consumption of the identity read, after the command completes.
        clf.mem_read(0xFFFF6540, 0x0007EF10)

        verdict = clf.classify()
        self.assertEqual(verdict[IDENT]["role"], "stored_identity")
        self.assertEqual(verdict[IDENT]["consume_pcs"], [0xFFFF6540])
        self.assertEqual(verdict[GATE]["role"], "polled_gate")

    def test_stuck_clock_stalls_the_sequence(self):
        """If the counter never advances (unmodeled device), the sequence stalls
        at early init exactly as the ROM does -- the failure the harness surfaces."""
        counter = dev.FreeRunningCounter(step=0)
        with self.assertRaises(dev.HangDetected):
            counter.wait_exceeds(0x4B0, budget=2000)

    def test_never_completing_command_stalls_the_wall(self):
        cmd = dev.SelfClearingCommandRegister(latency=None)
        with self.assertRaises(dev.HangDetected):
            cmd.run_command(budget=2000)


if __name__ == "__main__":
    unittest.main()
