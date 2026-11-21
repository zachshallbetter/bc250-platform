import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ScaffoldTests(unittest.TestCase):
    def test_issue_ids_unique(self):
        issues = json.loads((ROOT / "backlog/issues.json").read_text())
        ids = [item["id"] for item in issues]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 86)

    def test_manifest_fields(self):
        schema = json.loads((ROOT / "schemas/experiment.schema.json").read_text())
        example = json.loads((ROOT / "experiments/examples/read-only-inventory.json").read_text())
        self.assertTrue(set(schema["required"]).issubset(example))
        self.assertEqual(example["permission_level"], 0)

if __name__ == "__main__":
    unittest.main()
