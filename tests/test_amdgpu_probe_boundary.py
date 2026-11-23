"""VIRT-007 archived guest evidence and failure classification."""

import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import amdgpu_probe_boundary as probe

EVIDENCE = ROOT / "research/virt/amdgpu-probe"


class ProbeBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads((EVIDENCE / "inventory.json").read_text(encoding="utf-8"))
        self.serial = (EVIDENCE / "serial.txt").read_bytes()

    def test_archived_observation_is_derived_from_guest_serial(self):
        self.assertEqual(hashlib.sha256(self.serial).hexdigest(), self.record["inventory_serial_sha256"])
        serial = self.serial.decode("utf-8")
        self.assertEqual(probe.inventory_serial(serial), serial)
        guest = probe.parse_inventory(serial)
        self.assertEqual(guest, self.record["guest"])
        self.assertEqual(probe.probe_boundary(guest, self.record["boot_failure"]), self.record["stop"])
        self.assertEqual(self.record["stop"], "robin_pci_function_absent")
        self.assertFalse(self.record["amdgpu_probe_triggered_by_harness"])
        pins = json.loads(probe.BASELINE.read_text(encoding="utf-8"))
        self.assertEqual(self.record["image_sha256"], pins["image"]["sha256"])
        self.assertEqual(self.record["qemu"]["binary_sha256"], pins["qemu"]["binary_sha256"])

    def test_incomplete_or_timed_out_guest_cannot_establish_boundary(self):
        text = self.serial.decode("utf-8")
        self.assertIsNone(probe.parse_inventory(text.replace(probe.END, "")))
        self.assertIsNone(probe.parse_inventory(text.replace("AMDGPU_MODULE absent", "")))
        self.assertIsNone(probe.parse_inventory(text.replace("0x8086 0x29c0 0x060000", "0x8086 0x060000")))
        self.assertEqual(probe.probe_boundary(self.record["guest"], "timeout"), "guest_inventory_unavailable")
        self.assertEqual(probe.probe_boundary(None, None), "guest_inventory_unavailable")

    def test_requires_edu_control_and_refuses_unexpected_skillfish2(self):
        guest = self.record["guest"]
        guest["pci"] = [row for row in guest["pci"] if row["vendor"] != "0x1234"]
        self.assertEqual(probe.probe_boundary(guest, None), "edu_control_missing")
        for device in ("0x13fe", "0x143f"):
            with self.subTest(device=device):
                amd = {"vendor": "0x1002", "device": device, "class": "0x030000"}
                self.assertEqual(probe.probe_boundary({**guest, "pci": [*guest["pci"], amd]}, None),
                                 "unexpected_skillfish2_identity")


if __name__ == "__main__":
    unittest.main()
