"""Read-only SMU model queries for the workbench (CAP-020). No hardware, network or firmware."""
import ast
import copy
import json
from pathlib import Path
import tempfile
import unittest

import smu

HERE = Path(__file__).resolve().parent
MODEL_DOC = json.loads(smu.DEFAULT_MODEL_PATH.read_text(encoding="utf-8"))


def load_mutated(mutate):
    doc = copy.deepcopy(MODEL_DOC)
    mutate(doc)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "model.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return smu.load_model(path)


class LoadTests(unittest.TestCase):
    def test_bundled_model_loads_and_stays_unverified(self):
        summary = smu.load_model().summary()
        self.assertEqual(summary["classification"], smu.CLASSIFICATION)
        self.assertEqual(summary["hardware_access"], "none")
        self.assertIs(summary["power_behavior_verified"], False)
        self.assertEqual(summary["target_firmware"], "fw.p300.psp08")
        self.assertEqual(summary["counts"]["messages"], len(MODEL_DOC["messages"]))
        self.assertEqual(set(summary["grade_definitions"]), set(smu.GRADES))

    def test_rejects_models_that_claim_access_or_verification(self):
        mutations = (
            lambda d: d.update(hardware_access="smu_mailbox"),
            lambda d: d.update(power_behavior_verified=True),
            lambda d: d["classification"].update(verification="reproduced"),
            lambda d: d["interfaces"][0].update(access_in_this_project="read"),
        )
        for mutate in mutations:
            with self.subTest(mutate=mutate), self.assertRaises(smu.SmuModelError):
                load_mutated(mutate)

    def test_rejects_unsourced_ungraded_or_duplicate_records(self):
        def no_claims(d):
            d["power_states"][0]["claims"] = []

        def bad_grade(d):
            d["clock_domains"][0]["claims"][0]["grade"] = "verified"

        def bad_source(d):
            d["limits"][0]["claims"][0]["source"] = "nowhere"

        def duplicate(d):
            d["limits"].append(copy.deepcopy(d["limits"][0]))

        def one_sided_disagreement(d):
            d["disagreements"][0]["positions"] = d["disagreements"][0]["positions"][:1]

        for mutate in (no_claims, bad_grade, bad_source, duplicate, one_sided_disagreement):
            with self.subTest(mutate=mutate.__name__), self.assertRaises(smu.SmuModelError):
                load_mutated(mutate)

    def test_rejects_modeled_response_for_hazardous_message(self):
        def model_0x98(d):
            m = next(m for m in d["messages"] if m["id"] == "msg.q3.0x98")
            m["simulator_response"] = "source_defined"
        with self.assertRaises(smu.SmuModelError):
            load_mutated(model_0x98)

    def test_rejects_oversized_or_invalid_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            big = Path(tmp) / "big.json"
            big.write_bytes(b" " * (smu.MAX_MODEL_BYTES + 1))
            with self.assertRaises(smu.SmuModelError):
                smu.load_model(big)
            bad = Path(tmp) / "bad.json"
            bad.write_text("{", encoding="utf-8")
            with self.assertRaises(smu.SmuModelError):
                smu.load_model(bad)


class QueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = smu.load_model()

    def test_power_states_carry_grades_and_provenance(self):
        states = self.model.power_states()
        self.assertEqual(len(states), len(MODEL_DOC["power_states"]))
        for state in states:
            with self.subTest(state=state["id"]):
                self.assertIn(state["evidence"]["strongest"], smu.GRADES)
                self.assertTrue(state["claims"])
        pss = next(s for s in self.model.power_states("cpu") if s["id"] == "ps.cpu.acpi_pss")
        self.assertEqual(pss["provenance"], "community_injected_acpi_table")
        self.assertEqual(pss["evidence"], {"grades": ["source_claimed"], "strongest": "source_claimed"})
        self.assertIn("dis.pstate_provenance", pss["disagreements"])
        with self.assertRaises(smu.SmuQueryError):
            self.model.power_states("modem")

    def test_clock_domains_report_driver_range_with_code_grade(self):
        clocks = {c["id"]: c for c in self.model.clock_domains()}
        gfx = clocks["clk.gfxclk"]
        self.assertEqual((gfx["min"], gfx["max"], gfx["units"]), (1000, 2000, "MHz"))
        self.assertEqual(gfx["evidence"]["strongest"], "code_found")
        self.assertIn("dis.vclk_dclk_source", clocks["clk.vclk"]["disagreements"])

    def test_message_listing_and_lookup(self):
        rows = self.model.message_ids()
        self.assertEqual(len(rows), len(MODEL_DOC["messages"]))
        q0 = self.model.message_ids("if.smu_q0")
        self.assertTrue(q0 and all(r["interface"] == "if.smu_q0" for r in q0))
        self.assertEqual({r["message_id"] for r in q0 if r["kernel_mapped"]},
                         {"0x01", "0x02", "0x03", "0x04", "0x05", "0x06", "0x07", "0x0E", "0x3B", "0x3C", "0x3D"})
        gfx = self.model.message("if.smu_q0", "0x0e")
        self.assertEqual(gfx["argument"]["range"], [1000, 2000])
        self.assertEqual(gfx["evidence"]["strongest"], "code_found")
        reset = self.model.message("if.smu_q0", "0x2E")
        self.assertIn("dis.q0_0x2e", reset["disagreements"])
        unlock = self.model.message("if.smu_q3", "0x98")
        self.assertEqual(unlock["simulator_response"], "unmodeled")
        self.assertIn("arbitrary_smn_write", unlock["hazards"])
        for bad in (("if.smu_q9", "0x01"), ("if.smu_q0", "0xFF"), ("if.smu_q0", 1)):
            with self.subTest(bad=bad), self.assertRaises(smu.SmuQueryError):
                self.model.message(*bad)
        with self.assertRaises(smu.SmuQueryError):
            self.model.message_ids("if.nowhere")

    def test_results_are_copies(self):
        state = self.model.power_states()[0]
        state["levels"].append({"index": 99, "mhz": 1})
        state["claims"].clear()
        again = self.model.power_states()[0]
        self.assertNotIn({"index": 99, "mhz": 1}, again["levels"])
        self.assertTrue(again["claims"])
        self.model.disagreements()[0]["positions"].clear()
        self.assertTrue(self.model.disagreements()[0]["positions"])

    def test_disagreement_links_resolve(self):
        known = {d["id"] for d in self.model.disagreements()}
        views = (self.model.power_states() + self.model.clock_domains() + self.model.interfaces()
                 + self.model.limits())
        linked = set()
        for view in views:
            linked.update(view["disagreements"])
        self.assertTrue(linked)
        self.assertLessEqual(linked, known)


class IsolationTests(unittest.TestCase):
    def test_module_imports_nothing_that_reaches_hardware_or_network(self):
        tree = ast.parse((HERE / "smu.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertLessEqual(imported, {"__future__", "copy", "json", "re", "pathlib"})
        called = {getattr(n.func, "id", getattr(n.func, "attr", None)) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        self.assertEqual(called & {"open", "write_bytes", "write_text", "urlopen", "connect", "system", "popen"}, set())


if __name__ == "__main__":
    unittest.main()
