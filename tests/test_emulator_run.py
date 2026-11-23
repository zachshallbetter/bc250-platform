"""VIRT-009: the emulator-run report schema, its separation from MODEL_ONLY evidence, and the CLI import."""
import copy
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
FAKE_QEMU = ROOT / "apps/bc250-cloud/python/fixtures/qemu/fake_qemu.py"
_spec = importlib.util.spec_from_file_location("bc250_qemu_run_report", ROOT / "tools/qemu_run_report.py")
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)
LAB = CLI.LAB


def schema(name):
    return Draft202012Validator(json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8")))


class CliRunTests(unittest.TestCase):
    """Runs the CLI end to end against the fake QEMU test double."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.image = self.dir / "guest.iso"
        self.image.write_bytes(b"fake guest image")
        sha = hashlib.sha256(self.image.read_bytes()).hexdigest()
        for patcher in (mock.patch.object(LAB, "pinned_image_sha256", lambda *a: sha),
                        mock.patch.dict(os.environ, {"FAKE_QEMU_MODE": "ok"})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def cli(self, experiment="alpine_boot", out="report.json", image=None):
        out = self.dir / out
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            code = CLI.main(["--experiment", experiment, "--image", str(image or self.image),
                             "--qemu", str(FAKE_QEMU), "--out", str(out)])
        report = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
        return code, report, err.getvalue()

    def test_passing_boot_writes_a_valid_report(self):
        code, report, _ = self.cli()
        self.assertEqual(code, 0)
        self.assertEqual(list(schema("emulator-run.schema.json").iter_errors(report)), [])
        self.assertEqual((report["backend"], report["report_kind"]), ("QEMU_guest", "emulator_run"))
        self.assertEqual(report["classification"], LAB.EVIDENCE)
        self.assertIs(report["bc250_hardware"], False)
        self.assertEqual(report["run"]["state"], "passed")
        self.assertEqual(report["inventory"]["kernel"], "6.0.0-fake")
        self.assertIsNone(report["edu_trace"])
        self.assertTrue(all(s["reached"] for s in report["stages"]))
        self.assertEqual(report["run"]["command"][report["run"]["command"].index("-cdrom") + 1], "<image>")
        self.assertNotIn(str(self.dir), json.dumps(report["run"]))
        self.assertRegex(report["source_revision"] or "", r"^[0-9a-f]{40}(-dirty)?$")

    def test_failed_runs_are_written_never_substituted(self):
        for mode, failure in (("exit3", "qemu_exit_3"), ("hang", "timeout")):
            with self.subTest(mode=mode), mock.patch.dict(os.environ, {"FAKE_QEMU_MODE": mode}), \
                    mock.patch.object(LAB, "RUN_TIMEOUT_SECONDS", 3):
                code, report, _ = self.cli(out=f"{mode}.json")
                self.assertEqual(code, 1)
                self.assertEqual(list(schema("emulator-run.schema.json").iter_errors(report)), [])
                self.assertEqual(report["run"]["state"], "failed")
                self.assertIn(failure, report["run"]["failures"])

    def test_edu_trace_report_carries_bus_trace_diagnostics(self):
        def fake_build(ops, out_dir):
            (Path(out_dir) / "eduprobe").write_bytes(b"\x7fELF")
            return "0" * 64

        real = LAB.QemuLab

        def lab_with_fake_probe(env, **kwargs):
            lab = real(env, **kwargs)
            if lab.spike is None:
                self.skipTest("tools/pci_spike.py not present")
            lab.experiment_blocks.pop("edu_device_trace", None)
            lab.spike.build_probe = fake_build
            return lab

        with mock.patch.object(LAB, "QemuLab", lab_with_fake_probe):
            code, report, _ = self.cli("edu_device_trace")
        self.assertEqual(code, 1)
        self.assertEqual(list(schema("emulator-run.schema.json").iter_errors(report)), [])
        edu = report["edu_trace"]
        self.assertEqual(edu["enumeration"]["device"], "0x11e8")
        self.assertEqual(edu["operations_ok"], 0)
        self.assertGreater(edu["operations_total"], 0)
        self.assertTrue(edu["rejected_requests_refused"])
        self.assertIn("DEVICE_MISSING", edu["bus_trace"]["diagnostic_codes"])
        self.assertFalse(edu["bus_trace"]["matches_pinned"])

    def test_blocked_lab_writes_nothing(self):
        other = self.dir / "other.iso"
        other.write_bytes(b"not the pinned image")
        code, report, err = self.cli(image=other)
        self.assertEqual(code, 2)
        self.assertIsNone(report)
        self.assertIn("does not match", err)

    def test_existing_report_is_never_overwritten(self):
        (self.dir / "report.json").write_text("keep")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.cli()
        self.assertEqual((self.dir / "report.json").read_text(), "keep")


class SchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.valid = {
            "schema_version": "0.1", "report_kind": "emulator_run", "backend": "QEMU_guest", "label": LAB.LABEL,
            "classification": dict(LAB.EVIDENCE), "bc250_hardware": False, "physical_board_connected": False,
            "replay_deterministic": False,
            "experiment": {"name": "alpine_boot", "title": "Boot generic Linux guest", "issue": "VIRT-001"},
            "source_revision": "a" * 40,
            "engine": {"name": "qemu-system-x86_64", "version": "QEMU 11.1.3", "accelerator": "tcg", "machine": "q35",
                       "network": "none", "snapshot": True, "timeout_seconds": 180},
            "image": {"file_name": "alpine.iso", "sha256": "b" * 64,
                      "pinned_by": "research/virt/qemu-baseline/generic-qemu-manifest.json"},
            "run": {"state": "passed", "passed": True, "failures": [], "duration_seconds": 12.9,
                    "timeout_seconds": 180, "qemu_exit_code": 0, "command": ["qemu-system-x86_64"]},
            "stages": [{"id": "powered_off", "label": "off", "reached": True, "basis": "exit 0"}],
            "console": {"sha256": "c" * 64, "total_bytes": 10, "truncated": False,
                        "source": "generic QEMU guest serial output (real emulator output, not synthetic)"},
            "inventory": {}, "edu_trace": None, "limitations": ["generic guest"],
        }

    def errors(self, doc, name="emulator-run.schema.json"):
        return list(schema(name).iter_errors(doc))

    def test_schema_is_valid_and_accepts_a_minimal_report(self):
        Draft202012Validator.check_schema(json.loads((ROOT / "schemas/emulator-run.schema.json").read_text()))
        self.assertEqual(self.errors(self.valid), [])

    def test_overclaims_and_inconsistencies_are_rejected(self):
        cases = {
            "verification": lambda d: d["classification"].update(verification="reproduced"),
            "origin": lambda d: d["classification"].update(origin="physical_observation"),
            "hardware": lambda d: d.update(bc250_hardware=True),
            "board": lambda d: d.update(physical_board_connected=True),
            "deterministic": lambda d: d.update(replay_deterministic=True),
            "backend": lambda d: d.update(backend="BC250_board"),
            "model_only_grade": lambda d: d.update(evidence_grade="MODEL_ONLY"),
            "accelerator": lambda d: d["engine"].update(accelerator="hvf"),
            "network": lambda d: d["engine"].update(network="user"),
            "experiment": lambda d: d["experiment"].update(name="arbitrary_command"),
            "passed_with_failures": lambda d: d["run"].update(failures=["x"]),
            "failed_marked_passed": lambda d: d["run"].update(state="failed", failures=["x"]),
            "failed_without_reason": lambda d: d["run"].update(state="failed", passed=False),
            "boot_with_edu_trace": lambda d: d.update(edu_trace={}),
            "edu_without_trace": lambda d: d["experiment"].update(name="edu_device_trace"),
            "revision": lambda d: d.update(source_revision="main"),
            "no_limitations": lambda d: d.update(limitations=[]),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                doc = copy.deepcopy(self.valid)
                mutate(doc)
                self.assertTrue(self.errors(doc), name)

    def test_kept_separate_from_the_model_only_envelope(self):
        self.assertTrue(self.errors(self.valid, "evidence.schema.json"))
        envelope = json.loads((ROOT / "schemas/evidence.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(envelope["properties"]["evidence_grade"], {"const": "MODEL_ONLY"})
        self.assertEqual(envelope["properties"]["classification"]["properties"]["origin"], {"const": "synthetic_model"})
        self.assertEqual(self.errors(self.valid["classification"], "evidence-classification.schema.json"), [])


if __name__ == "__main__":
    unittest.main()
