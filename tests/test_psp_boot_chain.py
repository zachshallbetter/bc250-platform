"""PSP boot-chain model (CAP-021): schema, graph shape and per-edge provenance.

Synthetic and metadata-only: no firmware image, PSP payload or key is read.
"""
import copy
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/psp-boot-chain.schema.json").read_text(encoding="utf-8"))
MODEL_TEXT = (ROOT / "research/firmware/psp-boot-chain.json").read_text(encoding="utf-8")
MODEL = json.loads(MODEL_TEXT)
GRADES = {"code_found", "documented", "source_claimed", "hypothesis"}

# Directory types of the P3.00 image as recorded in research/firmware/BIOS-P3.00.md.
P3_PSP_TYPES = {0x01, 0x02, 0x08, 0x09, 0x12, 0x13, 0x20, 0x24, 0x28, 0x30, 0x31, 0x32, 0x33, 0x34,
                0x44, 0x45, 0x4F, 0x50, 0x51}
P3_BHD_TYPES = {0x60, 0x61, 0x62, 0x63}


SERVER_DIR = ROOT / "apps/bc250-cloud/python"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))  # server.py imports its sibling firmware module
_spec = importlib.util.spec_from_file_location("bc250_server", SERVER_DIR / "server.py")
SERVER = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SERVER)


def errors(document):
    return list(Draft202012Validator(SCHEMA).iter_errors(document))


def topological_order(stage_ids, edges):
    """Kahn's algorithm; returns None when the graph has a cycle."""
    incoming = {s: 0 for s in stage_ids}
    for edge in edges:
        incoming[edge["to"]] += 1
    ready = sorted(s for s, n in incoming.items() if n == 0)
    order = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for edge in edges:
            if edge["from"] == node:
                incoming[edge["to"]] -= 1
                if incoming[edge["to"]] == 0:
                    ready.append(edge["to"])
    return order if len(order) == len(stage_ids) else None


def reachable(start, edges):
    seen, todo = set(), [start]
    while todo:
        node = todo.pop()
        for edge in edges:
            if edge["from"] == node and edge["to"] not in seen:
                seen.add(edge["to"])
                todo.append(edge["to"])
    return seen


def synthetic_chain():
    """Smallest valid document, independent of the committed model."""
    return {
        "schema_version": "0.1",
        "model_kind": "bc250_psp_boot_chain",
        "issue": "CAP-021",
        "as_of": "2026-11-21",
        "ordering_observed_on_board": False,
        "board_physically_validated": False,
        "image_scope": {"images": [{"label": "synthetic", "sha256": "0" * 64}], "efs_offset": "0x20000",
                        "psp_directory_offset": "0x30000", "bios_directory_offset": "0x40000",
                        "level2_directories": False, "note": "Synthetic fixture."},
        "grades": {g: g for g in sorted(GRADES)},
        "sources": {"fixture-doc": {"kind": "public_documentation", "url": "https://example.invalid/doc",
                                    "revision": "0", "inspection": "fetched_and_read", "scope": "Fixture."}},
        "entries": [{"id": "psp-0x01", "directory": "$PSP", "type": "0x01", "flash_offset": "0x30400",
                     "size": "0x100", "names": [{"source": "fixture-doc", "name": "LOADER"}],
                     "role_claim": {"kind": "source_claim", "text": "Loader.", "source": "fixture-doc",
                                    "grade": "documented"},
                     "header": {"status": "parsed", "signed_flag": True, "encrypted_flag": False,
                                "compressed_flag": False, "version": "1.0.0.0",
                                "psptool_signature": "not_applicable", "source": "fixture-doc"},
                     "content_status": "UNKNOWN", "related": {}, "unknowns": []}],
        "stages": [
            {"id": "a", "label": "A", "processor": "psp", "location": "on_die", "entries": [],
             "artifacts": [{"kind": "on_die_rom", "ref": "ROM", "in_image": False, "source": "fixture-doc"}],
             "interfaces": [{"name": "SPI read", "grade": "documented", "source": "fixture-doc"}],
             "structures": [], "summary": "A.", "predecessors": [], "successors": ["b"],
             "status": "modeled_unverified", "authentic_gate": {"required_evidence": ["instruction_level_trace"], "current_basis": "parsed_image_metadata_and_documentation", "satisfied": False, "observations": []}},
            {"id": "b", "label": "B", "processor": "psp", "location": "flash",
             "entries": [{"entry": "psp-0x01", "grade": "documented", "source": "fixture-doc", "use": "Image."}],
             "artifacts": [{"kind": "directory_entry", "ref": "psp-0x01", "in_image": True, "source": "fixture-doc"}],
             "interfaces": [{"name": "SRAM", "grade": "hypothesis", "source": "fixture-doc"}],
             "structures": [], "summary": "B.", "predecessors": ["a"], "successors": [],
             "status": "modeled_unverified", "authentic_gate": {"required_evidence": ["instruction_level_trace"], "current_basis": "parsed_image_metadata_and_documentation", "satisfied": False, "observations": []}},
        ],
        "edges": [{"id": "a-to-b", "from": "a", "to": "b", "relation": "loads", "grade": "documented",
                   "sources": [{"source": "fixture-doc", "lines": "1-2"}], "claim": "A loads B."}],
        "unknown_edges": [],
        "unassigned_entries": [],
        "discrepancies": [],
        "limitations": ["Synthetic."],
    }


