"""Synthetic VIRT-007 discovery transport and provenance regressions."""

import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import robin_discovery_fixture as fixture


class RobinDiscoveryFixtureTests(unittest.TestCase):
    def test_qemu_header_contains_the_same_generated_buffer(self):
        header = fixture.qemu_header()
        data = header.split(" = {\n", 1)[1].split("};", 1)[0]
        initializers = bytes(int(token, 16) for token in re.findall(r"0x([0-9a-f]{2}),", data))
        self.assertIn("robin_discovery[10240]", header)
        self.assertEqual(initializers.ljust(10240, b"\0"), fixture.synthetic_discovery(10240))

    def test_ipds_faults_preserve_the_outer_checksum(self):
        nominal = fixture.synthetic_discovery(10240)
        for bounds, reason in ((False, "invalid_discovery_table_checksum"),
                               (True, "invalid_discovery_table_bounds")):
            with self.subTest(bounds=bounds):
                changed = fixture.corrupt_ipds_directory(nominal, bounds=bounds)
                self.assertNotEqual(changed, nominal)
                _, _, _, outer, declared = fixture.HEADER.unpack_from(changed)
                self.assertEqual(fixture.checksum(changed[10:declared]), outer)
                self.assertEqual(changed[fixture.TABLE_OFFSET:], nominal[fixture.TABLE_OFFSET:])
                with self.assertRaisesRegex(fixture.FixtureStop, reason):
                    fixture.validate_discovery(changed)

    def test_nominal_is_reproducible_and_stops_before_binding(self):
        report = fixture.run("nominal")
        self.assertEqual(report, fixture.run("nominal"))
        self.assertTrue(report["expected_outcome_observed"])
        self.assertEqual(report["stop"], "discovery_validated_driver_binding_gated")
        self.assertEqual(report["driver_binding"], "gated")
        self.assertEqual(report["classification"]["origin"], "synthetic_model")
        self.assertEqual(report["classification"]["verification"], "unverified")
        self.assertFalse(report["physical_device_accessed"])
        self.assertEqual(report["vram_relative_start"], "0x1ffff0000")
        self.assertEqual(report["bytes_read"], 10240)
        self.assertEqual(report["access_count"], 5123)
        self.assertEqual(report["trace_sha256"], "a422db3110d7fb597cd4c0993564cb5a1ca61a9c3bd21887955e06300a80e0e0")
        self.assertEqual(report["decoded"], {"table_size": 156, "ipds_version": 2, "hardware_id": 0xFF00,
                                             "instance": 0, "ip_version": [1, 2, 3]})
        evidence = json.loads(fixture.EVIDENCE.read_text(encoding="utf-8"))
        discovery = evidence["discovery"]
        generated = fixture.synthetic_discovery(report["bytes_read"])
        self.assertEqual(report["synthetic_buffer_sha256"], hashlib.sha256(generated).hexdigest())
        self.assertNotEqual(report["synthetic_buffer_sha256"], discovery["community_capture_sha256"])
        self.assertNotEqual(hashlib.sha256(generated[:156]).hexdigest(), discovery["declared_payload_sha256"])

    def test_readiness_and_checksum_failures_preserve_distinct_stops(self):
        for scenario, stop, byte_count, offset in (
            ("not-ready", "readiness_unmodeled", 0, "0x58184"),
            ("bad-checksum", "invalid_discovery_checksum", 10240, None),
        ):
            with self.subTest(scenario=scenario):
                report = fixture.run(scenario)
                self.assertTrue(report["expected_outcome_observed"])
                self.assertEqual(report["bytes_read"], byte_count)
                self.assertEqual(report["failure"], {"reason": stop, "offset": offset})
                self.assertIsNone(report["decoded"])
                self.assertEqual(report["driver_binding"], "gated")

    def test_access_outside_fixture_and_unknown_registers_stop(self):
        start = 0x1FFFF0000
        device = fixture.IndexedDiscovery({}, start, b"abcd")
        with self.assertRaisesRegex(fixture.FixtureStop, "index_unset"):
            device.read(fixture.MM_DATA)
        with self.assertRaisesRegex(fixture.FixtureStop, "unmodeled_write"):
            device.write(fixture.MM_DATA, 0)
        with self.assertRaisesRegex(fixture.FixtureStop, "unmodeled_read"):
            device.read(0x08010)  # A sampled register outside the discovery contract.
        with self.assertRaisesRegex(fixture.FixtureStop, "unmodeled_write"):
            device.write(fixture.MM_INDEX, 0xFFFF0001)
        device.write(fixture.MM_INDEX_HI, start >> 31)
        device.write(fixture.MM_INDEX, 0xFFFF0004)
        with self.assertRaisesRegex(fixture.FixtureStop, "address_outside_discovery"):
            device.read(fixture.MM_DATA)
        device.write(fixture.MM_INDEX, 0xFFFF0000)
        self.assertEqual(device.read(fixture.MM_DATA), int.from_bytes(b"abcd", "little"))

    def test_rejects_changed_acquisition_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            altered = Path(tmp) / "changed.json"
            altered.write_bytes(fixture.EVIDENCE.read_bytes() + b" ")
            with patch.object(fixture, "EVIDENCE", altered):
                with self.assertRaisesRegex(ValueError, "acquisition evidence hash mismatch"):
                    fixture.run("nominal")

    def test_rejects_expanded_manifest_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            altered = Path(tmp) / "changed.json"
            doc = json.loads(fixture.MANIFEST.read_text(encoding="utf-8"))
            doc["discovery_bytes"] *= 2
            altered.write_text(json.dumps(doc), encoding="utf-8")
            with patch.object(fixture, "MANIFEST", altered):
                with self.assertRaisesRegex(ValueError, "manifest exceeds the supported discovery scope"):
                    fixture.run("nominal")

    def test_rejects_inner_checksum_even_if_outer_is_valid(self):
        data = bytearray(fixture.synthetic_discovery(10240))
        data[14] ^= 1
        data[8:10] = fixture.checksum(data[10:156]).to_bytes(2, "little")
        with self.assertRaisesRegex(fixture.FixtureStop, "invalid_discovery_table_checksum"):
            fixture.validate_discovery(data)
