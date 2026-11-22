"""Compare Python and Rust synthetic traces when Cargo is installed.

The test skips on hosts without Rust; CI's Rust job executes it with Cargo.
It does not compare physical BC-250 behavior or prove electrical timing.
"""
import importlib.util
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("sim_experiment", ROOT / "tools/sim_experiment.py")
PY_SIM = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PY_SIM)


@unittest.skipUnless(shutil.which("cargo"), "Rust toolchain unavailable on this host")
class RustPythonParityTests(unittest.TestCase):
    def test_synthetic_traces_match(self):
        for scenario, fixture in (
            ("nominal_boot", "nominal-boot.json"),
            ("fan_tach_loss", "fan-tach-loss.json"),
            ("power_good_timeout", "power-good-timeout.json"),
        ):
            with self.subTest(scenario=scenario):
                manifest = json.loads((ROOT / "experiments/examples" / fixture).read_text())
                expected = PY_SIM.run_simulation(manifest)["events"]
                run = subprocess.run(
                    ["cargo", "run", "--quiet", "-p", "bc250ctl", "--", "simulate", scenario],
                    cwd=ROOT, capture_output=True, text=True, check=False, timeout=90,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                lines = run.stdout.splitlines()
                self.assertEqual(lines[0], "MODEL_ONLY synthetic_model unverified L0")
                actual = []
                for line in lines:
                    if not line.startswith("tick="):
                        continue
                    tick, subsystem, name = line.split(" ", 2)
                    actual.append({"tick": int(tick.split("=")[1]),
                                   "subsystem": subsystem, "event": name})
                self.assertEqual(actual, expected)

    def test_headless_scene_is_replayable(self):
        a = subprocess.run(
            ["cargo", "run", "--quiet", "-p", "bc250ctl", "--", "scene-replay"],
            cwd=ROOT, capture_output=True, text=True, check=False, timeout=90,
        )
        self.assertEqual(a.returncode, 0, a.stderr)
        self.assertIn("MODEL_ONLY scene action replay", a.stdout)
        self.assertIn("component=home.media", a.stdout)
        self.assertEqual(len([line for line in a.stdout.splitlines() if line.startswith("seq=")]), 4)


if __name__ == "__main__":
    unittest.main()
