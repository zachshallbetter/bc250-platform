"""VIRT-003 PCI/MMIO spike tests: allowlist refusals, probe build, trace evaluation on synthetic serial logs.

The live boot runs only where QEMU, llvm-mc/llvm-objcopy and the verified guest image exist.
No BC-250 ROM, firmware, passthrough or host privilege is involved.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("pci_spike", ROOT / "tools/pci_spike.py")
SPIKE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SPIKE)
SCHEMA = json.loads((ROOT / "schemas/pci-spike.schema.json").read_text(encoding="utf-8"))
MAP = SPIKE.load_map()
TRACE = json.loads((ROOT / "research/virt/pci-spike/edu-spike-trace.json").read_text(encoding="utf-8"))


def errors(doc, ref):
    return list(Draft202012Validator({**SCHEMA["$defs"][ref], "$defs": SCHEMA["$defs"]}).iter_errors(doc))


def synthetic_log(ops, overrides=None, drop=(), exit_code=0, enum=True):
    """An original serial transcript in the probe's line format, built from the planned operations."""
    overrides = overrides or {}
    lines = ["@@SPIKE-BEGIN@@"]
    if enum:
        lines.append("ENUM 0000:00:01.0 0x1234 0x11e8 0x10 0x00ff00 0x00000000fea00000 0x00000000feafffff "
                     "0x0000000000040200")
    for index, op in enumerate(ops):
        if index in drop:
            continue
        mode = {"read": "R", "write": "W", "poll_clear": "P"}[op["kind"]]
        if op["kind"] == "write":
            value = op["value"] & ((1 << (8 * op["width"])) - 1)
        elif op["kind"] == "poll_clear":
            value = 0
        else:
            value = op["expect"]
        value = overrides.get(index, value)
        lines.append(f"OP {index:02x} {mode} {op['width']:x} {op['offset']:05x} {value:016x}")
    lines += [f"PROBE-EXIT {exit_code}", "@@SPIKE-END@@"]
    return "\r\n".join(lines) + "\r\n"


class AllowlistTests(unittest.TestCase):
    def test_every_documented_refusal_happens(self):
        report = SPIKE.rejected_report(MAP)
        self.assertTrue(report)
        for item in report:
            self.assertTrue(item["ok"], item)
            self.assertFalse(item["issued_to_guest"])

    def test_refusal_codes(self):
        cases = (
            ({"kind": "read", "offset": 0x100000, "width": 4}, "UNMAPPED_OFFSET"),
            ({"kind": "read", "offset": 0x10, "width": 4}, None),          # allowed only as a negative probe
            ({"kind": "read", "offset": 0x14, "width": 4}, "NOT_ALLOWLISTED"),
            ({"kind": "read", "offset": 0, "width": 3}, "INVALID_WIDTH"),
            ({"kind": "read", "offset": 6, "width": 4}, "MISALIGNED"),
            ({"kind": "erase", "offset": 0, "width": 4}, "INVALID_KIND"),
        )
        for request, code in cases:
            with self.subTest(request=request):
                self.assertEqual(SPIKE.validate_request(MAP, request), code)
        self.assertEqual(SPIKE.validate_request(MAP, {"kind": "write", "register": "edu.id", "width": 4}, True), "READ_ONLY")
        self.assertEqual(SPIKE.validate_request(MAP, {"kind": "read", "register": "edu.irq_ack", "width": 4}, True), "WRITE_ONLY")
        self.assertEqual(SPIKE.validate_request(MAP, {"kind": "read", "register": "edu.id", "width": 2}, True), "INVALID_WIDTH")
        self.assertEqual(SPIKE.validate_request(MAP, {"kind": "read", "offset": 0x10, "width": 4}, True), "NOT_ALLOWLISTED")

    def test_plan_rejects_a_bad_sequence(self):
        bad = json.loads(json.dumps(MAP))
        bad["sequence"].append({"id": "x", "kind": "write", "register": "edu.id", "width": 4, "value": 1})
        with self.assertRaises(ValueError):
            SPIKE.plan(bad)

    def test_no_dma_or_interrupt_raise_in_the_allowlist(self):
        offsets = {r["offset"] for r in MAP["registers"]}
        self.assertFalse(offsets & {0x60, 0x80, 0x88, 0x90, 0x98})


