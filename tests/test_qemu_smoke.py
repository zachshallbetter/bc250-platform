"""VIRT-001 smoke harness tests: synthetic serial logs and a fake QEMU; the live boot runs only where QEMU and the image exist.

No firmware, BC-250 ROM or network is involved. The fake QEMU is a tiny Python script
that prints an original synthetic console transcript.
"""
import ast
import hashlib
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("qemu_smoke", ROOT / "tools/qemu_smoke.py")
SMOKE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SMOKE)
SCHEMA = json.loads((ROOT / "schemas/qemu-guest-manifest.schema.json").read_text(encoding="utf-8"))
ARCHIVED = ROOT / "research/virt/qemu-baseline/generic-qemu-manifest.json"

INVENTORY_OUTPUT = textwrap.dedent("""\
    @@BC250-SMOKE-BEGIN@@
    x86_64
    6.0.0-synthetic
    vendor_id\t: SyntheticCPU
    cpu family\t: 1
    model name\t: Synthetic test CPU
    flags\t\t: fpu sse2 lm
    PCI 0000:00:00.0 0x1234 0x0001 0x060000
    ACPI DSDT
    ACPI FACP
    @@BC250-SMOKE-END@@
    """)


def fake_qemu(directory, mode):
    """Write an executable stand-in for qemu-system-x86_64 that plays a synthetic console."""
    path = Path(directory) / "qemu-system-x86_64"
    script = f"""#!{sys.executable}
import sys, time
mode = {mode!r}
out = sys.stdout
if "--version" in sys.argv:
    print("QEMU emulator version 0.0.0 (synthetic test stand-in)")
    sys.exit(0)
if mode == "silent_exit":
    sys.exit(3)
if mode == "stderr_burst":
    sys.stderr.write("early QEMU diagnostic\\n" + "x" * (1024 * 1024))
    sys.stderr.flush()
out.write("Synthetic boot\\r\\nsynth login: "); out.flush()
if mode == "exit_after_prompt":
    sys.exit(0)
if mode == "hang":
    time.sleep(60)
line = sys.stdin.readline()
out.write("root\\r\\nsynth:~# "); out.flush()  # a tty echoes the typed login first
line = sys.stdin.readline()
out.write({json.dumps(INVENTORY_OUTPUT.replace(chr(10), chr(13) + chr(10)))}); out.flush()
if mode == "no_inventory_end":
    time.sleep(60)
line = sys.stdin.readline()
sys.exit(0 if line.strip() == "poweroff" else 5)
"""
    if mode == "no_inventory_end":
        script = script.replace("@@BC250-SMOKE-END@@", "(truncated)")
    path.write_text(script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


class SessionTests(unittest.TestCase):
    def test_session_drives_login_inventory_poweroff(self):
        s = SMOKE.SerialSession()
        self.assertIsNone(s.feed("SeaBIOS (synthetic)\r\nbooting...\r\n"))
        self.assertEqual(s.feed("synth login: "), "root\n")
        self.assertEqual(s.feed("Welcome\r\nsynth:~# "), SMOKE.INVENTORY + "\n")
        self.assertEqual(s.feed(INVENTORY_OUTPUT), "poweroff\n")
        self.assertTrue(s.boot_marker)
        self.assertEqual(s.inventory["arch"], "x86_64")
        self.assertEqual(s.inventory["pci"][0]["vendor"], "0x1234")
        self.assertEqual(s.inventory["acpi_tables"], ["DSDT", "FACP"])
        self.assertEqual(s.inventory["cpu"]["flags"], ["fpu", "sse2", "lm"])

    def test_echoed_command_never_ends_the_inventory(self):
        s = SMOKE.SerialSession()
        s.feed("login: ")
        s.feed("root\r\nsynth:~# ")
        self.assertNotIn(SMOKE.END, SMOKE.INVENTORY)
        self.assertNotIn(SMOKE.BEGIN, SMOKE.INVENTORY)
        self.assertIsNone(s.feed(SMOKE.INVENTORY + "\r\n"))
        self.assertEqual(s.state, "inventory_sent")

    def test_incomplete_inventory_is_none(self):
        self.assertIsNone(SMOKE.parse_inventory("no markers"))
        partial = INVENTORY_OUTPUT.replace("PCI 0000:00:00.0 0x1234 0x0001 0x060000\n", "")
        self.assertIsNone(SMOKE.parse_inventory(partial))

    def test_command_is_tcg_only_without_network_or_passthrough(self):
        cmd = SMOKE.qemu_command("qemu-system-x86_64", "/tmp/image.iso")
        self.assertEqual(cmd[cmd.index("-accel") + 1], "tcg")
        self.assertEqual(cmd[cmd.index("-nic") + 1], "none")
        self.assertIn("-snapshot", cmd)
        self.assertIn("-nodefaults", cmd)
        for forbidden in ("hvf", "kvm", "whpx", "-enable-kvm", "-device", "vfio-pci", "-bios", "-pflash"):
            self.assertNotIn(forbidden, cmd)


class FakeQemuTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.image = self.dir / "synthetic.iso"
        self.image.write_bytes(b"synthetic image, not bootable")

    def tearDown(self):
        self.tmp.cleanup()

    def run_mode(self, mode, timeout=20):
        log = self.dir / f"{mode}.log"
        result, code = SMOKE.run(fake_qemu(self.dir, mode), self.image, timeout, log)
        self.assertTrue(log.is_file(), "serial log must be kept on every outcome")
        return result, code, log

    def test_pass_path_and_manifest_validates(self):
        result, code, log = self.run_mode("pass")
        self.assertEqual((code, result["passed"], result["failure"]), (0, True, None))
        self.assertIn("synth login:", log.read_text())
        doc = SMOKE.manifest(result, fake_qemu(self.dir, "pass"), self.image,
                             {"file_name": "synthetic.iso", "url": None, "version": None})
        doc["guest"]["arch"] = "x86_64"
        self.assertEqual(list(Draft202012Validator(SCHEMA).iter_errors(doc)), [])
        self.assertFalse(doc["bc250_hardware"])
        self.assertIn("NOT BC-250", doc["label"])

    def test_timeout_fails_and_keeps_log(self):
        result, code, log = self.run_mode("hang", timeout=3)
        self.assertEqual((code, result["passed"], result["failure"]), (1, False, "timeout"))
        self.assertIn("synth login:", log.read_text())

    def test_stderr_burst_is_drained_and_retained_diagnostics_are_bounded(self):
        result, code, log = self.run_mode("stderr_burst", timeout=3)
        self.assertEqual((code, result["failure"]), (0, None))
        serial, diagnostics = log.read_text().split("\n--- qemu stderr ---\n")
        self.assertIn("synth login:", serial)
        retained, trailer = diagnostics.split("\n--- qemu stderr truncated ---\n")
        self.assertTrue(retained.startswith("early QEMU diagnostic\n"))
        self.assertEqual(len(retained.encode()), SMOKE.MAX_STDERR_BYTES)
        self.assertEqual(trailer, "")

    def test_early_exit_is_a_failure(self):
        result, code, _ = self.run_mode("silent_exit")
        self.assertEqual((code, result["passed"], result["failure"]), (1, False, "no_login_prompt"))

    def test_missing_inventory_end_times_out(self):
        result, code, _ = self.run_mode("no_inventory_end", timeout=3)
        self.assertEqual((code, result["passed"]), (1, False))
        self.assertIsNone(result["inventory"])

    def test_cli_refuses_wrong_image_hash(self):
        with self.assertRaises(SystemExit):
            SMOKE.main(["--image", str(self.image), "--image-sha256", "0" * 64,
                        "--qemu", fake_qemu(self.dir, "pass"), "--log", str(self.dir / "x.log")])


RESOURCE_DRIVER = """
import importlib.util, sys, tempfile, warnings
from pathlib import Path
root = Path(sys.argv[1])
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
smoke = load("qemu_smoke", root / "tools/qemu_smoke.py")
helpers = load("smoke_tests", root / "tests/test_qemu_smoke.py")
outcomes = {}
with tempfile.TemporaryDirectory() as tmp:
    image = Path(tmp) / "synthetic.iso"
    image.write_bytes(b"synthetic")
    for mode, timeout in (("pass", 20), ("hang", 3), ("silent_exit", 20), ("exit_after_prompt", 20),
                          ("no_inventory_end", 3)):
        result, code = smoke.run(helpers.fake_qemu(tmp, mode), image, timeout, Path(tmp) / (mode + ".log"))
        outcomes[mode] = (code, result["failure"])
print(outcomes)
"""


class ResourceTests(unittest.TestCase):
    """run() must close QEMU's pipes and reap it on every path; ResourceWarnings are errors here."""

    def test_no_resource_warnings_on_any_path(self):
        proc = subprocess.run([sys.executable, "-X", "dev", "-W", "error::ResourceWarning", "-c", RESOURCE_DRIVER,
                               str(ROOT)], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertNotIn("ResourceWarning", proc.stderr)
        self.assertNotIn("Exception ignored", proc.stderr)
        outcomes = ast.literal_eval(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(outcomes["pass"], (0, None))
        self.assertEqual(outcomes["hang"], (1, "timeout"))
        self.assertEqual(outcomes["silent_exit"], (1, "no_login_prompt"))
        self.assertEqual(outcomes["no_inventory_end"][0], 1)

    def test_exit_right_after_the_prompt_is_a_failure_not_an_exception(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "synthetic.iso"
            image.write_bytes(b"synthetic")
            for _ in range(5):  # the write can race the exit; neither order may raise
                result, code = SMOKE.run(fake_qemu(tmp, "exit_after_prompt"), image, 20, Path(tmp) / "x.log")
                self.assertEqual(code, 1)
                self.assertEqual(result["failure"], "inventory_incomplete")


class ArchivedManifestTests(unittest.TestCase):
    def test_archived_manifest_validates_and_is_labelled_generic(self):
        doc = json.loads(ARCHIVED.read_text(encoding="utf-8"))
        self.assertEqual(list(Draft202012Validator(SCHEMA).iter_errors(doc)), [])
        self.assertFalse(doc["bc250_hardware"])
        self.assertEqual(doc["qemu"]["accelerator"], "tcg")
        self.assertTrue(doc["run"]["passed"])
        self.assertLessEqual(doc["run"]["duration_seconds"], doc["run"]["timeout_seconds"])

    def test_schema_rejects_bc250_or_accelerated_claims(self):
        doc = json.loads(ARCHIVED.read_text(encoding="utf-8"))
        for path, value in ((("bc250_hardware",), True), (("qemu", "accelerator"), "hvf"),
                            (("label",), "BC-250 guest")):
            bad = json.loads(json.dumps(doc))
            target = bad
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            self.assertTrue(list(Draft202012Validator(SCHEMA).iter_errors(bad)), path)


def _live_inputs():
    qemu = shutil.which("qemu-system-x86_64")
    doc = json.loads(ARCHIVED.read_text(encoding="utf-8"))
    image = Path(os.environ.get("BC250_QEMU_IMAGE", ROOT / "firmware-dumps/virt" / doc["image"]["file_name"]))
    if not image.is_file():
        image = Path("/nonexistent")
    return qemu, image, doc


_QEMU, _IMAGE, _DOC = _live_inputs()


@unittest.skipUnless(_QEMU and _IMAGE.is_file(),
                     "QEMU or the verified guest image is not available (set BC250_QEMU_IMAGE); live boot skipped")
class LiveBootTests(unittest.TestCase):
    def test_live_tcg_boot_passes_within_timeout(self):
        sha = hashlib.sha256(_IMAGE.read_bytes()).hexdigest()
        if sha != _DOC["image"]["sha256"]:
            self.skipTest("local image does not match the archived SHA-256")
        with tempfile.TemporaryDirectory() as tmp:
            result, code = SMOKE.run(_QEMU, _IMAGE, _DOC["run"]["timeout_seconds"], Path(tmp) / "serial.log")
        self.assertEqual(code, 0, result["failure"])
        self.assertEqual({p["device"] for p in result["inventory"]["pci"]},
                         {p["device"] for p in _DOC["guest"]["pci"]})


if __name__ == "__main__":
    unittest.main()
