import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ScaffoldTests(unittest.TestCase):
    def test_issue_ids_unique_and_workstream_consistent(self):
        issues = json.loads((ROOT / "backlog/issues.json").read_text())
        ids = [item["id"] for item in issues]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 143)
        self.assertEqual(len([item for item in issues if item["workstream"] == "CONSOLE"]), 15)
        self.assertEqual(len([item for item in issues if item["workstream"] == "CAP"]), 15)
        self.assertEqual(len([item for item in issues if item["workstream"] == "SDK"]), 14)
        self.assertEqual(len([item for item in issues if item["workstream"] == "MEDIA2"]), 13)
        self.assertEqual(len(set(item["workstream"] for item in issues)), 12)
        self.assertTrue(all(item["id"].startswith(item["workstream"] + "-") for item in issues))
        self.assertTrue(all(item["priority"] in ("P0", "P1", "P2", "P3") for item in issues))
        for item in issues:
            for dependency in item.get("depends_on", []):
                self.assertIn(dependency, ids, f"Missing dependency for {item['id']}: {dependency}")

    def test_manifest_fields(self):
        schema = json.loads((ROOT / "schemas/experiment.schema.json").read_text())
        example = json.loads((ROOT / "experiments/examples/read-only-inventory.json").read_text())
        self.assertTrue(set(schema["required"]).issubset(example))
        self.assertEqual(example["permission_level"], 0)

if __name__ == "__main__":
    unittest.main()
