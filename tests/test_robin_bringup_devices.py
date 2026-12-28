"""Device-model building blocks for the Robin pre-flash bring-up (#183).

Tests the state transitions and failure cases of the code_found-grade device
contracts (free-running counter, self-clearing command register) and the
wait-for-set / wait-for-clear polarity finding. No firmware is read; these
validate the models in isolation. Confirming the models advance the actual ROM
is ROM-gated and tracked as a handoff item.
"""
import sys
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research/virt"))

import robin_bringup_devices as dev  # noqa: E402


class FreeRunningCounterTests(unittest.TestCase):
    def test_reads_strictly_increase(self):
        c = dev.FreeRunningCounter(step=0x40)
        reads = [c.read() for _ in range(5)]
        self.assertEqual(reads, sorted(reads))
        self.assertEqual(len(set(reads)), len(reads))

    def test_crosses_rom_threshold(self):
        c = dev.FreeRunningCounter(step=0x40)
        n = c.wait_exceeds(0x4B0)
        self.assertGreater(c.value, 0x4B0)
        # 0x4b0 / 0x40 = 18.75 -> the 19th read is the first to exceed.
        self.assertEqual(n, 19)

    def test_stuck_counter_hangs(self):
        # step == 0 models the observed early-init stall (reads never advance).
        c = dev.FreeRunningCounter(step=0)
        with self.assertRaises(dev.HangDetected):
            c.wait_exceeds(0x4B0, budget=1000)


class SelfClearingCommandRegisterTests(unittest.TestCase):
    def test_idle_reads_zero_before_kick(self):
        r = dev.SelfClearingCommandRegister(latency=2)
        self.assertEqual(r.read(), 0)
        self.assertEqual(r.read(), 0)

    def test_busy_then_clears_matches_rom_loop(self):
        r = dev.SelfClearingCommandRegister(latency=3)
        r.write(1)                       # kick
        # bit0 set for `latency` reads, then clears.
        self.assertEqual([r.read() & 1 for _ in range(4)], [1, 1, 1, 0])

    def test_run_command_poll_count(self):
        r = dev.SelfClearingCommandRegister(latency=2)
        self.assertEqual(r.run_command(), 3)   # latency busy reads + 1 clear read

    def test_wait_for_clear_helper_agrees(self):
        r = dev.SelfClearingCommandRegister(latency=2)
        r.write(1)
        self.assertEqual(dev.poll_until(r.read, bit=0, want_set=False), 3)

    def test_never_completing_command_hangs(self):
        r = dev.SelfClearingCommandRegister(latency=None)
        with self.assertRaises(dev.HangDetected):
            r.run_command(budget=1000)

    def test_rearm_after_completion(self):
        r = dev.SelfClearingCommandRegister(latency=1)
        self.assertEqual(r.run_command(), 2)
        # A second kick must re-arm and complete again.
        self.assertEqual(r.run_command(), 2)

    def test_write_without_kick_bit_is_ignored(self):
        r = dev.SelfClearingCommandRegister(latency=2)
        r.write(0x10)                    # no bit0 -> not a kick
        self.assertEqual(r.read(), 0)


class PollPolarityTests(unittest.TestCase):
    def test_wait_for_set_on_all_zero_hangs(self):
        with self.assertRaises(dev.HangDetected):
            dev.poll_until(lambda: 0x0, bit=0, want_set=True, budget=10)

    def test_wait_for_clear_on_all_ones_hangs(self):
        with self.assertRaises(dev.HangDetected):
            dev.poll_until(lambda: 0xFFFFFFFF, bit=0, want_set=False, budget=10)

    def test_no_blanket_constant_satisfies_both_polarities(self):
        # The P5 finding, as an executable assertion: no single constant read-back
        # value passes both a wait-for-set and a wait-for-clear poll on the bit.
        for blanket in (0x0, 0x1, 0x10, 0xFFFFFFFF, 0xDEADBEEF):
            self.assertTrue(dev.blanket_value_cannot_satisfy_both(blanket, bit=0))

    def test_blanket_check_depends_on_the_polls(self):
        # Guard against a vacuous check: if polls always terminated, it must fail.
        with mock.patch.object(dev, "poll_until", return_value=1):
            self.assertFalse(dev.blanket_value_cannot_satisfy_both(0x1, bit=0))


class SettlingReadyRegisterTests(unittest.TestCase):
    def test_self_settles_after_n_reads(self):
        r = dev.SettlingReadyRegister(settle_after=2, requires_arm=False)
        self.assertEqual([r.read() & 1 for _ in range(3)], [0, 0, 1])

    def test_wait_ready_poll_count(self):
        r = dev.SettlingReadyRegister(settle_after=2)
        self.assertEqual(r.wait_ready(), 3)   # settle_after clear reads + 1 set read

    def test_wait_for_set_helper_agrees(self):
        r = dev.SettlingReadyRegister(settle_after=2)
        self.assertEqual(dev.poll_until(r.read, bit=0, want_set=True), 3)

    def test_never_settling_hangs(self):
        # settle_after=None models the observed 0x0145e000 stall (reads stay 0).
        r = dev.SettlingReadyRegister(settle_after=None)
        with self.assertRaises(dev.HangDetected):
            r.wait_ready(budget=1000)

    def test_trigger_gated_stays_clear_until_armed(self):
        # Assumed trigger: 0x0145e000 becomes ready only after the 0x03200050 write.
        r = dev.SettlingReadyRegister(settle_after=1, requires_arm=True)
        with self.assertRaises(dev.HangDetected):   # unarmed -> never ready
            r.wait_ready(budget=50)
        r.arm()
        self.assertEqual(r.wait_ready(), 2)

    def test_nonzero_bit_position(self):
        r = dev.SettlingReadyRegister(settle_after=0, bit=3)
        self.assertEqual(r.read(), 1 << 3)


class PollTrioCompositionTests(unittest.TestCase):
    def test_wait_for_set_and_wait_for_clear_coexist_in_one_sequence(self):
        # The two settling polarities each terminate with their own model, which
        # no single blanket value could do (the P5 finding, shown constructively).
        ready = dev.SettlingReadyRegister(settle_after=1)      # wait-for-set
        cmd = dev.SelfClearingCommandRegister(latency=1)       # wait-for-clear
        self.assertEqual(dev.poll_until(ready.read, bit=0, want_set=True), 2)
        self.assertEqual(cmd.run_command(), 2)


if __name__ == "__main__":
    unittest.main()