class SchemaTests(unittest.TestCase):
    def test_schema_is_valid_draft_2020_12(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_committed_model_validates(self):
        self.assertEqual(errors(MODEL), [])

    def test_synthetic_chain_validates(self):
        self.assertEqual(errors(synthetic_chain()), [])

    def test_board_observation_cannot_be_claimed(self):
        for field in ("ordering_observed_on_board", "board_physically_validated"):
            doc = synthetic_chain()
            doc[field] = True
            self.assertTrue(errors(doc), field)

    def test_edge_without_source_or_grade_is_rejected(self):
        doc = synthetic_chain()
        doc["edges"][0]["sources"] = []
        self.assertTrue(errors(doc))
        doc = synthetic_chain()
        del doc["edges"][0]["grade"]
        self.assertTrue(errors(doc))
        doc = synthetic_chain()
        doc["edges"][0]["grade"] = "observed"
        self.assertTrue(errors(doc))

    def test_signed_entry_must_stay_unknown(self):
        doc = synthetic_chain()
        doc["entries"][0]["content_status"] = "structure_inventoried"
        self.assertTrue(errors(doc))

    def test_unknown_header_cannot_carry_flags(self):
        doc = synthetic_chain()
        doc["entries"][0]["header"]["status"] = "UNKNOWN"
        self.assertTrue(errors(doc))  # signed flag still set and no unknowns listed
        doc["entries"][0]["header"].update(signed_flag=None, encrypted_flag=None, compressed_flag=None, version=None)
        doc["entries"][0]["unknowns"] = ["Header does not parse."]
        self.assertEqual(errors(doc), [])

    def test_role_is_always_a_source_claim(self):
        doc = synthetic_chain()
        doc["entries"][0]["role_claim"]["kind"] = "finding"
        self.assertTrue(errors(doc))


class AuthenticGateTests(unittest.TestCase):
    """VIRT-004: synthetic 'firmware_ready' or parsed metadata cannot pass an authentic-boot gate."""

    @staticmethod
    def physical_observation():
        return {"origin": "physical_observation", "evidence_kind": "instruction_level_trace",
                "board_revision": "synthetic-fixture", "firmware_image_sha256": "1" * 64,
                "log_sha256": "2" * 64, "source": "fixture-doc"}

    def test_no_stage_is_authentically_satisfied(self):
        for stage in MODEL["stages"]:
            self.assertFalse(stage["authentic_gate"]["satisfied"], stage["id"])
            self.assertEqual(stage["authentic_gate"]["observations"], [], stage["id"])
            if stage["processor"] in ("psp", "smu"):
                self.assertIn("instruction_level_trace", stage["authentic_gate"]["required_evidence"], stage["id"])

    def test_simulator_firmware_ready_cannot_satisfy_any_stage(self):
        run = SERVER.simulate({"scenario": "nominal_boot"})
        modeled = [e for e in run["events"] if e["event"] == "boot_stage_modeled"]
        self.assertEqual(len(modeled), len(MODEL["stages"]))
        legacy = {"tick": 2, "component": "BIOS_A1", "event": "firmware_ready",
                  "detail": "Synthetic readiness event."}
        for stage_index in range(len(MODEL["stages"])):
            for event in modeled + [legacy]:
                for observation in (event, {**self.physical_observation(), "origin": "synthetic_simulation"},
                                    {**self.physical_observation(), "evidence_kind": event["event"]}):
                    doc = copy.deepcopy(MODEL)
                    gate = doc["stages"][stage_index]["authentic_gate"]
                    gate["satisfied"] = True
                    gate["observations"] = [observation]
                    self.assertTrue(errors(doc), (doc["stages"][stage_index]["id"], observation))

    def test_simulator_events_never_claim_a_satisfied_gate(self):
        for scenario in SERVER.SCENARIOS:
            for event in SERVER.simulate({"scenario": scenario})["events"]:
                if "boot_chain" in event:
                    self.assertFalse(event["boot_chain"]["authentic_gate_satisfied"], (scenario, event))

    def test_workbench_copy_matches_research_model(self):
        copy_path = ROOT / "apps/bc250-cloud/python/data/psp-boot-chain.json"
        self.assertEqual(copy_path.read_bytes(), MODEL_TEXT.encode("utf-8"))

    def test_parsed_metadata_cannot_satisfy_a_gate(self):
        doc = synthetic_chain()
        gate = doc["stages"][1]["authentic_gate"]
        gate["satisfied"] = True
        self.assertTrue(errors(doc))  # no observation at all
        gate["observations"] = [{**self.physical_observation(), "origin": "parsed_image_metadata"}]
        self.assertTrue(errors(doc))
        gate["current_basis"] = "firmware_execution"
        gate["observations"] = [self.physical_observation()]
        self.assertTrue(errors(doc))

    def test_gate_accepts_only_a_physical_observation_shape(self):
        doc = synthetic_chain()
        gate = doc["stages"][1]["authentic_gate"]
        gate["satisfied"] = True
        gate["observations"] = [self.physical_observation()]
        self.assertEqual(errors(doc), [])


class GraphTests(unittest.TestCase):
    stage_ids = [s["id"] for s in MODEL["stages"]]
    edges = MODEL["edges"]

    def test_ids_are_unique(self):
        for key in ("entries", "stages", "edges", "discrepancies"):
            ids = [item["id"] for item in MODEL[key]]
            self.assertEqual(len(ids), len(set(ids)), key)

    def test_graph_is_acyclic_with_one_root(self):
        self.assertIsNotNone(topological_order(self.stage_ids, self.edges))
        roots = [s["id"] for s in MODEL["stages"] if not s["predecessors"]]
        self.assertEqual(roots, ["onchip-bootrom"])

    def test_cycle_detection_works(self):
        cyclic = copy.deepcopy(self.edges) + [{"from": "host-agesa-dxe", "to": "onchip-bootrom"}]
        self.assertIsNone(topological_order(self.stage_ids, cyclic))

    def test_every_edge_has_source_and_grade(self):
        for edge in self.edges:
            self.assertIn(edge["grade"], GRADES, edge["id"])
            self.assertTrue(edge["sources"], edge["id"])
            for citation in edge["sources"]:
                self.assertIn(citation["source"], MODEL["sources"], edge["id"])

    def test_edges_connect_known_stages(self):
        for edge in self.edges:
            self.assertIn(edge["from"], self.stage_ids, edge["id"])
            self.assertIn(edge["to"], self.stage_ids, edge["id"])
            self.assertNotEqual(edge["from"], edge["to"], edge["id"])

    def test_stage_neighbours_match_edges(self):
        for stage in MODEL["stages"]:
            self.assertEqual(stage["predecessors"],
                             sorted({e["from"] for e in self.edges if e["to"] == stage["id"]}), stage["id"])
            self.assertEqual(stage["successors"],
                             sorted({e["to"] for e in self.edges if e["from"] == stage["id"]}), stage["id"])

    def test_unordered_psp_stages_are_not_given_an_order(self):
        """No pinned source orders these three; the model must leave them mutually unreachable."""
        siblings = ("psp-secure-os", "smu-firmware-load", "abl-silicon-init")
        for a in siblings:
            for b in siblings:
                if a != b:
                    self.assertNotIn(b, reachable(a, self.edges), f"{a} -> {b}")
        self.assertIn("boot-order-siblings", {d["id"] for d in MODEL["discrepancies"]})
        declared = {frozenset(u["stages"]) for u in MODEL["unknown_edges"]}
        for i, a in enumerate(siblings):
            for b in siblings[i + 1:]:
                self.assertIn(frozenset((a, b)), declared, f"{a} ? {b}")

    def test_unknown_edges_are_explicit_and_resolve(self):
        discrepancies = {d["id"] for d in MODEL["discrepancies"]}
        asserted = {frozenset((e["from"], e["to"])) for e in self.edges}
        ids = [u["id"] for u in MODEL["unknown_edges"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & {e["id"] for e in self.edges})
        for unknown in MODEL["unknown_edges"]:
            for stage in unknown["stages"]:
                self.assertIn(stage, self.stage_ids, unknown["id"])
            self.assertIn(unknown["discrepancy"], discrepancies, unknown["id"])
            if unknown["discrepancy"] == "boot-order-siblings":
                self.assertNotIn(frozenset(unknown["stages"]), asserted, unknown["id"])

    def test_every_stage_names_artifact_and_interface(self):
        for stage in MODEL["stages"]:
            self.assertTrue(stage["artifacts"], stage["id"])
            self.assertTrue(stage["interfaces"], stage["id"])
            artifact_entries = {a["ref"] for a in stage["artifacts"] if a["kind"] == "directory_entry"}
            self.assertEqual(artifact_entries, {r["entry"] for r in stage["entries"]}, stage["id"])
            for item in stage["artifacts"] + stage["interfaces"]:
                self.assertIn(item["source"], MODEL["sources"], stage["id"])
                if "grade" in item:
                    self.assertIn(item["grade"], GRADES, stage["id"])


class ProvenanceTests(unittest.TestCase):
    entries = {e["id"]: e for e in MODEL["entries"]}

    def test_every_p3_directory_entry_is_modeled_once(self):
        expected = {f"psp-0x{t:02x}" for t in P3_PSP_TYPES} | {f"bhd-0x{t:02x}" for t in P3_BHD_TYPES}
        self.assertEqual(set(self.entries), expected)

    def test_every_entry_is_placed_or_explicitly_unassigned(self):
        placed = {ref["entry"] for s in MODEL["stages"] for ref in s["entries"]}
        unassigned = {u["entry"] for u in MODEL["unassigned_entries"]}
        self.assertEqual(placed & unassigned, set())
        self.assertEqual(placed | unassigned, set(self.entries))

    def test_all_references_resolve(self):
        sources = MODEL["sources"]
        for entry in MODEL["entries"]:
            self.assertIn(entry["role_claim"]["source"], sources, entry["id"])
            self.assertIn(entry["header"]["source"], sources, entry["id"])
            for name in entry["names"]:
                self.assertIn(name["source"], sources, entry["id"])
        for stage in MODEL["stages"]:
            for ref in stage["entries"]:
                self.assertIn(ref["entry"], self.entries, stage["id"])
                self.assertIn(ref["source"], sources, stage["id"])
        for item in MODEL["discrepancies"]:
            for ref in item["entries"]:
                self.assertIn(ref, self.entries, item["id"])
            for claim in item["claims"]:
                self.assertIn(claim["source"], sources, item["id"])
        for item in MODEL["unassigned_entries"]:
            self.assertIn(item["entry"], self.entries)

    def test_bootloader_header_disagreement_is_unknown(self):
        loader = self.entries["psp-0x01"]
        self.assertEqual(loader["header"]["status"], "UNKNOWN")
        self.assertEqual(loader["content_status"], "UNKNOWN")
        self.assertIsNone(loader["header"]["version"])
        disc = {d["id"]: d for d in MODEL["discrepancies"]}["bootloader-header"]
        self.assertEqual(disc["status"], "UNKNOWN")

    def test_signed_psp_payloads_are_unknown(self):
        for entry in MODEL["entries"]:
            if entry["directory"] == "$PSP":
                self.assertEqual(entry["content_status"], "UNKNOWN", entry["id"])

    def test_no_firmware_bytes_or_key_material(self):
        allowed = {img["sha256"] for img in MODEL["image_scope"]["images"]}
        allowed |= {s["sha256"] for s in MODEL["sources"].values() if "sha256" in s}
        allowed |= {s["revision"] for s in MODEL["sources"].values()}
        for run in re.findall(r"[0-9a-fA-F]{16,}", MODEL_TEXT):
            self.assertIn(run.lower(), allowed, run)
        self.assertNotIn("key_id", MODEL_TEXT)


if __name__ == "__main__":
    unittest.main()
