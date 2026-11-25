"""Local QEMU lab (VIRT-009): disabled by default, refuses unpinned inputs, runs a fake QEMU end to end."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import qemu_lab

HERE = Path(__file__).resolve().parent
FAKE_QEMU = HERE / "fixtures" / "qemu" / "fake_qemu.py"
HARNESS_PRESENT = qemu_lab.SMOKE_PATH.is_file()


class DisabledTests(unittest.TestCase):
    def test_off_without_the_switch(self):
        lab = qemu_lab.QemuLab({})
        self.assertFalse(lab.enabled)
        self.assertIn("not available in this deployment", lab.reason)
        status = lab.status()
        self.assertIs(status["bc250_hardware"], False)
        self.assertIsNone(status["engine"])
        self.assertTrue(all(not e["available"] for e in status["experiments"]))
        with self.assertRaises(qemu_lab.LabUnavailable):
            lab.start("alpine_boot")

    def test_off_when_harness_is_absent(self):
        lab = qemu_lab.QemuLab({"BC250_QEMU_ENABLED": "1"}, smoke_path=Path("/nonexistent/qemu_smoke.py"))
        self.assertFalse(lab.enabled)
        self.assertIn("harness", lab.reason)

    @unittest.skipUnless(HARNESS_PRESENT, "harness is not shipped in the deployed image")
    def test_blocked_without_a_pinned_matching_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "guest.iso"
            image.write_bytes(b"not the pinned image")
            cases = (
                ({"BC250_QEMU_ENABLED": "1"}, None, "does not name an image"),
                ({"BC250_QEMU_ENABLED": "1", "BC250_QEMU_IMAGE": str(image)}, "0" * 64, "does not match"),
                ({"BC250_QEMU_ENABLED": "1", "BC250_QEMU_IMAGE": str(image),
                  "BC250_QEMU_BINARY": "/nonexistent/qemu"}, hashlib.sha256(image.read_bytes()).hexdigest(),
                 "not found"),
            )
            for env, sha, reason in cases:
                with self.subTest(reason=reason):
                    lab = qemu_lab.QemuLab(env, expected_image_sha256=sha)
                    self.assertFalse(lab.enabled)
                    self.assertIn(reason, lab.reason)

    def test_pinned_bus_hash_requires_a_passing_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "replay.json"
            for doc, expected in (({"passed": True, "normalized_hash": "a" * 64}, "a" * 64),
                                  ({"passed": False, "normalized_hash": "a" * 64}, None),
                                  ({"passed": True, "normalized_hash": "short"}, None), ([], None)):
                path.write_text(json.dumps(doc))
                self.assertEqual(qemu_lab.pinned_bus_hash(path), expected)
        self.assertIsNone(qemu_lab.pinned_bus_hash(Path("/nonexistent.json")))

    def test_repo_root_for_checkout_and_deployed_layouts(self):
        self.assertEqual(qemu_lab.repo_root(Path("/app")), Path("/app"))
        self.assertEqual(qemu_lab.repo_root(Path("/srv/x/apps/bc250-cloud/python")), Path("/srv/x"))
        self.assertEqual(qemu_lab.repo_root(Path("/a/b/c/python")), Path("/a/b/c/python"))

    def test_pinned_sha_comes_from_the_baseline_manifest(self):
        if qemu_lab.BASELINE_PATH.is_file():
            self.assertRegex(qemu_lab.pinned_image_sha256(), r"^[0-9a-f]{64}$")
        self.assertIsNone(qemu_lab.pinned_image_sha256(Path("/nonexistent.json")))


@unittest.skipUnless(HARNESS_PRESENT, "harness is not shipped in the deployed image")
class FakeQemuTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image = Path(self.tmp.name) / "guest.iso"
        self.image.write_bytes(b"fake guest image")
        self.argv = Path(self.tmp.name) / "argv.json"
        self.env = {"BC250_QEMU_ENABLED": "1", "BC250_QEMU_IMAGE": str(self.image), "BC250_QEMU_BINARY": str(FAKE_QEMU)}
        patcher = mock.patch.dict(os.environ, {"FAKE_QEMU_ARGV": str(self.argv), "FAKE_QEMU_MODE": "ok"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def lab(self):
        lab = qemu_lab.QemuLab(self.env, expected_image_sha256=hashlib.sha256(self.image.read_bytes()).hexdigest())
        self.assertTrue(lab.enabled, lab.reason)
        return lab

    def run_to_end(self, lab, experiment):
        lab.start(experiment)
        lab.wait(60)
        return lab.run_view()["run"]

    def test_boot_run_reports_stages_inventory_and_safe_command(self):
        lab = self.lab()
        status = lab.status()
        self.assertEqual(status["engine"]["accelerator"], "tcg")
        self.assertEqual(status["image"]["sha256"], hashlib.sha256(self.image.read_bytes()).hexdigest())
        run = self.run_to_end(lab, "alpine_boot")
        self.assertEqual(run["state"], "passed", run["failures"])
        self.assertEqual(run["inventory"]["kernel"], "6.0.0-fake")
        self.assertEqual(run["inventory"]["pci"][0]["vendor"], "0x8086")
        reached = {s["id"] for s in run["stages"] if s["reached"]}
        self.assertEqual(reached, {"bootloader", "kernel_userspace", "login_prompt", "logged_in", "guest_script",
                                   "script_complete", "powered_off"})
        self.assertNotIn("\x1b", run["console"]["text"])
        self.assertIn("real emulator output", run["console"]["source"])
        args = json.loads(self.argv.read_text())
        for flag in ("-snapshot", "-nodefaults"):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("-accel") + 1], "tcg")
        self.assertEqual(args[args.index("-nic") + 1], "none")
        self.assertEqual(run["command"][run["command"].index("-cdrom") + 1], "<image>")
        report = lab.report()
        self.assertEqual((report["backend"], report["run"]["state"]), ("QEMU_guest", "passed"))
        self.assertEqual(report["stages"], run["stages"])
        self.assertIsNone(report["source_revision"])
        view = lab.run_view()
        self.assertIs(view["bc250_hardware"], False)
        self.assertIs(view["replay_deterministic"], False)
        self.assertEqual(view["evidence"]["verification"], "unverified")

    def test_console_is_paged_by_offset(self):
        lab = self.lab()
        self.run_to_end(lab, "alpine_boot")
        whole = lab.run_view()["run"]["console"]
        later = lab.run_view(since=10)["run"]["console"]
        self.assertEqual(later["text"], whole["text"][10:])
        self.assertEqual(lab.run_view(since=10 ** 9)["run"]["console"]["text"], "")

    def test_failures_are_reported_never_substituted(self):
        for mode, failure in (("exit3", "qemu_exit_3"), ("hang", "timeout")):
            with self.subTest(mode=mode), mock.patch.dict(os.environ, {"FAKE_QEMU_MODE": mode}), \
                    mock.patch.object(qemu_lab, "RUN_TIMEOUT_SECONDS", 3):
                run = self.run_to_end(self.lab(), "alpine_boot")
                self.assertEqual(run["state"], "failed")
                self.assertFalse(run["passed"])
                self.assertIn(failure, run["failures"])
                self.assertFalse(next(s for s in run["stages"] if s["id"] == "powered_off")["reached"])

    def test_edu_trace_without_register_lines_fails(self):
        lab = self.lab()
        if lab.spike is None:
            self.skipTest("tools/pci_spike.py not present")
        lab.experiment_blocks.pop("edu_device_trace", None)

        def fake_build(ops, out_dir):
            (Path(out_dir) / "eduprobe").write_bytes(b"\x7fELF")
            return "0" * 64

        with mock.patch.object(lab.spike, "build_probe", fake_build):
            run = self.run_to_end(lab, "edu_device_trace")
        self.assertEqual(run["state"], "failed")
        self.assertEqual(run["edu_trace"]["enumeration"]["device"], "0x11e8")
        self.assertTrue(run["edu_trace"]["operations"])
        self.assertFalse(any(o["ok"] for o in run["edu_trace"]["operations"]))
        self.assertTrue(all(r["issued_to_guest"] is False for r in run["edu_trace"]["rejected_requests"]))
        bus = run["edu_trace"]["bus_trace"]
        if lab.trace is not None:
            codes = {d["code"] for d in bus["diagnostics"]}
            self.assertLessEqual({"TRACE_MISMATCH", "DEVICE_MISSING"}, codes)
            self.assertIn("bus trace: DEVICE_MISSING", run["failures"])
            self.assertEqual(bus["event_count"], 0)
            self.assertIn("<run-dir>/qemu-trace.log", run["command"])
            self.assertFalse(bus["matches_pinned"])
        args = json.loads(self.argv.read_text())
        self.assertIn("edu", args)
        self.assertNotIn(str(Path(self.tmp.name)), " ".join(run["command"]))

    def test_one_run_at_a_time_and_allowlist_only(self):
        lab = self.lab()
        with mock.patch.dict(os.environ, {"FAKE_QEMU_MODE": "hang"}), mock.patch.object(qemu_lab, "RUN_TIMEOUT_SECONDS", 3):
            self.assertIsNone(lab.report())
            lab.start("alpine_boot")
            with self.assertRaises(qemu_lab.LabBusy):
                lab.start("alpine_boot")
            self.assertIsNone(lab.report())
            lab.wait(30)
        for bad in ("../../bin/sh", "alpine_boot; rm -rf /", None, 1, ["alpine_boot"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                lab.start(bad)

    def test_blocked_experiment_is_refused(self):
        lab = qemu_lab.QemuLab(self.env, expected_image_sha256=hashlib.sha256(self.image.read_bytes()).hexdigest(),
                               spike_path=Path("/nonexistent/pci_spike.py"))
        self.assertTrue(lab.enabled)
        edu = next(e for e in lab.status()["experiments"] if e["name"] == "edu_device_trace")
        self.assertFalse(edu["available"])
        with self.assertRaises(qemu_lab.LabUnavailable):
            lab.start("edu_device_trace")


@unittest.skipUnless(HARNESS_PRESENT, "harness is not shipped in the deployed image")
class InteractiveShellTests(unittest.TestCase):
    """Typed input reaches only the guest console, within limits, and Stop powers the guest off."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image = Path(self.tmp.name) / "guest.iso"
        self.image.write_bytes(b"fake guest image")
        patcher = mock.patch.dict(os.environ, {"FAKE_QEMU_MODE": "interactive",
                                               "FAKE_QEMU_ARGV": str(Path(self.tmp.name) / "argv.json")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.lab = qemu_lab.QemuLab({"BC250_QEMU_ENABLED": "1", "BC250_QEMU_IMAGE": str(self.image),
                                     "BC250_QEMU_BINARY": str(FAKE_QEMU)},
                                    expected_image_sha256=hashlib.sha256(self.image.read_bytes()).hexdigest())

    def wait_for(self, check, seconds=20):
        import time
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            view = self.lab.run_view()["run"]
            if check(view):
                return view
            time.sleep(0.1)
        self.fail("condition not reached")

    def test_typed_lines_reach_the_guest_and_stop_ends_the_session(self):
        with self.assertRaises(qemu_lab.LabBusy):
            self.lab.send_input("ls\n")
        self.lab.start("interactive_shell")
        view = self.wait_for(lambda v: (v.get("interactive") or {}).get("accepting_input"))
        self.assertEqual(view["interactive"]["limit_seconds"], qemu_lab.INTERACTIVE_TIMEOUT_SECONDS)
        self.assertEqual(self.lab.send_input("echo hi\n"), {"queued": 8})
        view = self.wait_for(lambda v: "out: echo hi" in v["console"]["text"])
        self.assertNotIn("[1;34m", view["console"]["text"])
        self.assertNotIn("\x1b", view["console"]["text"])
        self.lab.stop_interactive()
        self.lab.wait(20)
        run = self.lab.run_view()["run"]
        self.assertEqual((run["state"], run["failures"]), ("ended", []))
        self.assertEqual(run["interactive"]["state"], "poweroff_sent")
        self.assertIsNone(self.lab.report())
        self.assertEqual(self.lab.finished_runs()[0]["state"], "ended")
        with self.assertRaises(qemu_lab.LabBusy):
            self.lab.send_input("ls\n")

    def test_input_is_limited_to_safe_characters_and_size(self):
        self.lab.start("interactive_shell")
        self.wait_for(lambda v: (v.get("interactive") or {}).get("accepting_input"))
        for bad in ("", "x" * (qemu_lab.MAX_INPUT_CHARS + 1), "\x1b[A", "caf\u00e9\n", b"ls", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.lab.send_input(bad)
        self.assertEqual(self.lab.send_input("\x03"), {"queued": 1})
        self.lab.stop_interactive()
        self.lab.wait(20)

    def test_interactive_runs_are_listed_but_not_experiments(self):
        names = {e["name"]: e for e in self.lab.status()["experiments"]}
        self.assertTrue(names["interactive_shell"]["interactive"])
        self.assertFalse(names["alpine_boot"]["interactive"])
        self.assertIn("interactive_robin", names)


ROBIN_ARCHIVE = qemu_lab.REPO_ROOT / "research" / "virt" / "robin-pci"


@unittest.skipUnless(HARNESS_PRESENT and qemu_lab.ROBIN_PATH.is_file(), "harness is not shipped in the deployed image")
class RobinStubTests(unittest.TestCase):
    """robin_pci_boot runs only on a patched 11.1.3 build and fails closed on any boundary mismatch."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image = Path(self.tmp.name) / "guest.iso"
        self.image.write_bytes(b"fake guest image")
        self.argv = Path(self.tmp.name) / "argv.json"
        self.env = {"BC250_QEMU_ENABLED": "1", "BC250_QEMU_IMAGE": str(self.image),
                    "BC250_QEMU_BINARY": str(FAKE_QEMU), "BC250_QEMU_ROBIN_BINARY": str(FAKE_QEMU)}
        patcher = mock.patch.dict(os.environ, {
            "FAKE_QEMU_ARGV": str(self.argv), "FAKE_QEMU_MODE": "ok", "FAKE_QEMU_ROBIN": "1",
            "FAKE_QEMU_VERSION": "QEMU emulator version 11.1.3",
            "FAKE_QEMU_ROBIN_SERIAL": str(ROBIN_ARCHIVE / "serial.txt")})
        patcher.start()
        self.addCleanup(patcher.stop)
        which = qemu_lab.shutil.which  # CI runners lack bsdtar; the kernel extraction itself is faked below
        self.bsdtar = mock.patch.object(qemu_lab.shutil, "which",
                                        side_effect=lambda name: "/usr/bin/bsdtar" if name == "bsdtar" else which(name))
        self.bsdtar.start()
        self.addCleanup(self.bsdtar.stop)

    def lab(self, env=None):
        lab = qemu_lab.QemuLab(env or self.env,
                               expected_image_sha256=hashlib.sha256(self.image.read_bytes()).hexdigest())
        self.assertTrue(lab.enabled, lab.reason)
        return lab

    def block(self, lab):
        return next(e for e in lab.status()["experiments"] if e["name"] == "robin_pci_boot")["reason"]

    def run_robin(self, lab, experiment="robin_pci_boot"):
        def fake_kernel(run_dir):  # stands in for extracting the pinned kernel from the image
            kernel, initrd = run_dir / "vmlinuz-virt", run_dir / "initramfs-virt"
            kernel.write_bytes(b"k")
            initrd.write_bytes(b"i")
            return kernel, initrd

        with mock.patch.object(lab, "_guest_kernel", side_effect=fake_kernel):
            lab.start(experiment)
            lab.wait(60)
        return lab.run_view()["run"]

    def test_blocked_until_a_patched_11_1_3_build_is_named(self):
        env = {k: v for k, v in self.env.items() if k != "BC250_QEMU_ROBIN_BINARY"}
        self.assertIn("BC250_QEMU_ROBIN_BINARY", self.block(self.lab(env)))
        with mock.patch.dict(os.environ, {"FAKE_QEMU_ROBIN": "0"}):
            self.assertIn("does not provide the robin-pci-stub", self.block(self.lab()))
        with mock.patch.dict(os.environ, {"FAKE_QEMU_VERSION": "QEMU emulator version 11.0.0"}):
            self.assertIn("11.1.3", self.block(self.lab()))
        lab = self.lab(env)
        with self.assertRaises(qemu_lab.LabUnavailable):
            lab.start("robin_pci_boot")
        self.bsdtar.stop()
        with mock.patch.object(qemu_lab.shutil, "which", return_value=None):
            self.assertIn("bsdtar", self.block(qemu_lab.QemuLab(
                self.env, expected_image_sha256=hashlib.sha256(self.image.read_bytes()).hexdigest())))
        self.bsdtar.start()

    def test_recorded_enumeration_passes_with_four_matching_bars(self):
        lab = self.lab()
        self.assertIsNone(self.block(lab))
        run = self.run_robin(lab)
        self.assertEqual(run["state"], "passed", run["failures"])
        robin = run["robin_pci"]
        self.assertEqual(robin["stop"], "robin_enumerated_driver_gated")
        self.assertEqual(robin["device"]["driver"], "none")
        self.assertEqual([b["index"] for b in robin["bars"]], [0, 2, 4, 5])
        self.assertTrue(all(b["ok"] for b in robin["bars"]))
        self.assertTrue(robin["guards_on_cmdline"])
        self.assertIn("0x13fe", {p["device"] for p in run["inventory"]["pci"]})
        stages = {s["id"]: s["reached"] for s in run["stages"]}
        self.assertNotIn("bootloader", stages)
        self.assertTrue(stages["script_complete"] and stages["powered_off"])
        args = json.loads(self.argv.read_text())
        self.assertEqual(args[args.index("-device") + 1], "robin-pci-stub")
        for guard in ("nomodeset", "module_blacklist=amdgpu", "initcall_blacklist=amdgpu_init"):
            self.assertIn(guard, args[args.index("-append") + 1].split())
        self.assertIn("<run-dir>/vmlinuz-virt", run["command"])
        report = lab.report()
        self.assertEqual(report["experiment"]["name"], "robin_pci_boot")
        self.assertEqual(report["engine"]["version"], "QEMU emulator version 11.1.3")
        self.assertIn(qemu_lab.ROBIN_LIMITATION, report["limitations"])

    def run_discovery(self, experiment, transcript, stderr=None):
        lab = self.lab()
        for name in qemu_lab.ROBIN_EXPERIMENTS:
            lab.experiment_blocks.pop(name, None)  # CI runners may lack LLVM; the probe build is faked below

        def fake_probe(directory):
            (directory / "robinprobe").write_bytes(b"\x7fELF")
            return "0" * 64

        env = {"FAKE_QEMU_DISCOVERY_SERIAL": str(ROBIN_ARCHIVE / transcript),
               "FAKE_QEMU_STDERR": str(ROBIN_ARCHIVE / stderr) if stderr else ""}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(lab.robin.probe, "build_probe", fake_probe):
            return lab, self.run_robin(lab, experiment)

    def test_discovery_on_reads_the_synthetic_table(self):
        lab, run = self.run_discovery("robin_discovery_on", "discovery-on.txt")
        self.assertEqual(run["state"], "passed", run["failures"])
        robin = run["robin_pci"]
        self.assertEqual((robin["discovery_mode"], robin["stop"]), ("on", "synthetic_discovery_read_driver_gated"))
        result = robin["discovery"]["guest_result"]
        self.assertEqual((result["exit_code"], result["bytes_read"]), (0, 10240))
        self.assertEqual(result["sha256"], robin["discovery"]["expected_sha256"])
        args = json.loads(self.argv.read_text())
        self.assertEqual(args[args.index("-device") + 1], "robin-pci-stub,discovery=on")
        self.assertIn("virtio-blk-pci,drive=probe", args)
        self.assertTrue(next(s for s in run["stages"] if s["id"] == "script_complete")["reached"])
        self.assertIn(qemu_lab.DISCOVERY_LIMITATION, lab.report()["limitations"])

    def test_discovery_off_reports_readiness_unavailable(self):
        _, run = self.run_discovery("robin_discovery_off", "discovery-off.txt")
        self.assertEqual(run["state"], "passed", run["failures"])
        self.assertEqual(run["robin_pci"]["stop"], "discovery_readiness_unavailable")
        self.assertIsNone(run["robin_pci"]["discovery"]["expected_sha256"])
        self.assertEqual(json.loads(self.argv.read_text())[json.loads(self.argv.read_text()).index("-device") + 1],
                         "robin-pci-stub,discovery=off")

    def test_discovery_on_without_a_table_fails(self):
        _, run = self.run_discovery("robin_discovery_on", "discovery-off.txt")
        self.assertEqual(run["state"], "failed")
        self.assertIn("robin boundary: discovery_readiness_unavailable (expected synthetic_discovery_read_driver_gated)",
                      run["failures"])

    def test_bad_checksum_table_is_rejected_by_the_guest(self):
        lab, run = self.run_discovery("robin_discovery_bad_checksum", "discovery-bad-checksum.txt")
        self.assertEqual(run["state"], "passed", run["failures"])
        robin = run["robin_pci"]
        self.assertEqual(robin["stop"], "discovery_checksum_rejected_driver_gated")
        self.assertEqual(robin["discovery"]["guest_result"]["exit_code"], 43)
        self.assertEqual(robin["discovery"]["guest_result"]["sha256"], robin["discovery"]["expected_sha256"])
        self.assertNotEqual(robin["discovery"]["expected_sha256"], lab._expected_table_sha("on"))
        args = json.loads(self.argv.read_text())
        self.assertEqual(args[args.index("-device") + 1], "robin-pci-stub,discovery=on,discovery-bad-checksum=on")

    def test_bad_ipds_directories_are_rejected_by_the_guest(self):
        for experiment, mode, exit_code, stop in (
                ("robin_discovery_bad_ipds_checksum", "bad-ipds-checksum", 47,
                 "discovery_ipds_checksum_rejected_driver_gated"),
                ("robin_discovery_bad_ipds_bounds", "bad-ipds-bounds", 48,
                 "discovery_ipds_bounds_rejected_driver_gated")):
            with self.subTest(experiment):
                lab, run = self.run_discovery(experiment, f"discovery-{mode}.txt")
                self.assertEqual(run["state"], "passed", run["failures"])
                robin = run["robin_pci"]
                self.assertEqual((robin["discovery_mode"], robin["stop"]), (mode, stop))
                result = robin["discovery"]["guest_result"]
                self.assertEqual((result["exit_code"], result["bytes_read"]), (exit_code, 10240))
                self.assertEqual(result["sha256"], robin["discovery"]["expected_sha256"])
                self.assertNotIn(robin["discovery"]["expected_sha256"],
                                 (lab._expected_table_sha("on"), lab._expected_table_sha("bad-checksum")))
                args = json.loads(self.argv.read_text())
                self.assertEqual(args[args.index("-device") + 1], f"robin-pci-stub,discovery=on,discovery-{mode}=on")

    def test_bad_ipds_checksum_transcript_fails_the_bounds_experiment(self):
        _, run = self.run_discovery("robin_discovery_bad_ipds_bounds", "discovery-bad-ipds-checksum.txt")
        self.assertEqual(run["state"], "failed")
        self.assertIn("robin boundary: discovery_ipds_checksum_rejected_driver_gated "
                      "(expected discovery_ipds_bounds_rejected_driver_gated)", run["failures"])

    def test_out_of_range_reads_need_the_three_qemu_refusals(self):
        _, run = self.run_discovery("robin_discovery_out_of_range", "discovery-out-of-range.txt",
                                    stderr="discovery-out-of-range-qemu.txt")
        self.assertEqual(run["state"], "passed", run["failures"])
        discovery = run["robin_pci"]["discovery"]
        self.assertEqual(run["robin_pci"]["stop"], "discovery_range_reads_rejected_driver_gated")
        self.assertEqual(discovery["qemu_refusals"], discovery["expected_refusals"])
        args = json.loads(self.argv.read_text())
        self.assertEqual(args[args.index("-d") + 1], "guest_errors")

    def test_out_of_range_without_qemu_refusals_fails(self):
        _, run = self.run_discovery("robin_discovery_out_of_range", "discovery-out-of-range.txt")
        self.assertEqual(run["state"], "failed")
        self.assertEqual(run["robin_pci"]["discovery"]["qemu_refusals"], [])
        self.assertIn("robin boundary: discovery_range_refusals_missing_or_unexpected "
                      "(expected discovery_range_reads_rejected_driver_gated)", run["failures"])

    def test_control_transcript_without_the_stub_fails(self):
        with mock.patch.dict(os.environ, {"FAKE_QEMU_ROBIN_SERIAL": str(ROBIN_ARCHIVE / "control-serial.txt")}):
            run = self.run_robin(self.lab())
        self.assertEqual(run["state"], "failed")
        self.assertIn("robin boundary: robin_identity_missing_or_ambiguous (expected robin_enumerated_driver_gated)",
                      run["failures"])
        self.assertIsNone(run["robin_pci"]["device"])


if __name__ == "__main__":
    unittest.main()
