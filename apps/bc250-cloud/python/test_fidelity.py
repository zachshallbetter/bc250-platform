"""Read-only fidelity-gate view (VIRT-010): bundled record checks, negative records, no overclaims."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import fidelity

DOC = json.loads(fidelity.GATES_PATH.read_text(encoding="utf-8"))
RECORDS = {p.name: p.read_bytes() for p in fidelity.NEGATIVE_DIR.glob("*.json")}


class LoadTests(unittest.TestCase):
    def test_bundled_record_loads_with_levels_and_negatives(self):
        view = fidelity.load().view()
        self.assertEqual([l["id"] for l in view["levels"]],
                         ["L1-configuration", "L2-interface", "L3-behavioral", "L4-cycle-electrical"])
        self.assertEqual(view["record"]["bundled_sha256"], hashlib.sha256(fidelity.GATES_PATH.read_bytes()).hexdigest())
        self.assertFalse(any(view["claims"][k] for k in ("one_to_one_claimed", "cycle_accurate_claimed",
                                                          "hardware_fidelity_claimed")))
        self.assertIs(view["physical_board_connected"], False)
        self.assertEqual(view["workbench_surfacing"]["status"], "implemented")
        self.assertEqual(len(view["milestones"]), len(DOC["milestones"]))
        self.assertEqual(len(view["report_categories"]), 5)

    def test_every_met_or_partial_gate_shows_linked_evidence(self):
        for level in fidelity.load().view()["levels"]:
            for gate in level["gates"]:
                if gate["status"] in ("met", "partial"):
                    with self.subTest(gate=gate["id"]):
                        self.assertTrue(gate["evidence"])
                        for ev in gate["evidence"]:
                            self.assertRegex(ev["sha256"], r"^[0-9a-f]{64}$")
                            self.assertTrue(ev["link"].endswith(ev["path"]))

    def test_negative_experiments_keep_their_records_and_codes(self):
        negatives = fidelity.load().view()["negative_experiments"]
        self.assertEqual({n["id"] for n in negatives}, {n["id"] for n in DOC["negative_experiments"]})
        for neg in negatives:
            with self.subTest(neg=neg["id"]):
                self.assertIs(neg["passed"], False)
                self.assertTrue(neg["record_sha256_matches_pin"])
                self.assertEqual(neg["trace_integrity"], "schema_valid_negative")
                self.assertLessEqual(set(neg["codes"]), {d["code"] for d in neg["diagnostics"]})

    def test_view_is_a_copy(self):
        model = fidelity.load()
        view = model.view()
        view["levels"][0]["gates"][0]["blocked_on"].append("tampered")
        view["claims"]["one_to_one_claimed"] = True
        again = model.view()
        self.assertNotIn("tampered", again["levels"][0]["gates"][0]["blocked_on"])
        self.assertFalse(again["claims"]["one_to_one_claimed"])


class RefusalTests(unittest.TestCase):
    def refused(self, mutate=None, records=None):
        doc = copy.deepcopy(DOC)
        if mutate:
            mutate(doc)
        with self.assertRaises(fidelity.FidelityError):
            fidelity.validate(doc, RECORDS if records is None else records)

    def test_overclaims_and_unsupported_statuses_are_refused(self):
        self.refused(lambda d: d["claims"].update(one_to_one_claimed=True))
        self.refused(lambda d: d["claims"].update(cycle_accurate_claimed=True))
        self.refused(lambda d: d["levels"][0].update(status="verified"))
        self.refused(lambda d: d["levels"][1].update(status="reached"))
        self.refused(lambda d: d["milestones"][0].update(justified_by="needs_physical_board"))

    def test_gate_evidence_rules(self):
        def physical_met(d):
            gate = next(g for l in d["levels"] for g in l["gates"] if g["id"] == "G3.6")
            gate.update(status="met", evidence=["edu-bus-replay"])

        def negative_only(d):
            gate = next(g for l in d["levels"] for g in l["gates"] if g["id"] == "G2.3")
            gate["evidence"] = ["neg-missing-device"]

        def unknown_artifact(d):
            d["levels"][0]["gates"][0]["evidence"] = ["nowhere"]

        for mutate in (physical_met, negative_only, unknown_artifact):
            with self.subTest(mutate=mutate.__name__):
                self.refused(mutate)

    def test_calibration_gate_requires_distinct_datasets_from_one_board(self):
        doc = copy.deepcopy(DOC)
        gate = next(g for level in doc["levels"] for g in level["gates"] if g["id"] == "G3.6")
        calibration = {"kind": "calibration_samples", "path": "synthetic/calibration.json",
                       "sha256": "a" * 64, "board_fingerprint": "fixture-board"}
        validation = {"kind": "held_out_validation", "path": "synthetic/validation.json",
                      "sha256": "b" * 64, "board_fingerprint": "fixture-board"}
        doc["artifacts"].update(sample={"kind": "physical_observation"}, calibration=calibration,
                                validation=validation)
        gate.update(status="met", evidence=["sample"])
        with self.assertRaisesRegex(fidelity.FidelityError, "G3.6: missing pinned physical evidence"):
            fidelity.validate(doc, RECORDS)

        gate["evidence"] = ["calibration", "validation"]
        self.assertIs(fidelity.validate(doc, RECORDS), doc)
        for override in ({"sha256": calibration["sha256"]}, {"path": calibration["path"]},
                         {"board_fingerprint": "other-fixture-board"}):
            with self.subTest(override=override):
                doc["artifacts"]["validation"] = {**validation, **override}
                with self.assertRaisesRegex(fidelity.FidelityError, "G3.6: .*distinct physical datasets"):
                    fidelity.validate(doc, RECORDS)

    def test_tampered_or_missing_negative_record_is_refused(self):
        name = next(iter(RECORDS))
        self.refused(records={**RECORDS, name: RECORDS[name] + b" "})
        self.refused(records={k: v for k, v in RECORDS.items() if k != name})
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "gates.json"
            bad.write_text("{", encoding="utf-8")
            with self.assertRaises(fidelity.FidelityError):
                fidelity.load(bad)


if __name__ == "__main__":
    unittest.main()
