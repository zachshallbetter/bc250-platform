"""Synthetic fixture tests, no third-party board design included."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gencad", ROOT / "tools/gencad.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class GenCADTests(unittest.TestCase):
    def test_complete_fixture(self):
        result = module.analyze(ROOT / "fixtures/minimal.gcad")
        self.assertTrue(result["complete"], result["issues"])
        self.assertEqual(result["counts"]["components"], 1)
        self.assertEqual(result["counts"]["signals"], 1)
        self.assertEqual(result["counts"]["nodes"], 1)

    def test_incomplete_export_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "truncated.gcad"
            path.write_text("$DEVICES\nDEVICE PART\nPART incomplete")
            result = module.analyze(path)
            self.assertFalse(result["complete"])
            self.assertEqual(result["counts"]["signals"], 0)
            self.assertTrue(any(x.startswith("Missing ") and "$SIGNALS" in x for x in result["issues"]))
            self.assertTrue(any("EOF inside" in x for x in result["issues"]))

    def test_hash_and_connector_shape(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.gcad"
            path.write_text("$COMPONENTS\nCOMPONENT J4004\nSHAPE SPI 0 0\nLAYER TOP\n$ENDCOMPONENTS\n$SHAPES\nSHAPE SPI\nPIN 1 P1 0 0 TOP\n$ENDSHAPES\n$SIGNALS\n$ENDSIGNALS\n$END")
            result = module.analyze(path)
            self.assertEqual(result["highlights"][0]["pads_in_shape"], 1)
            self.assertEqual(len(result["source"]["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
