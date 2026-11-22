"""Synthetic checks for the source-qualified SMU model (CAP-020).

Validates research/firmware/smu-model.json against its schema and checks that every
record carries a pinned source and an evidence grade. No hardware is touched.
"""
import copy
import json
from pathlib import Path
import re
import unittest

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/smu-model.schema.json").read_text(encoding="utf-8"))
MODEL = json.loads((ROOT / "research/firmware/smu-model.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)

RECORD_LISTS = ("firmware_entries", "interfaces", "response_codes", "messages", "features",
                "clock_domains", "power_states", "limits", "telemetry")
GRADE_SOURCE_KINDS = {
    "code_found": {"driver_source"},
    "documented": {"project_record"},
    "source_claimed": {"community_reverse_engineering", "community_notes"},
    "hypothesis": {"project_record"},
}
KERNEL_MAPPED = {"0x01", "0x02", "0x03", "0x04", "0x05", "0x06", "0x07", "0x3D", "0x0E", "0x3B", "0x3C"}


def all_claims(model):
    for name in RECORD_LISTS:
        for record in model[name]:
            for claim in record["claims"]:
                yield name, record["id"], claim
    for record in model["disagreements"]:
        for claim in record["positions"]:
            yield "disagreements", record["id"], claim


class SchemaTests(unittest.TestCase):
    def test_schema_is_valid_and_model_conforms(self):
        Draft202012Validator.check_schema(SCHEMA)
        errors = [f"{list(e.absolute_path)}: {e.message}" for e in VALIDATOR.iter_errors(MODEL)]
        self.assertEqual(errors, [])

    def test_schema_rejects_record_without_claims(self):
        broken = copy.deepcopy(MODEL)
        broken["messages"][0]["claims"] = []
        self.assertTrue(list(VALIDATOR.iter_errors(broken)))

    def test_schema_rejects_unknown_grade_and_verified_power(self):
        broken = copy.deepcopy(MODEL)
        broken["limits"][0]["claims"][0]["grade"] = "verified"
        self.assertTrue(list(VALIDATOR.iter_errors(broken)))
        broken = copy.deepcopy(MODEL)
        broken["power_behavior_verified"] = True
        self.assertTrue(list(VALIDATOR.iter_errors(broken)))
        broken = copy.deepcopy(MODEL)
        broken["hardware_access"] = "smu_mailbox"
        self.assertTrue(list(VALIDATOR.iter_errors(broken)))

    def test_schema_refuses_modeled_response_for_hazardous_message(self):
        broken = copy.deepcopy(MODEL)
        msg = next(m for m in broken["messages"] if m["id"] == "msg.q3.0x98")
        msg["simulator_response"] = "source_defined"
        msg["response"] = {"shape": "status_only"}
        self.assertTrue(list(VALIDATOR.iter_errors(broken)))


class ProvenanceTests(unittest.TestCase):
    def test_every_claim_cites_a_pinned_source_with_a_matching_grade(self):
        sources = MODEL["sources"]
        for section, record_id, claim in all_claims(MODEL):
            with self.subTest(record=record_id, locator=claim["locator"]):
                self.assertIn(claim["source"], sources)
                kind = sources[claim["source"]]["kind"]
                self.assertIn(kind, GRADE_SOURCE_KINDS[claim["grade"]])
                if claim["grade"] == "hypothesis":
                    self.assertEqual(claim["source"], "this-model")
                if kind != "project_record":
                    self.assertRegex(sources[claim["source"]]["revision"], r"^[0-9a-f]{40}$")
                    self.assertIn(sources[claim["source"]]["revision"], sources[claim["source"]]["url"])

    def test_every_source_is_used(self):
        used = {claim["source"] for _, _, claim in all_claims(MODEL)}
        self.assertEqual(set(MODEL["sources"]) - used, set())

    def test_ids_are_unique_and_references_resolve(self):
        ids = [r["id"] for name in RECORD_LISTS + ("disagreements",) for r in MODEL[name]]
        self.assertEqual(len(ids), len(set(ids)))
        interfaces = {i["id"] for i in MODEL["interfaces"]}
        messages = {m["id"] for m in MODEL["messages"]}
        for msg in MODEL["messages"]:
            self.assertIn(msg["interface"], interfaces)
            for name in msg["names"]:
                self.assertIn(name["source"], MODEL["sources"])
        for clock in MODEL["clock_domains"]:
            for ref in clock["settable_via"]:
                self.assertIn(ref, messages)
        self.assertIn(MODEL["target_firmware"], {f["id"] for f in MODEL["firmware_entries"]})

    def test_no_record_claims_verification(self):
        self.assertEqual(MODEL["classification"]["verification"], "unverified")
        self.assertEqual(MODEL["hardware_access"], "none")
        self.assertFalse(MODEL["power_behavior_verified"])
        for interface in MODEL["interfaces"]:
            self.assertEqual(interface["access_in_this_project"], "none")
        for feature in MODEL["features"]:
            self.assertEqual(feature["enabled_state"], "unknown")
        for entry in MODEL["firmware_entries"]:
            self.assertEqual(entry["executing_slot"], "unknown")

    def test_workbench_copy_matches_canonical_model(self):
        canonical = (ROOT / "research/firmware/smu-model.json").read_bytes()
        bundled = (ROOT / "apps/bc250-cloud/python/models/smu-model.json").read_bytes()
        self.assertEqual(bundled, canonical, "copy research/firmware/smu-model.json into the workbench")

    def test_no_firmware_bytes_or_code_addresses(self):
        text = (ROOT / "research/firmware/smu-model.json").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"[0-9a-fA-F]{65,}", text), "long hex run")
        self.assertIsNone(re.search(r"[A-Za-z0-9+/]{120,}={0,2}", text), "base64-like run")
        self.assertIsNone(re.search(r"0x000[0-9A-Fa-f]{5}\b", text), "handler-address-like value")


