"""tools/board-setup: offline checks for the owner setup scripts.

Runs without a board. The fan curve's PWM table and step-down rule are tested by sourcing
the script; bc250-gpu-cap runs against a fake sysfs tree in dry-run mode, so no write
reaches real hardware. Board behaviour (driver load, SMU response) is out of scope here.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "tools" / "board-setup"
BASH = shutil.which("bash")
SCRIPTS = ["bc250-fancurve", "bc250-gpu-cap", "install.sh"]

# Same layout as the kernel's cyan_skillfish_print_clk_levels output for pp_od_clk_voltage.
OD_TABLE = """OD_SCLK:
0: 1500Mhz *
OD_VDDC:
0: 831mV *
OD_RANGE:
SCLK:    1000Mhz       2000Mhz
VDDC:     700mV        1129mV
"""


def run_bash(script, env=None):
    return subprocess.run([BASH, "-c", script], capture_output=True, text=True, env=env, timeout=30)


@unittest.skipUnless(BASH, "bash not installed")
class SyntaxTest(unittest.TestCase):
    def test_scripts_parse(self):
        for name in SCRIPTS:
            with self.subTest(name=name):
                r = subprocess.run([BASH, "-n", str(SETUP / name)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck not installed")
    def test_shellcheck_clean(self):
        r = subprocess.run(["shellcheck", "-s", "bash", *(str(SETUP / n) for n in SCRIPTS)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)


@unittest.skipUnless(BASH, "bash not installed")
class FanCurveTest(unittest.TestCase):
    def call(self, expr):
        r = run_bash(f'source "{SETUP / "bc250-fancurve"}"; {expr}')
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.split()

    def test_sourcing_does_not_start_the_loop(self):
        self.assertEqual(self.call("echo sourced"), ["sourced"])

    def test_curve_points(self):
        temps = [30, 85, 86, 88, 90, 95, 96, 97, 98, 99, 100, 120]
        got = self.call("; ".join(f"pwm_for {t}" for t in temps))
        self.assertEqual([int(x) for x in got], [84, 84, 86, 91, 91, 91, 135, 180, 217, 255, 255, 255])

    def test_curve_never_decreases(self):
        got = [int(x) for x in self.call("for t in $(seq 0 110); do pwm_for $t; done")]
        self.assertEqual(got, sorted(got))

    def test_rises_at_once_and_falls_by_five(self):
        got = self.call("next_pwm 84 255; next_pwm 255 84; next_pwm 88 84; next_pwm 91 91")
        self.assertEqual([int(x) for x in got], [255, 250, 84, 91])


@unittest.skipUnless(BASH, "bash not installed")
class GpuCapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sysfs = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def card(self, n, vendor="0x1002", device="0x13fe", od=True):
        d = self.sysfs / "class" / "drm" / f"card{n}" / "device"
        d.mkdir(parents=True)
        (d / "vendor").write_text(vendor + "\n")
        (d / "device").write_text(device + "\n")
        if od:
            (d / "pp_od_clk_voltage").write_text(OD_TABLE)
        return d

    def run_cap(self, action, **env):
        full = {"PATH": "/usr/bin:/bin", "BC250_SYSFS": str(self.sysfs),
                "BC250_GPU_CAP_DRY_RUN": "1", "GPU_CAP_WAIT_S": "0", **env}
        return subprocess.run([BASH, str(SETUP / "bc250-gpu-cap"), action],
                              capture_output=True, text=True, env=full, timeout=30)

    def test_apply_writes_setting_then_commit(self):
        d = self.card(0)
        r = self.run_cap("apply", GPU_CAP_MHZ="1200", GPU_CAP_MV="825")
        self.assertEqual(r.returncode, 0, r.stderr)
        od = d / "pp_od_clk_voltage"
        self.assertEqual(r.stdout.splitlines()[:2], [f"write {od}: vc 0 1200 825", f"write {od}: c"])

    def test_defaults_are_1200_mhz_825_mv(self):
        self.card(0)
        r = self.run_cap("apply")
        self.assertIn("vc 0 1200 825", r.stdout)

    def test_restore_resets_then_commits(self):
        d = self.card(0)
        r = self.run_cap("restore")
        self.assertEqual(r.returncode, 0, r.stderr)
        od = d / "pp_od_clk_voltage"
        self.assertEqual(r.stdout.splitlines()[:2], [f"write {od}: r", f"write {od}: c"])

    def test_skips_other_gpus(self):
        self.card(0, device="0x73bf")
        d = self.card(1)
        r = self.run_cap("apply")
        self.assertIn(str(d / "pp_od_clk_voltage"), r.stdout)
        self.assertNotIn("card0", r.stdout)

    def test_refuses_out_of_range_and_high_voltage(self):
        self.card(0)
        cases = [{"GPU_CAP_MHZ": "900"}, {"GPU_CAP_MHZ": "2100"}, {"GPU_CAP_MV": "650"},
                 {"GPU_CAP_MV": "1200"}, {"GPU_CAP_MV": "901"}, {"GPU_CAP_MHZ": "12OO"}]
        for env in cases:
            with self.subTest(**env):
                r = self.run_cap("apply", **env)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertNotIn("write", r.stdout)

    def test_missing_overdrive_table_fails_with_guidance(self):
        self.card(0, od=False)
        r = self.run_cap("apply")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ppfeaturemask", r.stderr)
        self.assertNotIn("write", r.stdout)

    def test_restore_without_table_is_a_no_op(self):
        self.card(0, od=False)
        r = self.run_cap("restore")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("write", r.stdout)

    def test_unknown_action_is_usage_error(self):
        self.assertEqual(self.run_cap("raise").returncode, 2)


if __name__ == "__main__":
    unittest.main()
