"""VIRT-005 bus-trace replay tests: synthetic QEMU trace text, fixture refusals and archived records.

The live determinism and missing-device runs execute only where QEMU, llvm-mc/llvm-objcopy and the
verified guest image exist. No real hardware interface is touched.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("qemu_trace", ROOT / "tools/qemu_trace.py")
TRACE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(TRACE)
SCHEMA = json.loads((ROOT / "schemas/bus-trace.schema.json").read_text(encoding="utf-8"))
ARCHIVE = ROOT / "research/virt/trace-replay"
MAP = TRACE.SPIKE.load_map()
OPS = TRACE.SPIKE.plan(MAP)

# Original synthetic lines in the format of QEMU's log trace backend.
SYNTHETIC = """\
pci_cfg_read edu 00:01.0 @0x0 -> 0x11e81234
pci_cfg_read othr 00:02.0 @0x0 -> 0x10001af4
pci_update_mappings_add edu 00:01.0 0,0xfe000000+0x100000
memory_region_ops_write cpu 0 mr 0x55aa addr 0xfe000020 value 0x0 size 4 name 'edu-mmio'
memory_region_ops_read cpu 0 mr 0x55aa addr 0xfe000020 value 0x1 size 4 name 'edu-mmio'
memory_region_ops_read cpu 0 mr 0x55aa addr 0xfe000020 value 0x1 size 4 name 'edu-mmio'
memory_region_ops_read cpu 0 mr 0x55aa addr 0xfe000020 value 0x0 size 4 name 'edu-mmio'
memory_region_ops_read cpu 0 mr 0x55aa addr 0xfe000010 value 0xffffffffffffffff size 4 name 'edu-mmio'
memory_region_ops_read cpu 0 mr 0x66bb addr 0x71 value 0x0 size 1 name 'rtc'
"""


def errors(doc):
    return list(Draft202012Validator(SCHEMA).iter_errors(doc))


def observed_from_expected(expected):
    """Turn expectation events into the observed events a faithful device would produce."""
    return [{**{k: e[k] for k in ("kind", "offset", "size", "value")}, "source": "qemu_trace", "status": "observed"}
            for e in expected]


class ParseNormalizeTests(unittest.TestCase):
    def test_keeps_only_the_test_device_with_bar_relative_offsets(self):
        events = TRACE.parse_qemu_trace(SYNTHETIC)
        self.assertEqual([e["kind"] for e in events][:3], ["pci_cfg_read", "bar_map", "mmio_write"])
        self.assertTrue(all(e["status"] == "observed" for e in events))
        mmio = [e for e in events if e["kind"].startswith("mmio")]
        self.assertEqual({e["offset"] for e in mmio}, {0x20, 0x10})
        self.assertEqual(mmio[-1]["value"], 0xFFFFFFFF)  # masked to the 4-byte access size
        self.assertNotIn("othr", json.dumps(events))

    def test_poll_runs_collapse_so_timing_does_not_change_the_hash(self):
        short = SYNTHETIC.replace(
            "memory_region_ops_read cpu 0 mr 0x55aa addr 0xfe000020 value 0x1 size 4 name 'edu-mmio'\n", "", 1)
        a = TRACE.normalize(TRACE.parse_qemu_trace(SYNTHETIC))
        b = TRACE.normalize(TRACE.parse_qemu_trace(short))
        self.assertEqual([e["kind"] for e in a].count("mmio_poll_clear"), 1)
        self.assertNotEqual(a[3]["collapsed_reads"], b[3]["collapsed_reads"])
        self.assertEqual(TRACE.trace_hash(a), TRACE.trace_hash(b))

    def test_canonical_form_ignores_key_order(self):
        events = TRACE.normalize(TRACE.parse_qemu_trace(SYNTHETIC))
        shuffled = [dict(reversed(list(e.items()))) for e in events]
        self.assertEqual(TRACE.canonical(events), TRACE.canonical(shuffled))

    def test_size_caps(self):
        with self.assertRaises(TRACE.TraceRejected):
            TRACE.parse_qemu_trace("x" * (TRACE.MAX_TRACE_BYTES + 1))
        old = TRACE.MAX_DEVICE_EVENTS
        TRACE.MAX_DEVICE_EVENTS = 2
        try:
            with self.assertRaises(TRACE.TraceRejected):
                TRACE.parse_qemu_trace(SYNTHETIC)
        finally:
            TRACE.MAX_DEVICE_EVENTS = old


class ExpectationTests(unittest.TestCase):
    def test_expected_events_follow_the_map(self):
        expected = TRACE.expected_mmio(OPS)
        self.assertEqual(len(expected), len([o for o in OPS if o["width"] not in (1, 2)]))
        self.assertEqual(expected[0], {**expected[0], "kind": "mmio_write", "offset": 0x20, "value": 0})  # reset first
        self.assertEqual({e["status"] for e in expected if e["op"].startswith(("read.", "write.", "reset."))},
                         {"source_backed"})
        self.assertEqual({e["status"] for e in expected if e["op"].startswith("neg.")}, {"synthetic"})

    def test_reset_regression_detects_a_missing_reset_write(self):
        expected = TRACE.expected_mmio(OPS)
        observed = observed_from_expected(expected)
        self.assertEqual(TRACE.compare(expected, observed)[1], [])
        rows, diags = TRACE.compare(expected, observed[1:])
        self.assertTrue(diags)
        self.assertEqual(diags[0]["code"], "TRACE_MISMATCH")
        self.assertFalse(rows[0]["match"])


class FixtureTests(unittest.TestCase):
    def test_accepts_the_approved_sequence(self):
        fixture = [{k: s[k] for k in ("id", "kind", "register", "width", "value", "expect") if k in s} for s in MAP["sequence"]]
        self.assertEqual(TRACE.check_fixture(MAP, fixture), [])

    def test_unsupported_register(self):
        diags = TRACE.check_fixture(MAP, json.loads((ARCHIVE / "fixtures/unsupported-register.json").read_text()))
        self.assertEqual([d["code"] for d in diags], ["NOT_ALLOWLISTED"])
        self.assertEqual(diags[0]["index"], 1)

    def test_invalid_transitions(self):
        diags = TRACE.check_fixture(MAP, json.loads((ARCHIVE / "fixtures/invalid-transition.json").read_text()))
        self.assertEqual([d["code"] for d in diags], ["INVALID_TRANSITION"])
        rewrite = [{"id": "a", "kind": "write", "register": "edu.factorial", "width": 4, "value": 3},
                   {"id": "b", "kind": "write", "register": "edu.factorial", "width": 4, "value": 4}]
        self.assertEqual([d["code"] for d in TRACE.check_fixture(MAP, rewrite)], ["INVALID_TRANSITION"])

    def test_malformed_requests(self):
        diags = TRACE.check_fixture(MAP, json.loads((ARCHIVE / "fixtures/malformed.json").read_text()))
        self.assertEqual([d["code"] for d in diags], ["MALFORMED_REQUEST"] * 3)
        for bad in ([], {}, "read", [1], [{"kind": "read"}]):
            self.assertTrue(TRACE.check_fixture(MAP, bad), bad)

    def test_refused_fixture_never_starts_qemu(self):
        with tempfile.TemporaryDirectory() as tmp:
            qemu = Path(tmp) / "qemu-system-x86_64"
            qemu.write_text(f"#!/bin/sh\necho started > {tmp}/started.txt\nexit 9\n")
            qemu.chmod(qemu.stat().st_mode | stat.S_IXUSR)
            image = Path(tmp) / "image.iso"
            image.write_bytes(b"synthetic")
            for fixture in ([{"kind": "write", "offset": 96, "width": 4}], None):
                with self.subTest(fixture=fixture):
                    doc = TRACE.replay(str(qemu), image, 30, fixture=fixture)
                    self.assertFalse(doc["passed"])
                    self.assertEqual(doc["fixture_preflight"], "refused")
                    self.assertEqual(doc["operation_ids"], [])
                    self.assertEqual(doc["runs"], [])
                    self.assertFalse((Path(tmp) / "started.txt").exists())
                    self.assertEqual(errors(doc), [])

    def test_accepted_preflight_reports_the_actual_builtin_sequence(self):
        fixture = [{"id": "preflight-read", "kind": "read", "register": "edu.irq_status", "width": 4}]
        events = [{**row, "source": "qemu_trace", "status": "observed"} for row in TRACE.expected_mmio(OPS)]
        record = {"events": events, "hash": TRACE.trace_hash(events), "boot": {}, "diagnostics": [], "probe_sha": None}
        pins = json.loads((ARCHIVE / "edu-replay.json").read_text())["version_hashes"]
        with patch.object(TRACE, "capture", return_value=record) as capture, \
                patch.object(TRACE, "version_hashes", return_value=pins):
            doc = TRACE.replay("unused", "unused", 30, fixture=fixture)
        self.assertTrue(doc["passed"], doc["diagnostics"])
        self.assertEqual(doc["fixture_preflight"], "accepted")
        self.assertEqual(doc["operation_ids"], [op["id"] for op in OPS])
        self.assertEqual([call.args[4] for call in capture.call_args_list], [OPS, OPS])
        self.assertNotIn(fixture[0]["id"], doc["operation_ids"])
        self.assertEqual(errors(doc), [])


@unittest.skipUnless(TRACE.SPIKE.find_llvm_tool("llvm-mc") and TRACE.SPIKE.find_llvm_tool("llvm-objcopy"),
                     "llvm-mc/llvm-objcopy not installed; timeout regression needs the probe build")
class TimeoutTests(unittest.TestCase):
    def test_hung_qemu_gives_negative_result_with_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            qemu = Path(tmp) / "qemu-system-x86_64"
            qemu.write_text(f"#!{sys.executable}\nimport time\nprint('booting', flush=True)\ntime.sleep(60)\n")
            qemu.chmod(qemu.stat().st_mode | stat.S_IXUSR)
            record = TRACE.capture(str(qemu), Path(tmp) / "image.iso", 3, tmp, OPS)
        codes = [d["code"] for d in record["diagnostics"]]
        self.assertIn("BOOT_FAILED", codes)
        self.assertIn("DEVICE_MISSING", codes)
        self.assertEqual(record["boot"]["failure"], "timeout")


class ArchiveTests(unittest.TestCase):
    def load(self, name):
        return json.loads((ARCHIVE / name).read_text(encoding="utf-8"))

    def test_records_validate(self):
        Draft202012Validator.check_schema(SCHEMA)
        for name in ("edu-replay.json", "missing-device.json", "unsupported-register.json",
                     "invalid-transition.json", "malformed.json"):
            with self.subTest(name=name):
                self.assertEqual(errors(self.load(name)), [])

    def test_positive_replay_is_deterministic_and_matches_the_map(self):
        doc = self.load("edu-replay.json")
        self.assertTrue(doc["passed"])
        self.assertEqual(len({r["hash"] for r in doc["runs"]}), 1)
        self.assertGreaterEqual(len(doc["runs"]), 2)
        self.assertEqual(doc["normalized_hash"], TRACE.trace_hash(doc["events"]))
        self.assertTrue(all(row["match"] for row in doc["comparison"]))
        self.assertEqual(doc["version_hashes"]["register_map"],
                         hashlib.sha256(TRACE.SPIKE.MAP.read_bytes()).hexdigest())

    def test_negative_records_fail_with_their_codes(self):
        expected = {"missing-device.json": {"DEVICE_MISSING", "DEVICE_NOT_ENUMERATED"},
                    "unsupported-register.json": {"NOT_ALLOWLISTED"},
                    "invalid-transition.json": {"INVALID_TRANSITION"},
                    "malformed.json": {"MALFORMED_REQUEST"}}
        for name, codes in expected.items():
            doc = self.load(name)
            self.assertFalse(doc["passed"], name)
            self.assertEqual({d["code"] for d in doc["diagnostics"]}, codes, name)

    def test_schema_rejects_fabricated_passes(self):
        doc = self.load("missing-device.json")
        doc["passed"] = True
        self.assertTrue(errors(doc))
        doc = self.load("edu-replay.json")
        doc["expected"][0]["status"] = "observed"
        self.assertTrue(errors(doc))
        doc = self.load("edu-replay.json")
        doc["runs"] = doc["runs"][:1]
        self.assertTrue(errors(doc), "a pass needs two identical runs")


def _live():
    qemu = shutil.which("qemu-system-x86_64")
    doc = json.loads((ARCHIVE / "edu-replay.json").read_text(encoding="utf-8"))
    image = Path(os.environ.get("BC250_QEMU_IMAGE", ROOT / "firmware-dumps/virt/alpine-virt-3.24.4-x86_64.iso"))
    tools = TRACE.SPIKE.find_llvm_tool("llvm-mc") and TRACE.SPIKE.find_llvm_tool("llvm-objcopy")
    ok = qemu and tools and image.is_file() and hashlib.sha256(image.read_bytes()).hexdigest() == doc["version_hashes"]["image"]
    return (qemu if ok else None), image, doc


_QEMU, _IMAGE, _DOC = _live()


@unittest.skipUnless(_QEMU, "QEMU, llvm-mc/llvm-objcopy or the verified guest image is missing; live replay skipped")
class LiveReplayTests(unittest.TestCase):
    def test_two_runs_hash_equal_to_the_archive(self):
        doc = TRACE.replay(_QEMU, _IMAGE, 600, runs=2)
        self.assertTrue(doc["passed"], [d["code"] for d in doc["diagnostics"]])
        self.assertEqual(doc["normalized_hash"], _DOC["normalized_hash"])

    def test_missing_device_is_negative(self):
        doc = TRACE.replay(_QEMU, _IMAGE, 600, runs=1, include_device=False)
        self.assertFalse(doc["passed"])
        self.assertIn("DEVICE_MISSING", {d["code"] for d in doc["diagnostics"]})


if __name__ == "__main__":
    unittest.main()
