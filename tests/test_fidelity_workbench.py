"""VIRT-010: the workbench's bundled fidelity record and negative records stay identical to the research files."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP_DATA = ROOT / "apps/bc250-cloud/python/data/virt"


class BundledFidelityTests(unittest.TestCase):
    def test_gates_copy_is_byte_identical(self):
        self.assertEqual((APP_DATA / "fidelity-gates.json").read_bytes(),
                         (ROOT / "research/virt/fidelity-gates.json").read_bytes(),
                         "copy research/virt/fidelity-gates.json into the workbench")

    def test_every_negative_record_is_bundled_byte_identical(self):
        gates = json.loads((ROOT / "research/virt/fidelity-gates.json").read_text(encoding="utf-8"))
        expected = set()
        for neg in gates["negative_experiments"]:
            path = gates["artifacts"][neg["record"]]["path"]
            expected.add(Path(path).name)
            self.assertEqual((APP_DATA / "negative" / Path(path).name).read_bytes(), (ROOT / path).read_bytes(), path)
        self.assertEqual({p.name for p in (APP_DATA / "negative").glob("*.json")}, expected)


if __name__ == "__main__":
    unittest.main()
