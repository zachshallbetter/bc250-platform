"""Workbench project history export: schema, consistency with the repository, and diffing rules."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import export_workbench_history as export

BUNDLED = ROOT / "apps/bc250-cloud/python/data/history.json"
SCHEMA = json.loads((ROOT / "schemas/workbench-history.schema.json").read_text(encoding="utf-8"))


def gates_doc(status, milestone="blocked"):
    return {"levels": [{"id": "L1", "status": status, "gates": [{"id": "G1.1", "status": status}]}],
            "milestones": [{"id": "M1", "decision": milestone}]}


class BundledExportTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(BUNDLED.read_text(encoding="utf-8"))

    def test_matches_its_schema(self):
        Draft202012Validator.check_schema(SCHEMA)
        self.assertEqual(sorted(e.message for e in Draft202012Validator(SCHEMA).iter_errors(self.doc)), [])

    def test_records_name_committed_files(self):
        self.assertEqual(len({r["id"] for r in self.doc["records"]}), len(self.doc["records"]))
        for record in self.doc["records"]:
            with self.subTest(record=record["id"]):
                self.assertTrue((ROOT / record["path"]).is_file())
                self.assertLessEqual(record["added"]["date"], record["last_changed"]["date"])

    def test_tickets_name_backlog_issues(self):
        backlog = {item["id"] for item in json.loads((ROOT / "backlog/issues.json").read_text(encoding="utf-8"))}
        self.assertTrue(self.doc["tickets"])
        self.assertLessEqual({t["id"] for t in self.doc["tickets"]}, backlog)
        for ticket in self.doc["tickets"]:
            self.assertEqual(ticket["state"] == "closed", ticket["closed"] is not None, ticket["id"])

    def test_board_is_never_connected_and_keeps_both_claims(self):
        board = self.doc["board"]
        self.assertIs(board["physical_board_connected"], False)
        self.assertTrue(all(len(c["claims"]) >= 2 for c in board["conflicts"]))

    def test_history_is_newest_first(self):
        dates = [e["date"] for e in self.doc["fidelity_history"]]
        self.assertEqual(dates, sorted(dates, reverse=True))


class ExportRuleTests(unittest.TestCase):
    def test_fidelity_history_lists_every_revision_with_its_status_changes(self):
        commits = [("a" * 40, "2026-01-01T00:00:00Z", "create", gates_doc("not_met")),
                   ("b" * 40, "2026-01-02T00:00:00Z", "repin", gates_doc("not_met")),
                   ("c" * 40, "2026-01-03T00:00:00Z", "promote", gates_doc("met", "go"))]
        history = export.fidelity_history(commits)
        self.assertEqual([e["subject"] for e in history], ["promote", "repin", "create"])
        self.assertEqual(history[1]["changes"], [])
        self.assertEqual(history[0]["changes"], [{"id": "G1.1", "from": "not_met", "to": "met"},
                                                 {"id": "L1", "from": "not_met", "to": "met"},
                                                 {"id": "M1", "from": "blocked", "to": "go"}])
        self.assertTrue(all(c["from"] is None for c in history[2]["changes"]))

    def test_tickets_take_state_from_github_and_skip_unknown_titles(self):
        issues = [{"number": 106, "title": "VIRT-009 — harness", "state": "CLOSED",
                   "createdAt": "2026-11-22T03:33:09Z", "closedAt": "2026-11-23T20:39:19Z"},
                  {"number": 9, "title": "Unrelated discussion", "state": "OPEN", "createdAt": "x", "closedAt": None},
                  {"number": 10, "title": "ZZZ-999 not in backlog", "state": "OPEN", "createdAt": "x", "closedAt": None}]
        tickets = export.tickets(issues)
        self.assertEqual([(t["id"], t["number"], t["state"]) for t in tickets], [("VIRT-009", 106, "closed")])
        self.assertEqual(tickets[0]["workstream"], "VIRT")

    def test_run_reports_are_found_by_shape(self):
        report = {"issue": "VIRT-007", "stop": "robin_enumerated_driver_gated", "qemu": {}, "guest": None}
        self.assertTrue(export.is_run_report(report))
        for missing in ("issue", "stop", "qemu"):
            with self.subTest(missing=missing):
                self.assertFalse(export.is_run_report({k: v for k, v in report.items() if k != missing}))
        self.assertFalse(export.is_run_report([report]))
        rows = export.run_report_rows({"research/virt/robin-pci/report.json"})
        paths = {row[3] for row in rows}
        self.assertIn("research/virt/amdgpu-probe/inventory.json", paths)
        self.assertNotIn("research/virt/robin-pci/report.json", paths)
        self.assertNotIn("research/virt/fidelity-gates.json", paths)
        self.assertTrue(all(row[1] == "synthetic_run" and row[2] for row in rows))

    def test_record_results_keep_only_scalar_outcomes(self):
        path = ROOT / "research/virt/robin-pci/report.json"
        result = export.record_result(path)
        self.assertEqual(result.get("stop"), "robin_enumerated_driver_gated")
        self.assertTrue(all(isinstance(v, (str, bool, int)) for v in result.values()))
        self.assertEqual(export.record_result(ROOT / "research/virt/ROBIN-PCI-STUB.md"), {})


if __name__ == "__main__":
    unittest.main()
