"""VIRT-010: fidelity gates validate, every met gate links existing pinned evidence, and no overclaim slips through."""
import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/fidelity-gates.schema.json").read_text(encoding="utf-8"))
GATES = json.loads((ROOT / "research/virt/fidelity-gates.json").read_text(encoding="utf-8"))
BUS_SCHEMA = json.loads((ROOT / "schemas/bus-trace.schema.json").read_text(encoding="utf-8"))
_spec = importlib.util.spec_from_file_location("workbench_fidelity", ROOT / "apps/bc250-cloud/python/fidelity.py")
FIDELITY = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(FIDELITY)


def errors(doc):
    return list(Draft202012Validator(SCHEMA).iter_errors(doc))


def copy():
    return json.loads(json.dumps(GATES))


def all_gates(doc=GATES):
    return [(level, gate) for level in doc["levels"] for gate in level["gates"]]


def gate_problems(doc):
    """Cross-reference rules a JSON Schema cannot express. Returns a list of problems."""
    problems = []
    artifacts = doc["artifacts"]
    for level, gate in all_gates(doc):
        for ref in gate["evidence"]:
            if ref not in artifacts:
                problems.append(f"{gate['id']}: unknown artifact {ref}")
        evidence = [artifacts[r] for r in gate["evidence"] if r in artifacts]
        kinds = {art["kind"] for art in evidence}
        if gate["status"] in ("met", "partial"):
            if not gate["evidence"]:
                problems.append(f"{gate['id']}: {gate['status']} without evidence")
            if "negative_record" in kinds and kinds <= {"negative_record"}:
                problems.append(f"{gate['id']}: only negative records cannot meet a gate")
        if gate["status"] == "partial" and FIDELITY.PHYSICAL.intersection(gate["evidence_required"]):
            if not FIDELITY.PHYSICAL.intersection(kinds):
                problems.append(f"{gate['id']}: needs physical evidence but links none")
        if gate["status"] == "met":
            problem = FIDELITY.physical_evidence_problem(gate["evidence_required"], evidence)
            if problem:
                problems.append(f"{gate['id']}: {problem}")
    for level in doc["levels"]:
        in_scope = [g for g in level["gates"] if g["in_scope"]]
        statuses = {g["status"] for g in in_scope}
        if level["status"] == "reached" and statuses - {"met"}:
            problems.append(f"{level['id']}: reached with in-scope gates {sorted(statuses)}")
        if level["status"] == "reached" and not any(g["status"] == "met" for g in in_scope):
            problems.append(f"{level['id']}: reached without a met gate")
        if level["status"] == "out_of_scope" and {g["status"] for g in level["gates"]} != {"out_of_scope"}:
            problems.append(f"{level['id']}: out_of_scope level with gates in scope")
        if level["status"] == "not_yet_validated" and any(g["status"] == "met" for g in in_scope
                                                           if FIDELITY.PHYSICAL & set(g["evidence_required"])):
            problems.append(f"{level['id']}: physical gate met while not validated")
    for item in doc["report_categories"] + doc["milestones"]:
        for ref in item["evidence"]:
            if ref not in artifacts:
                problems.append(f"{item['id']}: unknown artifact {ref}")
    return problems


class SchemaTests(unittest.TestCase):
    def test_gates_validate(self):
        Draft202012Validator.check_schema(SCHEMA)
        found = errors(GATES)
        self.assertEqual(found, [], [e.message for e in found[:3]])

    def test_no_overclaims(self):
        for key in ("one_to_one_claimed", "cycle_accurate_claimed", "hardware_fidelity_claimed"):
            bad = copy()
            bad["claims"][key] = True
            self.assertTrue(errors(bad), key)

    def test_met_gate_without_evidence_is_rejected(self):
        bad = copy()
        bad["levels"][0]["gates"][0]["evidence"] = []
        self.assertTrue(errors(bad))
        self.assertTrue(gate_problems(bad))

    def test_go_milestone_needs_existing_evidence(self):
        bad = copy()
        bad["milestones"][0]["evidence"] = []
        self.assertTrue(errors(bad))
        bad = copy()
        bad["milestones"][0]["justified_by"] = "needs_physical_board"
        self.assertTrue(errors(bad))


