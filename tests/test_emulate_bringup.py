"""emulate_bringup.py injections reach the code under test, using a synthetic ARM program (no firmware)."""
import contextlib
import hashlib
import importlib.util
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "experiments/psp-local-axi-probe/emulate_bringup.py"

# Reads 0x03200420, then writes it to unmapped 0x05000000 if it equals 5, otherwise to unmapped 0x06000000;
# the first out-of-model access (the checkpoint) shows which value the program saw.
PROGRAM = (0xE3001420, 0xE3401320,  # movw/movt r1, #0x03200420
           0xE5912000,              # ldr r2, [r1]
           0xE3520005,              # cmp r2, #5
           0x0A000002,              # beq taken
           0xE3003000, 0xE3403600,  # movw/movt r3, #0x06000000
           0xE5832000,              # str r2, [r3]
           0xE3003000, 0xE3403500,  # taken: movw/movt r3, #0x05000000
           0xE5832000)              # str r2, [r3]


@unittest.skipUnless(importlib.util.find_spec("unicorn"), "unicorn is not installed")
class InjectionTests(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("emulate_bringup", HARNESS)
        self.harness = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.harness)
        rom = struct.pack(f"<{len(PROGRAM)}I", *PROGRAM).ljust(self.harness.ROM_LEN, b"\0")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rom = Path(tmp.name) / "synthetic.bin"
        self.rom.write_bytes(rom)
        patcher = mock.patch.object(self.harness, "EXPECT_SHA", hashlib.sha256(rom).hexdigest())
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_harness(self, injections=""):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.harness.main(str(self.rom), injections)
        return code, out.getvalue()

    def test_built_in_counter_applies_without_an_injection(self):
        code, out = self.run_harness()
        self.assertEqual(code, 0)
        self.assertIn("addr=0x06000000", out)

    def test_injection_overrides_the_built_in_counter(self):
        code, out = self.run_harness("0x03200420=0x5")
        self.assertEqual(code, 0)
        self.assertIn("addr=0x05000000", out)
        self.assertIn("injections read: ['0x3200420']", out)
        self.assertNotIn("never read", out)

    def test_unread_injection_is_reported(self):
        _, out = self.run_harness("0x03200420=0x5,0x03123450=0x1")
        self.assertIn("WARNING injections never read by the ROM: ['0x3123450']", out)

    def test_malformed_or_unmodeled_injections_are_rejected_before_execution(self):
        for arg in ("0x03200420", "0x03200420=zz", "0x05000000=0x1"):
            with self.subTest(arg), contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as stop:
                self.run_harness(arg)
            self.assertEqual(stop.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
