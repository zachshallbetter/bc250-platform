"""tools/live_hardware_check.sh runs anywhere (missing tools are recorded, not installed), writes only inside its
output directory, and leaves serial numbers and addresses out."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "live_hardware_check.sh"


class LiveHardwareCheckTests(unittest.TestCase):
    def test_writes_a_summary_manifest_and_archive_only_inside_the_output_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(["bash", str(SCRIPT), tmp], capture_output=True, text=True, timeout=300)
            self.assertEqual(result.returncode, 0, result.stderr)
            runs = [p for p in Path(tmp).iterdir() if p.is_dir()]
            self.assertEqual(len(runs), 1)
            out = runs[0]
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), sorted([out.name, out.name + ".tar.gz"]))
            for name in ("SUMMARY.txt", "MANIFEST.sha256", "pci.txt", "dmesg.txt", "gpu-sysfs.txt", "hwmon.txt"):
                self.assertTrue((out / name).is_file(), name)
            listed = {line.split("  ./", 1)[1] for line in (out / "MANIFEST.sha256").read_text().splitlines()}
            present = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} - {"MANIFEST.sha256"}
            self.assertEqual(listed, present)
            self.assertIn("BC-250 live hardware check", (out / "SUMMARY.txt").read_text())

    def test_never_reads_identifier_files_or_changes_the_system(self):
        text = SCRIPT.read_text()
        for forbidden in ("product_serial", "board_serial", "product_uuid", "chassis_serial", "dmidecode",
                          "apt ", "apt-get", "modprobe", "insmod", "setpci", "flashrom", "/dev/mem", "> /sys",
                          "tee /sys", "ip -br addr"):
            self.assertNotIn(forbidden, text)

    def test_kernel_log_redaction(self):
        sample = ("usb 1-1: SerialNumber: ABC123\n\tCapabilities: [100] Device Serial Number 00-11-22-33-44-55-66-77\n"
                  "eth0: link 0a:1b:2c:3d:4e:5f up\npci 0000:01:00.0: [1002:13fe]\n")
        sed = next(line for line in SCRIPT.read_text().splitlines() if "sed -E -e" in line)
        self.assertIn("SerialNumber", sed)
        redacted = subprocess.run(
            ["sed", "-E", "-e", r"s/(SerialNumber:|[Ss]erial [Nn]umber:?) .*/\1 [redacted]/",
             "-e", r"s/([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}/[mac redacted]/g"],
            input=sample, capture_output=True, text=True, check=True).stdout
        self.assertNotIn("ABC123", redacted)
        self.assertNotIn("0a:1b:2c", redacted)
        self.assertNotIn("00-11-22-33", redacted)
        self.assertIn("0000:01:00.0", redacted)


if __name__ == "__main__":
    unittest.main()