class EvidenceTests(unittest.TestCase):
    def test_cross_references_hold(self):
        self.assertEqual(gate_problems(GATES), [])

    def test_artifacts_exist_at_their_pinned_hash(self):
        for name, art in GATES["artifacts"].items():
            path = ROOT / art["path"]
            with self.subTest(artifact=name):
                self.assertTrue(path.is_file(), art["path"])
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), art["sha256"],
                                 f"{art['path']} changed; re-review the gates that cite {name}")

    def test_physical_gates_cannot_be_met_from_source_or_synthetic_evidence(self):
        bad = copy()
        gate = next(g for _, g in all_gates(bad) if g["id"] == "G3.6")
        gate.update(status="met", evidence=["edu-bus-replay", "virt011-exec"])
        self.assertTrue(any("physical" in p for p in gate_problems(bad)))

    def test_schema_and_cross_references_require_two_dataset_roles(self):
        doc = copy()
        level, gate = next((level, gate) for level, gate in all_gates(doc) if gate["id"] == "G3.6")
        level["status"] = "partial"
        base = {"issue": "VIRT-010", "note": "Synthetic test metadata", "board_fingerprint": "fixture-board"}
        doc["artifacts"]["calibration"] = dict(base, kind="calibration_samples", path="calibration.json",
                                              sha256="a" * 64)
        doc["artifacts"]["validation"] = dict(base, kind="held_out_validation", path="validation.json",
                                             sha256="b" * 64)
        gate.update(status="met", evidence=["calibration", "calibration"])
        self.assertTrue(errors(doc))
        self.assertTrue(any("held_out_validation" in problem for problem in gate_problems(doc)))
        gate["evidence"] = ["calibration", "validation"]
        self.assertEqual(errors(doc), [])
        self.assertEqual(gate_problems(doc), [])
        del doc["artifacts"]["validation"]["board_fingerprint"]
        self.assertTrue(errors(doc))
        self.assertTrue(any("board fingerprint" in problem for problem in gate_problems(doc)))

    def test_negative_records_alone_cannot_meet_a_gate(self):
        bad = copy()
        gate = next(g for _, g in all_gates(bad) if g["id"] == "G2.5")
        gate.update(status="met", evidence=["neg-missing-device"], evidence_required=["synthetic_run"])
        self.assertTrue(gate_problems(bad))

    def test_level_states(self):
        levels = {l["id"]: l["status"] for l in GATES["levels"]}
        self.assertEqual(levels, {"L1-configuration": "reached", "L2-interface": "partial",
                                  "L3-behavioral": "not_yet_validated", "L4-cycle-electrical": "out_of_scope"})
        bad = copy()
        bad["levels"][1]["status"] = "reached"
        self.assertTrue(gate_problems(bad), "interface level cannot be reached with unmet gates")
        bad = copy()
        bad["levels"][2]["status"] = "reached"
        self.assertTrue(gate_problems(bad))

    def test_every_board_blocked_gate_names_what_it_needs(self):
        for _, gate in all_gates():
            if gate["status"] == "blocked_on_board":
                self.assertTrue(gate["blocked_on"], gate["id"])


class ReportTests(unittest.TestCase):
    def test_five_categories_are_distinguished(self):
        ids = [c["id"] for c in GATES["report_categories"]]
        self.assertEqual(sorted(ids), sorted({"basic_qemu_linux_boot", "synthetic_pci_emulation",
                                              "authentic_firmware_execution", "working_gpu_commands",
                                              "independent_physical_validation"}))
        status = {c["id"]: c["status"] for c in GATES["report_categories"]}
        self.assertEqual(status["independent_physical_validation"], "not_met")
        self.assertEqual(status["working_gpu_commands"], "not_met")

    def test_negative_experiments_keep_trace_integrity(self):
        validator = Draft202012Validator(BUS_SCHEMA)
        for item in GATES["negative_experiments"]:
            art = GATES["artifacts"][item["record"]]
            self.assertEqual(art["kind"], "negative_record")
            record = json.loads((ROOT / art["path"]).read_text(encoding="utf-8"))
            with self.subTest(record=item["record"]):
                self.assertEqual(list(validator.iter_errors(record)), [])
                self.assertFalse(record["passed"])
                self.assertEqual({d["code"] for d in record["diagnostics"]}, set(item["codes"]))

    def test_milestones_cover_each_justification(self):
        kinds = {m["justified_by"] for m in GATES["milestones"]}
        self.assertTrue({"existing_source_evidence", "needs_rom_or_specification", "needs_physical_board"} <= kinds)


if __name__ == "__main__":
    unittest.main()
