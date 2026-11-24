"""VIRT-007 archived QEMU inventory and driver exclusion regressions."""

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import robin_pci_boot as boot

ARCHIVE = ROOT / "research/virt/robin-pci"


class RobinPciBootTests(unittest.TestCase):
    def setUp(self):
        evidence = boot.EVIDENCE.read_bytes()
        self.assertEqual(hashlib.sha256(evidence).hexdigest(), boot.EVIDENCE_SHA256)
        self.profile = json.loads(evidence)["pci_capture"]
        self.serial = (ARCHIVE / "serial.txt").read_bytes()
        self.report = json.loads((ARCHIVE / "report.json").read_text(encoding="utf-8"))
        self.guest = boot.parse_guest(self.serial.decode())
        self.assertIsNotNone(self.guest)

    def test_archived_guest_enumerated_without_binding(self):
        self.assertEqual(self.report["guest"], self.guest)
        self.assertEqual(self.report["inventory_serial_sha256"], hashlib.sha256(self.serial).hexdigest())
        self.assertEqual(self.report["qemu"]["stub_source_sha256"],
                         hashlib.sha256(boot.MODEL_SOURCE.read_bytes()).hexdigest())
        self.assertEqual(self.report["qemu"]["declared_build_base"], boot.QEMU_REVISION)
        self.assertEqual(self.report["driver_binding"], "gated")
        self.assertFalse(self.report["physical_device_accessed"])
        self.assertEqual(self.report["stop"], "robin_enumerated_driver_gated")
        self.assertEqual(boot.boundary_stop(self.guest, self.report["boot_failure"], self.profile),
                         self.report["stop"])

    def test_missing_guards_module_or_binding_fail(self):
        for guard in boot.DRIVER_GUARDS:
            with self.subTest(guard=guard):
                cmdline = [item for item in self.guest["cmdline"] if item != guard]
                self.assertEqual(boot.boundary_stop(self.guest | {"cmdline": cmdline}, None, self.profile),
                                 "driver_guards_missing")
        self.assertEqual(boot.boundary_stop(self.guest | {"amdgpu_sysfs_module": "present"}, None, self.profile),
                         "unexpected_graphics_driver_activity")
        self.guest["robin_devices"][0]["driver"] = "amdgpu"
        self.assertEqual(boot.boundary_stop(self.guest, None, self.profile), "unexpected_driver_binding")

    def test_lacks_device_or_complete_transcript(self):
        self.assertIsNone(boot.parse_guest(self.serial.decode().replace(boot.END, "")))
        self.assertEqual(boot.boundary_stop(self.guest, "timeout", self.profile), "guest_inventory_unavailable")
        control = boot.parse_guest((ARCHIVE / "control-serial.txt").read_text(encoding="utf-8"))
        self.assertIsNotNone(control)
        self.assertEqual(boot.boundary_stop(control, None, self.profile), "robin_identity_missing_or_ambiguous")

    def test_wrong_bar_type_or_size_fails(self):
        bar5 = self.guest["resources"][5]
        bar5[2] ^= 0x2000
        self.assertEqual(boot.boundary_stop(self.guest, None, self.profile), "bar_type_mismatch")
        bar5[2] ^= 0x2000
        bar5[1] -= 1
        self.assertEqual(boot.boundary_stop(self.guest, None, self.profile), "bar_size_mismatch")

    def test_archived_guest_reads_fixture_only_when_window_enabled(self):
        expected = {
            "on": ("synthetic_discovery_read_driver_gated", 10240),
            "off": ("discovery_readiness_unavailable", 0),
            "bad-checksum": ("discovery_checksum_rejected_driver_gated", 10240),
            "out-of-range": ("discovery_range_reads_rejected_driver_gated", 0),
            "bad-ipds-checksum": ("discovery_ipds_checksum_rejected_driver_gated", 10240),
            "bad-ipds-bounds": ("discovery_ipds_bounds_rejected_driver_gated", 10240),
            "ipds-record": ("synthetic_ipds_record_decoded_driver_gated", 10240),
        }
        for mode, (stop, size) in expected.items():
            with self.subTest(mode=mode):
                report = json.loads((ARCHIVE / f"discovery-{mode}.json").read_text())
                serial = (ARCHIVE / f"discovery-{mode}.txt").read_bytes()
                guest = boot.parse_guest_discovery(serial.decode())
                self.assertEqual(guest, report["guest"])
                self.assertEqual(hashlib.sha256(serial).hexdigest(), report["inventory_serial_sha256"])
                self.assertEqual(boot.boundary_stop(guest, report["boot_failure"], self.profile),
                                 "robin_enumerated_driver_gated")
                refusals = None
                if mode == "out-of-range":
                    stderr = (ARCHIVE / f"discovery-{mode}-qemu.txt").read_text()
                    refusals = boot.probe.range_refusals("\n--- qemu stderr ---\n" + stderr)
                    self.assertEqual(refusals, boot.probe.RANGE_REFUSALS)
                    self.assertEqual(refusals, report["qemu_refusals"])
                self.assertEqual(boot.probe.evaluate(guest["discovery"], refusals,
                                                     require_ip_record=mode == "ipds-record"), stop)
                self.assertEqual(guest["discovery"]["bytes_read"], size)
                self.assertEqual(report["stop"], stop)
                self.assertTrue(report["expected_outcome_observed"])
                self.assertEqual(report["driver_binding"], "gated")
                self.assertEqual(report["generated_header_sha256"], hashlib.sha256(boot.qemu_header().encode()).hexdigest())
                self.assertEqual(report["guest_probe_source_sha256"], hashlib.sha256(boot.probe.PROBE.read_bytes()).hexdigest())
                self.assertEqual(report["qemu"]["stub_source_sha256"], self.report["qemu"]["stub_source_sha256"])
                if mode == "ipds-record":
                    self.assertEqual(report["guest_record_decoder_sha256"],
                                     hashlib.sha256(boot.probe.RECORD_DECODER.read_bytes()).hexdigest())
                    self.assertEqual(guest["discovery"]["ip_record"],
                                     {"hardware_id": 0xff00, "instance": 0, "ip_version": [1, 2, 3]})

    def test_ipds_record_pass_requires_one_matching_guest_record(self):
        probe = boot.probe
        digest = hashlib.sha256(probe.synthetic_discovery(probe.SIZE)).hexdigest()
        transcript = f"DISCOVERY_EXIT 0\nDISCOVERY_BYTES 10240\nDISCOVERY_SHA256 {digest}\n"
        self.assertEqual(probe.evaluate(probe.parse_result(transcript), require_ip_record=True),
                         "discovery_ipds_record_missing")
        matching = "DISCOVERY_IP_RECORD 65280 0 1 2 3\n"
        self.assertIsNone(probe.parse_result(transcript + matching + matching))
        self.assertIsNone(probe.parse_result(transcript + "DISCOVERY_IP_RECORD 65280 0 1 2 256\n"))
        self.assertEqual(probe.evaluate(probe.parse_result(transcript + matching.replace("2 3", "2 4")),
                                        require_ip_record=True), "discovery_ipds_record_mismatch")
        rejected = probe.parse_result(transcript.replace("DISCOVERY_EXIT 0", "DISCOVERY_EXIT 49"))
        self.assertEqual(probe.evaluate(rejected, require_ip_record=True), "discovery_ipds_record_rejected")

    def test_guest_decoder_reads_record_and_refuses_inconsistent_layouts(self):
        probe = boot.probe
        nominal = probe.synthetic_discovery(probe.SIZE)
        table = struct.unpack_from("<H", nominal, 12)[0]
        die = struct.unpack_from("<H", nominal, table + 16)[0]
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "buffer"

            def decode(data):
                fixture.write_bytes(data)
                return subprocess.run(["sh", str(probe.RECORD_DECODER), str(fixture)], capture_output=True,
                                      text=True, timeout=5)

            alternate = bytearray(nominal)
            struct.pack_into("<H6B", alternate, die + 4, 0xff01, 4, 1, 7, 8, 9, 0)
            decoded = decode(alternate)
            self.assertEqual(decoded.returncode, 0, decoded.stderr)
            self.assertEqual(decoded.stdout, "DISCOVERY_IP_RECORD 65281 4 7 8 9\n")

            for offset, value in ((table + 12, 2), (table + 16, die + 12), (die + 2, 2), (die + 7, 2)):
                with self.subTest(offset=offset):
                    changed = bytearray(nominal)
                    changed[offset] = value
                    refused = decode(changed)
                    self.assertEqual((refused.returncode, refused.stdout), (49, ""))
            short = decode(nominal[:die + 15])
            self.assertEqual((short.returncode, short.stdout), (49, ""))

    def test_discovery_result_rejects_missing_or_corrupt_output(self):
        self.assertIsNone(boot.probe.parse_result("DISCOVERY_EXIT 0\nDISCOVERY_BYTES 10240\n"))
        self.assertIsNone(boot.probe.parse_result("DISCOVERY_EXIT 40\nDISCOVERY_BYTES invalid\n"))
        observed = {"exit_code": 0, "bytes_read": 10240, "sha256": "0" * 64}
        self.assertEqual(boot.probe.evaluate(observed), "discovery_digest_mismatch")
        self.assertEqual(boot.probe.evaluate({**observed, "bytes_read": 4}), "discovery_size_mismatch")
        self.assertEqual(boot.probe.evaluate({**observed, "exit_code": 43}), "discovery_digest_mismatch")

    def test_distinct_ipds_stops_require_the_matching_fault_digest(self):
        for status, other_mode in ((47, "bad-ipds-bounds"), (48, "bad-ipds-checksum")):
            with self.subTest(status=status):
                report = json.loads((ARCHIVE / f"discovery-{other_mode}.json").read_text())
                observed = {**report["guest"]["discovery"], "exit_code": status}
                self.assertEqual(boot.probe.evaluate(observed), "discovery_digest_mismatch")

    def test_range_pass_needs_device_side_refusals_in_order(self):
        observed = boot.probe.parse_result("DISCOVERY_EXIT 45\n")
        for refusals in (None, boot.probe.RANGE_REFUSALS[:-1], boot.probe.RANGE_REFUSALS[::-1]):
            with self.subTest(refusals=refusals):
                self.assertEqual(boot.probe.evaluate(observed, refusals),
                                 "discovery_range_refusals_missing_or_unexpected")
