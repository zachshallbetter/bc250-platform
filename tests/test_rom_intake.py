"""Run the intake CLI against original synthetic data."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / "tools/rom_intake.py"


class RomIntakeTests(unittest.TestCase):
    def run_intake(self, path, *options):
        return subprocess.run(
            [sys.executable, str(TOOL), str(path), "--kind", "boot-rom", *options],
            capture_output=True, text=True, check=False,
        )

    def test_measures_file_without_a_reference_or_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.bin"
            data = b"original synthetic ROM fixture"
            path.write_bytes(data)
            result = self.run_intake(path)

            self.assertEqual(result.returncode, 0, result.stderr)
            record = json.loads(result.stdout)
            self.assertEqual(record["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(record["byte_length"], len(data))
            self.assertIsNone(record["sha256_match"])
            self.assertIn("source", record["missing_provenance"])
            self.assertIn("scope", record["missing_provenance"])
            self.assertNotIn(str(path), result.stdout)
            self.assertNotIn(data.decode(), result.stdout)

    def test_checks_matching_and_different_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.bin"
            data = b"synthetic"
            path.write_bytes(data)
            result = self.run_intake(
                path, "--expected-byte-length", str(len(data)),
                "--expected-sha256", hashlib.sha256(data).hexdigest().upper(),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)["sha256_match"])
            self.assertTrue(json.loads(result.stdout)["byte_length_match"])

            result = self.run_intake(path, "--expected-byte-length", "2", "--expected-sha256", "0" * 64)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(json.loads(result.stdout)["sha256_match"])
            self.assertFalse(json.loads(result.stdout)["byte_length_match"])

    def test_rejects_empty_or_missing_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.bin"
            for exists in (False, True):
                with self.subTest(exists=exists):
                    if exists:
                        path.touch()
                    result = self.run_intake(path)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