class ProbeBuildTests(unittest.TestCase):
    def test_elf_header(self):
        elf = SPIKE.elf_wrap(b"\x90" * 8)
        self.assertEqual(elf[:4], b"\x7fELF")
        e_type, e_machine, _, e_entry = struct.unpack_from("<HHIQ", elf, 16)
        self.assertEqual((e_type, e_machine, e_entry), (2, 0x3E, SPIKE.ELF_BASE + 120))
        p_type, p_flags = struct.unpack_from("<II", elf, 64)
        self.assertEqual((p_type, p_flags), (1, 5))  # PT_LOAD, read+execute, never writable

    def test_asm_table_matches_plan(self):
        ops = SPIKE.plan(MAP)
        asm = SPIKE.probe_asm(ops)
        self.assertEqual(asm.count("    .quad "), len(ops))
        self.assertIn(f"mov r13d, {len(ops)}", asm)

    @unittest.skipUnless(SPIKE.find_llvm_tool("llvm-mc") and SPIKE.find_llvm_tool("llvm-objcopy"),
                         "llvm-mc/llvm-objcopy not installed; probe assembly not checked")
    def test_probe_builds_deterministically(self):
        ops = SPIKE.plan(MAP)
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertEqual(SPIKE.build_probe(ops, a), SPIKE.build_probe(ops, b))


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        self.ops = SPIKE.plan(MAP)

    def test_clean_log_passes(self):
        records, failures = SPIKE.evaluate(MAP, self.ops, SPIKE.parse_guest(synthetic_log(self.ops)))
        self.assertEqual(failures, [])
        self.assertTrue(all(r["ok"] for r in records))
        self.assertEqual({r["backing"] for r in records if r["phase"] == "sequence"}, {"simulator_only_fixture"})
        self.assertEqual({r["backing"] for r in records if r["phase"] == "negative"}, {"negative_probe"})

    def test_wrong_value_missing_line_and_bad_exit_fail(self):
        read_id = next(i for i, o in enumerate(self.ops) if o["id"] == "read.id")
        _, failures = SPIKE.evaluate(MAP, self.ops, SPIKE.parse_guest(synthetic_log(self.ops, {read_id: 0})))
        self.assertTrue(any("read.id" in f for f in failures))
        _, failures = SPIKE.evaluate(MAP, self.ops, SPIKE.parse_guest(synthetic_log(self.ops, drop={0})))
        self.assertTrue(any("no trace line" in f for f in failures))
        _, failures = SPIKE.evaluate(MAP, self.ops, SPIKE.parse_guest(synthetic_log(self.ops, exit_code=255)))
        self.assertTrue(any("exit status" in f for f in failures))
        _, failures = SPIKE.evaluate(MAP, self.ops, SPIKE.parse_guest(synthetic_log(self.ops, enum=False)))
        self.assertIn("device not enumerated", failures)
        _, failures = SPIKE.evaluate(MAP, self.ops, SPIKE.parse_guest("no markers"))
        self.assertTrue(failures)

    def test_poll_timeout_is_a_failure(self):
        poll = next(i for i, o in enumerate(self.ops) if o["kind"] == "poll_clear")
        log = synthetic_log(self.ops).replace(f"OP {poll:02x} P", f"OP {poll:02x} T")
        _, failures = SPIKE.evaluate(MAP, self.ops, SPIKE.parse_guest(log))
        self.assertTrue(any("poll.status" in f for f in failures))

    def test_qemu_arguments_have_no_passthrough(self):
        args = SPIKE.spike_args("/tmp/probe")
        self.assertIn("edu", args)
        self.assertIn("file=fat:ro:/tmp/probe,if=none,id=probe,format=raw", args)
        for forbidden in ("vfio-pci", "hvf", "kvm", "host"):
            self.assertFalse(any(forbidden in a for a in args), forbidden)


class ContractTests(unittest.TestCase):
    def test_map_and_trace_validate(self):
        Draft202012Validator.check_schema(SCHEMA)
        self.assertEqual(errors(MAP, "register_map"), [])
        self.assertEqual(errors(TRACE, "trace"), [])

    def test_archived_trace_passed_and_matches_the_map(self):
        self.assertTrue(TRACE["run"]["passed"])
        self.assertEqual(TRACE["register_map_sha256"],
                         hashlib.sha256((ROOT / "research/virt/pci-spike/edu-register-map.json").read_bytes()).hexdigest())
        self.assertEqual([r["id"] for r in TRACE["operations"]], [o["id"] for o in SPIKE.plan(MAP)])
        self.assertTrue(all(r["ok"] for r in TRACE["operations"]))
        self.assertEqual(TRACE["enumeration"]["vendor"], "0x1234")

    def test_schema_rejects_overclaims(self):
        for mutate in (lambda d: d.update(amdgpu_binding_claimed=True),
                       lambda d: d["operations"][0].update(backing="robin_source_backed"),
                       lambda d: d["qemu"].update(accelerator="hvf"),
                       lambda d: d.update(label="Robin GPU registers")):
            bad = json.loads(json.dumps(TRACE))
            mutate(bad)
            self.assertTrue(errors(bad, "trace"))
        bad_map = json.loads(json.dumps(MAP))
        bad_map["robin_contract"]["fields"][0]["emulated"] = True
        self.assertTrue(errors(bad_map, "register_map"))


def _live():
    qemu = shutil.which("qemu-system-x86_64")
    image = Path(os.environ.get("BC250_QEMU_IMAGE", ROOT / "firmware-dumps/virt" / TRACE["image"]["file_name"]))
    tools = SPIKE.find_llvm_tool("llvm-mc") and SPIKE.find_llvm_tool("llvm-objcopy")
    return qemu if (qemu and tools and image.is_file()) else None, image


_QEMU, _IMAGE = _live()


@unittest.skipUnless(_QEMU, "QEMU, llvm-mc/llvm-objcopy or the verified guest image is missing; live spike skipped")
class LiveSpikeTests(unittest.TestCase):
    def test_live_spike_passes(self):
        if hashlib.sha256(_IMAGE.read_bytes()).hexdigest() != TRACE["image"]["sha256"]:
            self.skipTest("local image does not match the archived SHA-256")
        with tempfile.TemporaryDirectory() as tmp:
            code = SPIKE.main(["--image", str(_IMAGE), "--image-sha256", TRACE["image"]["sha256"],
                               "--timeout", "600", "--log", str(Path(tmp) / "serial.log"),
                               "--trace", str(Path(tmp) / "trace.json")])
            trace = json.loads((Path(tmp) / "trace.json").read_text())
        self.assertEqual(code, 0, trace["run"]["failures"])
        self.assertEqual([r["observed"] for r in trace["operations"]], [r["observed"] for r in TRACE["operations"]])


if __name__ == "__main__":
    unittest.main()