class ContentTests(unittest.TestCase):
    def setUp(self):
        self.msgs = {m["id"]: m for m in MODEL["messages"]}

    def test_kernel_message_map_is_recorded_exactly(self):
        mapped = {m["message_id"] for m in MODEL["messages"] if m["kernel_mapped"]}
        self.assertEqual(mapped, KERNEL_MAPPED)
        for m in MODEL["messages"]:
            if m["kernel_mapped"]:
                self.assertEqual(m["interface"], "if.smu_q0")
                self.assertTrue(any(c["grade"] == "code_found" for c in m["claims"]))
            if m["effect_basis"] == "kernel_usage":
                self.assertTrue(m["kernel_mapped"])

    def test_source_defined_responses_have_shapes(self):
        for m in MODEL["messages"]:
            if m["simulator_response"] == "source_defined":
                with self.subTest(msg=m["id"]):
                    self.assertNotEqual(m["argument"]["shape"], "unknown")
                    self.assertNotEqual(m["response"]["shape"], "unknown")

    def test_community_hazards_block_response_modeling(self):
        self.assertEqual({"arbitrary_smn_write", "reported_hang"} - set(self.msgs["msg.q3.0x98"]["hazards"]), set())
        for m in MODEL["messages"]:
            if m["interface"] == "if.smu_q4":
                self.assertIn("reported_hang", m["hazards"])
            if {"reported_hang", "arbitrary_smn_write", "gated_secure_access"} & set(m["hazards"]):
                self.assertEqual(m["simulator_response"], "unmodeled", m["id"])
        for mid in range(0x27, 0x30):
            self.assertIn("gated_secure_access", self.msgs[f"msg.q3.0x{mid:02x}"]["hazards"])

    def test_driver_limits_match_cited_constants(self):
        limits = {l["id"]: l for l in MODEL["limits"]}
        self.assertEqual((limits["limit.gfx_sclk_range"]["min"], limits["limit.gfx_sclk_range"]["max"]), (1000, 2000))
        self.assertEqual((limits["limit.gfx_vddc_range"]["min"], limits["limit.gfx_vddc_range"]["max"]), (700, 1129))
        self.assertEqual(limits["limit.cpu_vid_community"]["enforced_by"], "operator_guideline")
        for claim in limits["limit.cpu_vid_community"]["claims"]:
            self.assertEqual(claim["grade"], "source_claimed")

    def test_vid_encoding_formula_is_consistent_with_limits(self):
        # The driver's VID conversion maps the VDDC range to a code range; a synthetic consumer
        # must apply the same integer arithmetic (cyan_skillfish_ppt.c lines 519-523).
        def vid(mv):
            return (1550 - mv) * 160 // 1000
        self.assertEqual(vid(1129), 67)
        self.assertEqual(vid(700), 136)
        self.assertLess(vid(1129), vid(700))

    def test_version_notations_differ_only_by_radix(self):
        reply = 0x00580600  # reported GetSmuVersion reply (lorek-smu-plan line 172)
        program, major, minor, debug = (reply >> 24) & 0xFF, (reply >> 16) & 0xFF, (reply >> 8) & 0xFF, reply & 0xFF
        self.assertEqual(f"{major}.{minor}.{debug}", "88.6.0")           # kernel decimal print
        self.assertEqual(".".join(f"{b:X}" for b in (program, major, minor, debug)), "0.58.6.0")  # header hex print
        for entry in MODEL["firmware_entries"]:
            self.assertEqual(entry["header_version_raw"], "0.58.6.0")
        dis = {d["id"]: d for d in MODEL["disagreements"]}
        self.assertEqual(dis["dis.version_notation"]["status"], "explained_by_hypothesis")

    def test_disagreements_keep_independent_positions(self):
        dis = {d["id"]: d for d in MODEL["disagreements"]}
        for required in ("dis.version_notation", "dis.table_firmware_build", "dis.q0_0x2e", "dis.queue_count",
                         "dis.secure_group", "dis.encryption", "dis.second_smu_slot", "dis.feature_state"):
            self.assertIn(required, dis)
        for d in MODEL["disagreements"]:
            with self.subTest(dis=d["id"]):
                self.assertGreaterEqual(len({p["source"] for p in d["positions"]}), 2 if d["status"] != "superseded_by_source" else 1)
        kernel_side = {p["source"] for p in dis["dis.q0_0x2e"]["positions"]}
        self.assertEqual(kernel_side, {"linux-smu-v11-8-ppsmc", "smu-re-known-messages"})
        self.assertEqual(self.msgs["msg.q0.0x2e"]["effect"], "unknown")

    def test_firmware_entries_link_registry_and_cap017_offsets(self):
        by_type = {f["entry_type"]: f for f in MODEL["firmware_entries"]}
        self.assertEqual(by_type["0x08"]["offset"], "0x8ff000")
        self.assertEqual(by_type["0x12"]["offset"], "0x93f700")
        self.assertEqual(by_type["0x08"]["registry_artifact_id"], "smu-offchip-1")
        self.assertEqual(by_type["0x12"]["registry_artifact_id"], "smu-offchip-2")
        for entry in by_type.values():
            self.assertEqual(entry["image_sha256"], "07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c")

    def test_pstate_table_is_labelled_community_not_firmware(self):
        states = {p["id"]: p for p in MODEL["power_states"]}
        pss = states["ps.cpu.acpi_pss"]
        self.assertEqual(pss["provenance"], "community_injected_acpi_table")
        self.assertEqual([l["mhz"] for l in pss["levels"]], [3200, 2550, 2325, 1960, 1820, 1600, 1271, 800])
        self.assertTrue(all(c["grade"] == "source_claimed" for c in pss["claims"]))


if __name__ == "__main__":
    unittest.main()
