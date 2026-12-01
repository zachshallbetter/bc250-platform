"""tools/acpi_fix_ssdt.py: repoint an AMD C-state SSDT onto DSDT-declared processor objects.

Uses a small hand-written synthetic SSDT (no BIOS-derived bytes). Verifies the processor-object
renames, the External object-type change, the OEM-revision bump, that the _CST/_CSD bodies are
preserved, and the no-match error path.
"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import acpi_fix_ssdt

# Synthetic two-processor C-state SSDT; the _CST bodies differ per scope so the test also
# proves bodies are carried through untouched. Hand-written, not from any BIOS image.
SRC = """\
DefinitionBlock ("", "SSDT", 1, "AMD", "AMD CPU", 0x00000001)
{
    External (_PR_.C000, DeviceObj)
    External (_PR_.C001, DeviceObj)

    Scope (\\_PR.C000)
    {
        Name (_CST, Package (0x02)
        {
            0x01,
            Package (0x04)
            {
                Buffer (0x01) { 0x00 },
                0x01,
                0x0001,
                0x00000000
            }
        })
    }

    Scope (\\_PR.C001)
    {
        Name (_CST, Package (0x02)
        {
            0x01,
            Package (0x04)
            {
                Buffer (0x01) { 0x11 },
                0x02,
                0x0190,
                0x00000000
            }
        })
    }
}
"""


class TransformTests(unittest.TestCase):
    def setUp(self):
        self.out, self.renames = acpi_fix_ssdt.transform(SRC, "C", "P", bump_rev=True)

    def test_rename_count(self):
        # 2 externals + 2 scopes
        self.assertEqual(self.renames, 4)

    def test_externals_retyped_and_renamed(self):
        self.assertIn("External (\\_PR.P000, ProcessorObj)", self.out)
        self.assertIn("External (\\_PR.P001, ProcessorObj)", self.out)
        self.assertNotIn("DeviceObj", self.out)

    def test_scopes_renamed(self):
        self.assertIn("Scope (\\_PR.P000)", self.out)
        self.assertIn("Scope (\\_PR.P001)", self.out)

    def test_no_source_names_left(self):
        self.assertNotIn("C000", self.out)
        self.assertNotIn("C001", self.out)

    def test_oem_revision_bumped(self):
        self.assertIn('0x00000002', self.out)
        self.assertNotIn('"AMD CPU", 0x00000001', self.out)

    def test_cst_bodies_preserved(self):
        # Each scope's distinct _CST payload must survive verbatim.
        self.assertIn("Buffer (0x01) { 0x00 }", self.out)
        self.assertIn("Buffer (0x01) { 0x11 }", self.out)
        self.assertIn("0x0190", self.out)

    def test_body_lines_unchanged_except_names(self):
        # Every line that is not an External/Scope processor-object line is identical.
        src_body = [l for l in SRC.splitlines()
                    if "_PR" not in l or ("External" not in l and "Scope" not in l)]
        out_body = [l for l in self.out.splitlines()
                    if "_PR" not in l or ("External" not in l and "Scope" not in l)]
        # Drop the DefinitionBlock line (revision changed) from both.
        src_body = [l for l in src_body if "DefinitionBlock" not in l]
        out_body = [l for l in out_body if "DefinitionBlock" not in l]
        self.assertEqual(src_body, out_body)


class NoMatchTests(unittest.TestCase):
    def test_transform_returns_zero_on_no_match(self):
        _, renames = acpi_fix_ssdt.transform("DefinitionBlock stuff\n{\n}\n", "C", "P", True)
        self.assertEqual(renames, 0)

    def test_main_exits_2_on_no_match(self):
        with tempfile.NamedTemporaryFile("w", suffix=".dsl", delete=False) as fh:
            fh.write("nothing here\n")
            path = fh.name
        self.assertEqual(acpi_fix_ssdt.main([path]), 2)

    def test_main_exits_2_on_missing_file(self):
        self.assertEqual(acpi_fix_ssdt.main(["/nonexistent/x.dsl"]), 2)


if __name__ == "__main__":
    unittest.main()
