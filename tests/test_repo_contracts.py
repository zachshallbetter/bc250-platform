"""Repository architecture, source, acceptance and safety contract checks."""
import json
import re
import subprocess
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


class RepoContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backlog = json.loads((ROOT / "backlog/issues.json").read_text(encoding="utf-8"))

    def test_acceptance_and_dependencies(self):
        tasks = self.backlog
        by = {task["id"]: task for task in tasks}
        self.assertEqual(len(by), len(tasks))
        self.assertGreaterEqual(len(tasks), 155)
        visited, visiting = set(), set()

        def walk(task_id):
            self.assertNotIn(task_id, visiting, "Dependency cycle: " + task_id)
            if task_id in visited:
                return
            visiting.add(task_id)
            task = by[task_id]
            self.assertGreaterEqual(len(task["acceptance"]), 3)
            self.assertFalse(any(
                item.startswith("Produce a reproducible") for item in task["acceptance"]
            ), task_id)
            if task["execution_stage"] == "prehardware":
                for dependency in task["depends_on"]:
                    self.assertEqual(by[dependency]["execution_stage"], "prehardware")
            for dependency in task["depends_on"]:
                self.assertIn(dependency, by)
                walk(dependency)
            visiting.remove(task_id)
            visited.add(task_id)

        for task_id in by:
            walk(task_id)

    def test_complete_gencad_status_is_consistent(self):
        simulation = (ROOT / "docs/SIMULATION.md").read_text(encoding="utf-8")
        overview = (ROOT / "docs/OVERVIEW.md").read_text(encoding="utf-8")
        self.assertIn("1,446", simulation)
        self.assertIn("1,446", overview)
        self.assertNotIn("Net continuity absent from uploaded export", simulation)
        self.assertNotIn("acquire the complete", overview)

    def test_evidence_schema_stays_fail_closed(self):
        schema = json.loads((ROOT / "schemas/evidence-classification.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        classification = {"origin": "synthetic_model", "verification": "unverified",
                          "availability": "not_assessed", "risk_level": "L0"}
        self.assertEqual(list(Draft202012Validator(schema).iter_errors(classification)), [])
        classification["verification"] = "independently_verified"
        self.assertTrue(list(Draft202012Validator(schema).iter_errors(classification)))

    def test_rust_contract_and_remediation_docs_exist(self):
        for name in (
            "Cargo.toml", "crates/bc250-core/src/lib.rs",
            "crates/bc250-sim/src/lib.rs", "apps/bc250ctl/src/main.rs",
            "docs/EVIDENCE-CONTRACT.md", "docs/UI-PLATFORM.md",
            "docs/HARDWARE-CHECK.md", "docs/AUDIT-REMEDIATION.md",
            "schemas/board-graph.schema.json", "tests/test_board_graph.py",
        ):
            self.assertTrue((ROOT / name).is_file(), name)
        src = (ROOT / "crates/bc250-core/src/lib.rs").read_text(encoding="utf-8")
        self.assertIn("#![forbid(unsafe_code)]", src)
        self.assertIn("SyntheticModel", src)
        self.assertIn("SceneState", src)

    def test_project_license_is_declared(self):
        cargo = (ROOT / "Cargo.toml").read_text(encoding="utf-8")
        self.assertIn('license = "Apache-2.0"', cargo)
        self.assertIn("Apache License", (ROOT / "LICENSE").read_text(encoding="utf-8"))
        notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
        self.assertIn("Zach Shallbetter", notice)
        # every GPL-headed tracked file must be listed in NOTICE
        marker = re.compile(r"^\W*SPDX-License-Identifier:\s*GPL", re.M)
        tracked = subprocess.run(["git", "ls-files", "*.py", "*.c", "*.h"], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout.split()
        for name in tracked:
            if marker.search((ROOT / name).read_text(encoding="utf-8", errors="ignore")):
                self.assertIn(name, notice)


if __name__ == "__main__":
    unittest.main()
