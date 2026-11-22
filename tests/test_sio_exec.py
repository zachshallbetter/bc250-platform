"""VIRT-011/VIRT-012 runner tests on wholly synthetic IA-32 code; no vendor firmware is included.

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


def in_process(payload, read_default=0, limits=None, sha=None, fixture=None, install=()):
    """Run the worker engine here on synthetic code and build a trace (sandbox: null)."""
    lim = {**sx.DEFAULT_LIMITS, **SMALL, **(limits or {})}
    job = sx.job_for(payload, lim, read_default, fixture=fixture, install_ppis=install)
    if sha:
        job["payload_sha256"] = sha
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            result = w.Run(job).run()
        except w.Stop as exc:
            result = {"status": "stopped", "stop": {"reason": "load_error", "detail": str(exc), "eip": None}}
    events = [json.loads(line)["event"] for line in buf.getvalue().splitlines()]
    return sx.build_trace(events, result, None, lim, job["model"], payload, fixture=fixture)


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
        t = self.check(in_process(ex.service_module(13)))
        self.assertEqual(self.stop_reason(t), "unsupported_service")
        self.assertEqual(t["result"]["stop"]["service"], "AllocatePool")
        self.assertEqual(t["events"], [{"seq": 0, "kind": "pei_service", "name": "AllocatePool", "supported": False}])
        self.assertEqual(self.stop_reason(in_process(ex.service_module(0))), "unsupported_service")
        # LocatePpi is stubbed, but a PPI the model does not provide still stops the run.
        self.assertEqual(self.stop_reason(in_process(ex.service_module(2))), "unsupported_ppi")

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


class VariableServiceTests(unittest.TestCase):
    """VIRT-012: NotifyPpi dispatch, LocatePpi and ReadOnlyVariable2 backed by a Setup fixture."""

    def run_variant(self, selector=2, **kw):
        kw.setdefault("fixture", ex.synthetic_setup(selector))
        kw.setdefault("install", ["Smbus2"])
        t = in_process(ex.notify_variable_module(**kw.pop("module", {})), **kw)
        self.assertEqual(list(VALIDATOR.iter_errors(t)), [])
        return t

    def test_fixture_value_drives_the_trace_deterministically(self):
        a, b, c = self.run_variant(2), self.run_variant(2), self.run_variant(4)
        self.assertEqual(a["result"]["status"], "returned")
        self.assertEqual([p["phase"] for p in a["result"]["phases"]], ["entry", "notify"])
        self.assertEqual(a["hashes"], b["hashes"])
        self.assertEqual(sx.ec_writes(a["events"]), [[0x0B, 0x05, 2]])
        self.assertEqual(sx.ec_writes(c["events"]), [[0x0B, 0x05, 4]])
        self.assertEqual(a["hashes"]["sio_port_trace_sha256"], c["hashes"]["sio_port_trace_sha256"])
        names = [e.get("name") for e in a["events"] if e["kind"] == "pei_service"]
        self.assertEqual(names, ["NotifyPpi", "LocatePpi", "ReadOnlyVariable2.GetVariable"])

    def test_missing_variable_stops_with_the_trace(self):
        t = self.run_variant(fixture=ex.synthetic_setup(2, name="Other"))
        self.assertEqual(t["result"]["stop"]["reason"], "missing_variable")
        self.assertEqual(t["events"][-1]["variable"], "Setup")
        self.assertEqual(sx.ec_writes(t["events"]), [])

    def test_variable_ppi_without_a_fixture_is_unsupported(self):
        t = self.run_variant(fixture=None)
        self.assertEqual(t["result"]["stop"]["reason"], "unsupported_ppi")
        self.assertEqual(t["result"]["stop"]["guid"], ex.VARIABLE_PPI_GUID)

    def test_notify_on_an_uninstalled_ppi_stays_pending(self):
        t = self.run_variant(install=[])
        self.assertEqual(t["result"]["status"], "returned")
        self.assertEqual([p["phase"] for p in t["result"]["phases"]], ["entry"])
        self.assertEqual(t["result"]["pending_notifies"], [{"guid": ex.SMBUS2_GUID, "ppi": "Smbus2"}])
        self.assertEqual(sx.ec_writes(t["events"]), [])

    def test_smbus2_ppi_dispatches_notifies_but_any_call_stops(self):
        t = in_process(ex.smbus_call_module(), install=["Smbus2"])
        self.assertEqual(list(VALIDATOR.iter_errors(t)), [])
        self.assertEqual(t["result"]["stop"]["reason"], "unsupported_service")
        self.assertEqual(t["result"]["stop"]["service"], "Smbus2.Execute")
        self.assertEqual(t["model"]["trap_ppis"], ["Smbus2"])
        self.assertEqual(in_process(ex.module(ex.RET0), install=["Bogus"])["result"]["stop"]["reason"], "load_error")

    def test_small_buffer_gets_buffer_too_small_and_the_size(self):
        t = self.run_variant(module={"size": 4})
        ev = next(e for e in t["events"] if e.get("name") == "ReadOnlyVariable2.GetVariable")
        self.assertEqual((ev["status"], ev["requested_size"], ev["returned_size"]), (0x80000005, 4, ex.SYN_SIZE))

    def test_ec_window_decodes_only_after_ldn_0b_is_programmed(self):
        t = in_process(ex.module(b"\x66\xba\x20\x0a" + ex.mov_al(0x0B) + ex.OUT + ex.RET0))
        self.assertEqual(t["result"]["stop"]["reason"], "unexpected_io")
        self.assertEqual(t["result"]["stop"]["port"], 0x0A20)

    def test_pm_timer_advances_in_virtual_time(self):
        read = b"\x66\xba\x08\x04\xed"                  # mov dx, 0x408; in eax, dx
        t = in_process(ex.module(read + read + ex.RET0))
        self.assertEqual([e["value"] for e in t["events"]], [w.PM_TIMER_STEP, 2 * w.PM_TIMER_STEP])


class SetupFixtureTests(unittest.TestCase):
    def test_ifr_default_fixture_from_the_reviewed_export(self):
        f = sx.setup_fixture()
        data = bytes.fromhex(f["data_hex"])
        self.assertEqual((f["name"], f["size"], f["changes"]), ("Setup", 467, []))
        self.assertEqual(f["sha256"], "732220cbb10f508ad928d8cd84f6e70541635fedf26edd29341f2eb9550b69ee")
        self.assertEqual(data[19], 2)                                  # Fan Setting: Standard Mode
        self.assertEqual(list(data[21:30]), [60, 70, 80, 80, 85, 70, 80, 90, 90])
        self.assertEqual((data[261], data[429]), (0, 0))

    def test_variants_name_the_questions_they_change(self):
        full = sx.setup_fixture("fan-full-speed")["changes"]
        self.assertEqual(full, [{"offset": 19, "from": 2, "to": 4, "form": "0x2856 Hardware Monitor",
                                 "question": "Fan Setting"}])
        imc = sx.setup_fixture("imc-fan-enabled")["changes"][0]
        self.assertEqual((imc["form"], imc["question"]), ("0x28da IMC Fan Control", "IMC Fan Control"))
        mode = sx.setup_fixture("mode-table-b-no-question")["changes"][0]
        self.assertEqual((mode["offset"], mode["form"], mode["question"]), (261, None, None))

    def test_refuses_a_setup_buffer_not_rebuilt_from_ifr_defaults(self):
        import tempfile
        export = json.loads(sx.DEFAULT_EXPORT.read_text())
        export["nvram"]["current"][f"Setup:{sx.SETUP_GUID}"]["provenance"] = "copied_from_image"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.json"
            path.write_text(json.dumps(export))
            with self.assertRaises(ValueError):
                sx.setup_fixture(export_path=path)

    def test_predicted_curve_and_block_follow_cap_019(self):
        presets = [[{"temperature_points": [k] * 5, "duty_points_percent": [k] * 4} for k in (1, 2, 3, 4)],
                   [{"temperature_points": [k + 10] * 5, "duty_points_percent": [k + 10] * 4} for k in (1, 2, 3, 4)]]
        ch = {"fan": 2, "presets": presets, "selector_offset": 0, "mode_offset": 30}
        setup = bytearray(40)
        setup[0], setup[30] = 2, 1
        self.assertEqual(sx.predicted_curve(ch, setup)["source"], "table B preset 1")
        setup[30] = 3
        self.assertIsNone(sx.predicted_curve(ch, setup))
        setup[30], setup[0] = 0, 0
        setup[2:11] = bytes([60, 70, 80, 80, 85, 50, 80, 90, 90])
        curve = sx.predicted_curve(ch, setup)
        self.assertEqual(curve["source"], "custom (Setup)")
        block = sx.predicted_block(2, curve)
        got = [block[(0x0B, 0x30 + k)] for k in range(0x18)]
        self.assertEqual(got, [60, 70, 80, 80, 85, 85, 85, 0, 127, 0, 204, 0, 229, 0, 229, 0,
                               255, 0, 255, 0, 255, 0, 0, 0])


class RunnerGateTests(unittest.TestCase):
    def test_refuses_without_a_sandbox_backend(self):
        with mock.patch.object(sx.sys, "platform", "linux"):
            with self.assertRaises(sx.SandboxUnavailable):
                sx.sandbox_command(sys.executable)

    def test_only_reviewed_modules_are_enabled(self):
        with self.assertRaises(sx.bp.ImageError):
            sx.extract_module(b"", "FanTuningDxe")
        self.assertEqual(sx.SUPPORTED_MODULES, ("NCT6686DPeiInit", "FanTuningPei"))
        self.assertEqual(sx.NEEDS_FIXTURE, ("FanTuningPei",))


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

    def test_sandboxed_variable_service_run_matches_in_process(self):
        fixture = ex.synthetic_setup(4)
        t = sx.execute(ex.notify_variable_module(), fixture=fixture, install_ppis=["Smbus2"])
        self.assertEqual(t["result"]["status"], "returned")
        ref = in_process(ex.notify_variable_module(), fixture=fixture, install=["Smbus2"])
        self.assertEqual(t["hashes"], ref["hashes"])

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
