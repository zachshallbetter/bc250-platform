import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ScaffoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.issues = json.loads((ROOT / "backlog/issues.json").read_text())
        cls.ids = {item["id"] for item in cls.issues}
        cls.by_id = {item["id"]: item for item in cls.issues}

    def test_issue_ids_and_workstreams(self):
        issues = self.issues
        ids = [item["id"] for item in issues]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 155)
        for name, size in {"CONSOLE": 15, "CAP": 15, "SDK": 14, "MEDIA2": 13}.items():
            self.assertGreaterEqual(sum(i["workstream"] == name for i in issues), size)
        self.assertEqual(len({i["workstream"] for i in issues}), 13)  # 12 original + VIRT
        self.assertTrue(all(i["id"].startswith(i["workstream"] + "-") for i in issues))
        self.assertTrue(all(i["priority"] in ("P0", "P1", "P2", "P3") for i in issues))

    def test_dependencies_complete_and_acyclic(self):
        graph = {i["id"]: i["depends_on"] for i in self.issues}
        for ident, deps in graph.items():
            self.assertEqual(len(deps), len(set(deps)), ident)
            self.assertNotIn(ident, deps)
            for dep in deps:
                self.assertIn(dep, graph, f"Missing dependency for {ident}: {dep}")

        visited, visiting = set(), set()
        def walk(node):
            if node in visiting:
                raise AssertionError(f"Circular dependency at {node}")
            if node in visited:
                return
            visiting.add(node)
            for dep in graph[node]:
                walk(dep)
            visiting.remove(node)
            visited.add(node)
        for node in graph:
            walk(node)

    def test_evidence_and_execution_metadata(self):
        risks = {"L0", "L1", "L2", "L3"}
        stages = {"prehardware", "commission", "recover", "integrate", "research", "release"}
        for item in self.issues:
            self.assertIn(item["risk_level"], risks, item["id"])
            self.assertIn(item["execution_stage"], stages, item["id"])
            self.assertTrue(item["safety_gate"], item["id"])
            self.assertTrue(item["acceptance"], item["id"])
            self.assertTrue(item["definition_of_done"], item["id"])
            self.assertIn(item["outcome_type"], {"research-finding", "implementation", "validation"}, item["id"])

    def test_critical_prehardware_gates(self):
        self.assertEqual(self.by_id["CAP-001"]["depends_on"], ["LAB-003"])
        self.assertEqual(self.by_id["PWR-001"]["execution_stage"], "commission")
        self.assertEqual(self.by_id["CONSOLE-002"]["execution_stage"], "prehardware")
        self.assertFalse(self.by_id["CONSOLE-002"]["depends_on"])
        self.assertEqual(self.by_id["SDK-001"]["depends_on"], ["PLAT-006"])
        self.assertEqual(self.by_id["MEDIA2-001"]["depends_on"], [])
        self.assertIn("LAB-006", self.by_id["MEDIA-003"]["depends_on"])
        self.assertIn("PLAT-004", self.by_id["GPU-005"]["depends_on"])

    def test_manifest_fields(self):
        schema = json.loads((ROOT / "schemas/experiment.schema.json").read_text())
        example = json.loads((ROOT / "experiments/examples/read-only-inventory.json").read_text())
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(schema)
        self.assertFalse(list(Draft202012Validator(schema).iter_errors(example)))
        self.assertEqual(example["permission_level"], 0)

if __name__ == "__main__":
    unittest.main()
