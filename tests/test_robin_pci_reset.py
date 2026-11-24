"""Offline regression checks for the synthetic QEMU latch reset experiment."""

import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import robin_pci_reset as reset


class RobinPciResetTests(unittest.TestCase):
    def test_both_reset_orders_independently_require_reprogramming(self):
        recorded = json.loads(reset.MODEL_SOURCE.with_name("index-reset.json").read_text(encoding="utf-8"))
        reads = [0x13FE1002, 0x80000000, 0xFFFFFFFF, 0x28211407,
                 0x13FE1002, 0x80000000, 0xFFFFFFFF, 0x28211407,
                 0x13FE1002, 0x80000000, 0xFFFFFFFF, 0x28211407]
        for stale, stop in ((None, None), (6, "only_low_after_reset"), (10, "only_high_after_reset")):
            with self.subTest(stale=stale):
                values = reads.copy()
                if stale is not None:
                    values[stale] = 0x28211407
                values = iter(values)
                events = []

                def bus(command):
                    events.append(command)
                    if command.startswith(("inl ", "readl ")):
                        return next(values)
                    return None

                def monitor():
                    events.append("reset")

                if stop:
                    with self.assertRaisesRegex(ValueError, stop):
                        reset.check_latches(bus, monitor)
                    continue
                self.assertEqual(reset.check_latches(bus, monitor), recorded["observations"])
                checkpoints = [i for i, event in enumerate(events) if event == "reset"]
                self.assertEqual(len(checkpoints), 2)
                first_writes = [next(op for op in events[i:] if op.startswith("writel ")) for i in checkpoints]
                self.assertEqual(first_writes, ["writel 0xfeb00000 0xffff0000", "writel 0xfeb00018 0x3"])
                self.assertFalse(recorded["physical_device_accessed"])
                self.assertEqual(recorded["driver_binding"], "gated")
                self.assertEqual(recorded["virtual_cpus"], "stopped")

    def test_reset_requires_acknowledgment_and_host_event_in_either_order(self):
        reply = '{"return": {}}\n'
        event = '{"event": "RESET", "data": {"guest": false}}\n'
        for messages in (reply + event, event + reply):
            source = Mock(wraps=io.StringIO(messages))
            source.write = Mock()
            self.assertEqual(reset.qmp(source, "system_reset", wait_for_reset=True), {})
            self.assertEqual(source.readline.call_count, 2)
        wrong_event = event.replace("false", "true")
        source = Mock(wraps=io.StringIO(reply + wrong_event * 7))
        source.write = Mock()
        with self.assertRaisesRegex(ValueError, "did not complete system_reset"):
            reset.qmp(source, "system_reset", wait_for_reset=True)
