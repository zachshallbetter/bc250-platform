"""Validated GenCAD source topology export, without claiming electrical safety."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gencad", ROOT / "tools/gencad.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

SCHEMA = json.loads((ROOT / "schemas/board-graph.schema.json").read_text(encoding="utf-8"))

FIXTURE = """$HEADER
GENCAD 1.4
$ENDHEADER
$BOARD
LINE 0 0 1 1
$ENDBOARD
$SHAPES
SHAPE DIP
PIN 1 P1 0 0 TOP
PIN 2 P2 1 1 TOP
$ENDSHAPES
$COMPONENTS
COMPONENT J4004
SHAPE DIP 0 0
LAYER TOP
DEVICE DIP
COMPONENT BIOS_A1
SHAPE DIP 2 0
LAYER TOP
DEVICE DIP
$ENDCOMPONENTS
$DEVICES
DEVICE DIP
PART TEST-FLASH-FAKE
$ENDDEVICES
$SIGNALS
SIGNAL SB_SPI_CLK
NODE J4004 1
NODE BIOS_A1 1
SIGNAL NC
NODE J4004 2
NODE BIOS_A1 2
$ENDSIGNALS
"""


class SourceGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Draft202012Validator.check_schema(SCHEMA)

    def fixture(self, text=FIXTURE):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "source.gcad"
        path.write_text(text, encoding="utf-8")
        return path

    def test_complete_graph_is_typed_and_not_physically_validated(self):
        report = tool.analyze(self.fixture(), include_graph=True)
        self.assertTrue(report["complete"], report["issues"])
        graph = report["graph"]
        self.assertEqual(list(Draft202012Validator(SCHEMA).iter_errors(graph)), [])
        self.assertFalse(graph["physical_electrical_validation"])
        self.assertEqual(graph["origin"], "external_source")
        self.assertEqual(len(graph["components"]), 2)
        self.assertEqual(graph["source_sha256"], report["source"]["sha256"])
        self.assertEqual(len(graph["signals"]), 2)
        self.assertEqual(next(x for x in graph["signals"] if x["name"] == "SB_SPI_CLK")["nodes"],
                         [{"component": "J4004", "pin": "1"}, {"component": "BIOS_A1", "pin": "1"}])

    def test_nc_is_not_assumed_a_common_copper_connection(self):
        graph = tool.analyze(self.fixture(), include_graph=True)["graph"]
        nc = next(x for x in graph["signals"] if x["name"] == "NC")
        self.assertTrue(nc["is_no_connect_group"])

    def test_invalid_graph_export_fails_closed(self):
        broken = FIXTURE.replace("NODE J4004 1", "NODE J4004 999")
        self.assertFalse(tool.analyze(self.fixture(broken))["complete"])
        with self.assertRaises(ValueError):
            tool.analyze(self.fixture(broken), include_graph=True)

    def test_partial_signal_export_fails_closed(self):
        incomplete = FIXTURE.split("$SIGNALS")[0] + "$SIGNALS\nSIGNAL NET\n"
        with self.assertRaises(ValueError):
            tool.analyze(self.fixture(incomplete), include_graph=True)


if __name__ == "__main__":
    unittest.main()
