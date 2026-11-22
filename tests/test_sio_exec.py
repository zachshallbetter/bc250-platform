"""VIRT-011 runner tests on wholly synthetic IA-32 code; no vendor firmware is included.

The emulator tests run the worker's engine in this process (synthetic code
only) so they also run on CI hosts without a sandbox backend. The sandbox tests
start the real worker through tools/sio_exec.py and run where the platform
sandbox exists (macOS sandbox-exec); elsewhere they are skipped, and the
runner's refusal to start without a sandbox is tested instead.
"""
import contextlib
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
spec = importlib.util.spec_from_file_location("sio_exec", ROOT / "tools/sio_exec.py")
sx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sx)
import sio_exec_worker as w  # noqa: E402
import sio_exec_fixture as ex  # noqa: E402
import sio_fixture as fx  # noqa: E402

SCHEMA = json.loads((ROOT / "schemas/sio-exec-trace.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)
SMALL = {"max_instructions": 10_000, "max_guest_bytes": 1 << 20}


def in_process(payload, read_default=0, limits=None, sha=None):
    """Run the worker engine here on synthetic code and build a trace (sandbox: null)."""
    import hashlib
    import base64
    lim = {**sx.DEFAULT_LIMITS, **SMALL, **(limits or {})}
    job = {"job": "execute", "payload_b64": base64.b64encode(payload).decode(),
           "payload_sha256": sha or hashlib.sha256(payload).hexdigest(),
           "limits": {k: lim[k] for k in ("max_instructions", "max_guest_bytes")},
           "model": {"read_default": read_default}}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            result = w.Run(job).run()
        except w.Stop as exc:
            result = {"status": "stopped", "stop": {"reason": "load_error", "detail": str(exc), "eip": None}}
    events = [json.loads(line)["event"] for line in buf.getvalue().splitlines()]
    return sx.build_trace(events, result, None, lim, read_default, payload)


def has_sandbox():
    try:
        sx.sandbox_command(sys.executable)
        return True
    except sx.SandboxUnavailable:
        return False


class ModelTests(unittest.TestCase):
    def test_unlock_needs_two_consecutive_keys(self):
        m = w.SioModel(0)
        m.write(0x2E, 0x87)
        m.write(0x2E, 0x55)
        m.write(0x2E, 0x87)
        self.assertFalse(m.unlocked)
        m.write(0x2E, 0x87)
        self.assertTrue(m.unlocked)

    def test_data_writes_while_locked_are_ignored_and_reported(self):
        m = w.SioModel(0)
        note = m.write(0x2F, 0x12)
        self.assertTrue(note["ignored"])
        self.assertEqual(m.state()["globals"], {})

    def test_reads_report_where_the_value_came_from(self):
        m = w.SioModel(0x5A)
        for v in (0x87, 0x87, 0x20):
            m.write(0x2E, v)
        self.assertEqual(m.read(0x2F), (0xD4, {"phase": "data", "locked": False, "register": 0x20,
                                                "value_source": "linux_nct6683_chip_id"}))
        m.write(0x2E, 0x25)
        self.assertEqual(m.read(0x2F)[0], 0x5A)
        self.assertEqual(m.read(0x2F)[1]["value_source"], "model_read_default")


class ExecutionTests(unittest.TestCase):
    def check(self, trace):
        self.assertEqual(list(VALIDATOR.iter_errors(trace)), [])
        return trace

    def stop_reason(self, trace):
        self.assertEqual(trace["result"]["status"], "stopped")
        return trace["result"]["stop"]["reason"]

    def test_schema_is_valid(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_deterministic_ordered_trace(self):
        a = self.check(in_process(ex.config_module()))
        b = self.check(in_process(ex.config_module()))
        self.assertEqual(a["result"]["status"], "returned")
        self.assertEqual(a["result"]["return_status"], 0)
        self.assertEqual(sx.sio_port_sequence(a["events"]), ex.CONFIG_PORTS)
        self.assertEqual(a["hashes"], b["hashes"])
        self.assertEqual(a["result"]["sio_state"]["ldns"], {"0x0b": {"0x30": 1, "0x60": 10, "0x61": 32}})
        self.assertEqual(a["hashes"]["sio_port_trace_sha256"], sx.sha(ex.CONFIG_PORTS))
        self.assertEqual(a["label"], "host firmware executed against a virtual SIO interface")

    def test_canonical_hash_is_order_sensitive(self):
        ports = list(ex.CONFIG_PORTS)
        self.assertNotEqual(sx.sha(ports), sx.sha(ports[1:] + ports[:1]))
        self.assertEqual(sx.canonical({"b": 1, "a": [2]}), b'{"a":[2],"b":1}')

    def test_unexpected_port_stops_and_keeps_the_trace(self):
        t = self.check(in_process(ex.unexpected_port_module()))
        self.assertEqual(self.stop_reason(t), "unexpected_io")
        self.assertEqual(t["result"]["stop"]["port"], 0x80)
        self.assertEqual([(e["port"], e["value"]) for e in t["events"]], [(0x2E, 0x87), (0x2E, 0x87), (0x80, 0x87)])
        self.assertIsNone(t["events"][-1]["device"])

    def test_missing_pei_service_stops(self):
        t = self.check(in_process(ex.service_module(2)))
        self.assertEqual(self.stop_reason(t), "unsupported_service")
        self.assertEqual(t["result"]["stop"]["service"], "LocatePpi")
        self.assertEqual(t["events"], [{"seq": 0, "kind": "pei_service", "name": "LocatePpi", "supported": False}])
        self.assertEqual(self.stop_reason(in_process(ex.service_module(13))), "unsupported_service")

    def test_out_of_range_memory_stops(self):
        t = self.check(in_process(ex.unmapped_read_module()))
        self.assertEqual(self.stop_reason(t), "unmapped_memory")
        self.assertEqual(t["result"]["stop"]["address"], 0x10)

    def test_writes_to_code_stop_but_data_writes_do_not(self):
        self.assertEqual(self.stop_reason(self.check(in_process(ex.code_write_module()))), "write_to_code")
        self.assertEqual(in_process(ex.data_write_module())["result"]["status"], "returned")

    def test_machine_state_instructions_stop(self):
        t = self.check(in_process(ex.rdmsr_module()))
        self.assertEqual(self.stop_reason(t), "unsupported_instruction")
        self.assertEqual(t["result"]["stop"]["instruction"], "rdmsr")

    def test_instruction_limit_stops(self):
        t = self.check(in_process(ex.spin_module(), limits={"max_instructions": 500}))
        self.assertEqual(self.stop_reason(t), "instruction_limit")
        self.assertEqual(t["result"]["status"], "stopped")

    def test_pinned_hash_mismatch_refuses_to_load(self):
        t = self.check(in_process(ex.config_module(), sha="0" * 64))
        self.assertEqual(self.stop_reason(t), "load_error")
        self.assertEqual(t["events"], [])

    def test_mmio_outside_modeled_registers_stops(self):
        self.assertEqual(in_process(ex.mmio_module(0x48))["result"]["status"], "returned")
        self.assertEqual(self.stop_reason(in_process(ex.mmio_module(0x40))), "unexpected_mmio")
        t = self.check(in_process(ex.mmio_module(0x48, write=True)))
        self.assertEqual(t["result"]["status"], "returned")
        self.assertEqual(t["events"][0]["register"], "lpc_io_mem_port_decode_enable")


class ComparisonTests(unittest.TestCase):
    def test_walker_trace_matches_static_table(self):
        payload = ex.walker_module()
        for read_default, masked in ((0x00, 0x03), (0xFF, 0xF3)):
            trace = in_process(payload, read_default=read_default)
            self.assertEqual(trace["result"]["status"], "returned")
            doc = sx.compare(trace, payload)
            self.assertEqual((doc["entries_agree"], doc["entries_total"]), (len(fx.INIT_TABLE), len(fx.INIT_TABLE)))
            self.assertEqual(doc["observed_beyond_table"], [])
            rmw = next(r for r in doc["rows"] if r["static"][1])
            self.assertEqual(rmw["observed"], [["in", 0x2F, read_default], ["out", 0x2F, masked]])

    def test_divergent_trace_is_reported_not_hidden(self):
        payload = ex.walker_module()
        trace = in_process(payload)
        trace["events"] = [e for e in trace["events"] if not (e["kind"] == "io" and e["value"] == 0x0B)]
        doc = sx.compare(trace, payload)
        self.assertLess(doc["entries_agree"], doc["entries_total"])
        self.assertTrue(any(not r["agrees"] for r in doc["rows"]))

    def test_predicted_ports_follow_walker_semantics(self):
        rows = sx.predicted_ports([(0x2E, 0, 0x87, None), (0x2F, 0xF0, 0x03, None)], [0xAB])
        self.assertEqual(rows[0]["ops"], [["out", 0x2E, 0x87]])
        self.assertEqual(rows[1]["ops"], [["in", 0x2F, 0xAB], ["out", 0x2F, 0xA3]])


class RunnerGateTests(unittest.TestCase):
    def test_refuses_without_a_sandbox_backend(self):
        with mock.patch.object(sx.sys, "platform", "linux"):
            with self.assertRaises(sx.SandboxUnavailable):
                sx.sandbox_command(sys.executable)

    def test_only_nct6686d_pei_init_is_enabled(self):
        with self.assertRaises(sx.bp.ImageError):
            sx.extract_module(b"", "FanTuningPei")


@unittest.skipUnless(has_sandbox(), "platform sandbox backend not available on this host")
class SandboxTests(unittest.TestCase):
    def test_network_files_processes_are_denied(self):
        _, result, sandbox = sx.run_worker({"job": "probe"}, sx.DEFAULT_LIMITS)
        self.assertEqual(result["status"], "probe")
        probe = result["probe"]
        for name in ("network_tcp", "network_udp", "file_write", "fork", "exec"):
            self.assertEqual(probe[name], "denied: PermissionError", name)
        self.assertTrue(probe["device_open"].startswith("denied"))
        self.assertNotEqual(probe["euid"], 0)
        self.assertEqual(sandbox["backend"], "macos-sandbox-exec")

    def test_sandboxed_run_matches_in_process_hash(self):
        t = sx.execute(ex.config_module())
        self.assertEqual(list(VALIDATOR.iter_errors(t)), [])
        self.assertEqual(t["result"]["status"], "returned")
        self.assertEqual(t["hashes"], in_process(ex.config_module())["hashes"])
        self.assertEqual(t["emulator"]["name"], "unicorn")

    def test_unexpected_port_stops_in_the_sandbox(self):
        t = sx.execute(ex.unexpected_port_module())
        self.assertEqual(t["result"]["stop"]["reason"], "unexpected_io")

    def test_wall_clock_limit_kills_and_keeps_streamed_events(self):
        prefix = ex.MOV_DX_2E + ex.mov_al(0x87) + ex.OUT + ex.OUT
        t = sx.execute(ex.spin_module(prefix), limits={"max_instructions": 10 ** 12, "wall_clock_seconds": 2,
                                                       "cpu_seconds": 60})
        self.assertEqual(t["result"]["stop"]["reason"], "wall_clock_limit")
        self.assertEqual(sx.sio_port_sequence(t["events"]), [["out", 0x2E, 0x87], ["out", 0x2E, 0x87]])
        self.assertEqual(list(VALIDATOR.iter_errors(t)), [])

    def test_cpu_limit_kills(self):
        t = sx.execute(ex.spin_module(), limits={"max_instructions": 10 ** 12, "wall_clock_seconds": 30,
                                                 "cpu_seconds": 1})
        self.assertEqual(t["result"]["stop"]["reason"], "cpu_limit")

    def test_resident_memory_limit_kills(self):
        limits = dict(sx.DEFAULT_LIMITS, max_rss_bytes=96 << 20, wall_clock_seconds=30)
        _, result, _ = sx.run_worker({"job": "hog", "megabytes": True}, limits)
        self.assertEqual(result["stop"]["reason"], "host_memory_limit")


if __name__ == "__main__":
    unittest.main()
