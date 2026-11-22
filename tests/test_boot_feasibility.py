"""VIRT-004 boot-dependency graph and offline feasibility report.

Metadata-only: no firmware is parsed, executed or fetched here.
"""
import copy
import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/boot-feasibility.schema.json").read_text(encoding="utf-8"))
REPORT = json.loads((ROOT / "research/virt/boot-feasibility.json").read_text(encoding="utf-8"))
CHAIN_PATH = ROOT / "research/firmware/psp-boot-chain.json"
CHAIN = json.loads(CHAIN_PATH.read_text(encoding="utf-8"))

SERVER_DIR = ROOT / "apps/bc250-cloud/python"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))
_spec = importlib.util.spec_from_file_location("bc250_server_v4", SERVER_DIR / "server.py")
SERVER = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SERVER)


def errors(document):
    return list(Draft202012Validator(SCHEMA).iter_errors(document))


def entry(stage_id, doc=REPORT):
    return next(f for f in doc["feasibility"] if f["stage"] == stage_id)


def processors(doc=REPORT):
    out = {s["id"]: s["processor"] for s in CHAIN["stages"]}
    out.update({s["id"]: s["processor"] for s in doc["extension_stages"]})
    return out


def authentic_gate_ok(feasibility_entry, doc=REPORT):
    """A stage counts as executed only with a trace bound to one of its own acquired artifacts
    and reported by a project source. Simulator events and parsed metadata never qualify."""
    evidence = feasibility_entry["execution_evidence"]
    if not evidence["instruction_level_proof"] or evidence["basis"] != "emulated_instruction_trace":
        return False
    artifact_hashes = {a["sha256"] for a in feasibility_entry["artifacts"] if a["acquired"]}
    for trace in evidence["traces"]:
        src = doc["sources"].get(trace.get("source"))
        if src is None or src["kind"] != "project_reproduced" or trace.get("payload_sha256") not in artifact_hashes:
            return False
    return bool(evidence["traces"])


class SchemaTests(unittest.TestCase):
    def test_schema_is_valid_and_report_validates(self):
        Draft202012Validator.check_schema(SCHEMA)
        self.assertEqual(errors(REPORT), [])

    def test_no_bootability_or_psp_smu_execution_claim(self):
        for key in ("rom_bootable_claimed", "whole_boot_runnable", "psp_or_smu_execution_claimed"):
            doc = copy.deepcopy(REPORT)
            doc[key] = True
            self.assertTrue(errors(doc), key)

    def test_runnable_requires_instruction_level_proof(self):
        doc = copy.deepcopy(REPORT)
        target = entry("psp-bootloader", doc)
        target["classification"] = "runnable_isolated"
        self.assertTrue(errors(doc))
        target["execution_evidence"]["instruction_level_proof"] = True
        self.assertTrue(errors(doc))  # basis is still parsed_metadata, and no trace

    def test_parsed_metadata_is_never_execution(self):
        doc = copy.deepcopy(REPORT)
        target = entry("x86-reset-release", doc)
        target["execution_evidence"]["traces"] = [copy.deepcopy(entry("pei-nct6686d-init")["execution_evidence"]["traces"][0])]
        self.assertTrue(errors(doc))
        doc = copy.deepcopy(REPORT)
        doc["parsed_artifacts"][0]["executed"] = True
        self.assertTrue(errors(doc))
        for item in REPORT["parsed_artifacts"]:
            self.assertFalse(item["executed"])
            self.assertEqual(item["basis"], "parsed_metadata")

    def test_acquired_artifact_needs_hash(self):
        doc = copy.deepcopy(REPORT)
        entry("pei-fantuning", doc)["artifacts"][0]["sha256"] = None
        self.assertTrue(errors(doc))


class GraphTests(unittest.TestCase):
    chain_ids = {s["id"] for s in CHAIN["stages"]}
    ext_ids = {s["id"] for s in REPORT["extension_stages"]}

    def test_base_graph_is_the_committed_chain(self):
        self.assertEqual(REPORT["base_graph"]["sha256"], hashlib.sha256(CHAIN_PATH.read_bytes()).hexdigest())

    def test_extension_does_not_redefine_chain_stages(self):
        self.assertFalse(self.chain_ids & self.ext_ids)

    def test_every_stage_has_one_feasibility_record(self):
        stages = [f["stage"] for f in REPORT["feasibility"]]
        self.assertEqual(len(stages), len(set(stages)))
        self.assertEqual(set(stages), self.chain_ids | self.ext_ids)
        for f in REPORT["feasibility"]:
            expected = "psp-boot-chain" if f["stage"] in self.chain_ids else "extension"
            self.assertEqual(f["origin_graph"], expected, f["stage"])

    def test_combined_graph_is_acyclic_and_resolves(self):
        nodes = self.chain_ids | self.ext_ids
        edges = [(e["from"], e["to"]) for e in CHAIN["edges"] + REPORT["extension_edges"]]
        for a, b in edges:
            self.assertIn(a, nodes)
            self.assertIn(b, nodes)
        incoming = {n: sum(b == n for _, b in edges) for n in nodes}
        ready = [n for n, c in incoming.items() if c == 0]
        seen = 0
        while ready:
            node = ready.pop()
            seen += 1
            for a, b in edges:
                if a == node:
                    incoming[b] -= 1
                    if incoming[b] == 0:
                        ready.append(b)
        self.assertEqual(seen, len(nodes))
        for stage in REPORT["extension_stages"]:
            if stage["parent"] is not None:
                self.assertIn(stage["parent"], nodes)

    def test_unknown_edges_are_explicit_and_resolve(self):
        nodes = self.chain_ids | self.ext_ids
        unknown = CHAIN["unknown_edges"] + REPORT["extension_unknown_edges"]
        self.assertTrue(REPORT["extension_unknown_edges"])
        for u in unknown:
            for stage in u["stages"]:
                self.assertIn(stage, nodes, u["id"])

    def test_every_stage_links_artifact_and_interface(self):
        chain_interfaces = {s["id"]: s["interfaces"] for s in CHAIN["stages"]}
        ext = {s["id"]: s for s in REPORT["extension_stages"]}
        for f in REPORT["feasibility"]:
            self.assertTrue(f["artifacts"], f["stage"])
            interfaces = chain_interfaces.get(f["stage"]) or ext[f["stage"]]["interfaces"]
            self.assertTrue(interfaces, f["stage"])

    def test_edges_have_source_and_grade(self):
        for e in REPORT["extension_edges"]:
            self.assertIn(e["grade"], ("code_found", "documented", "source_claimed", "hypothesis"))
            for s in e["sources"]:
                self.assertIn(s["source"], REPORT["sources"], e["id"])


class FeasibilityTests(unittest.TestCase):
    def test_psp_and_smu_stages_are_never_runnable(self):
        for stage, proc in processors().items():
            f = entry(stage)
            if proc in ("psp", "smu"):
                self.assertNotEqual(f["classification"], "runnable_isolated", stage)
                self.assertFalse(f["execution_evidence"]["instruction_level_proof"], stage)

    def test_runnable_stages_pass_the_authentic_gate(self):
        runnable = [f for f in REPORT["feasibility"] if f["classification"] == "runnable_isolated"]
        self.assertEqual({f["stage"] for f in runnable}, {"pei-nct6686d-init", "pei-fantuning"})
        for f in runnable:
            self.assertTrue(authentic_gate_ok(f), f["stage"])

    def test_no_other_stage_passes_the_authentic_gate(self):
        for f in REPORT["feasibility"]:
            if f["classification"] != "runnable_isolated":
                self.assertFalse(authentic_gate_ok(f), f["stage"])

    def test_synthetic_firmware_ready_cannot_pass_an_authentic_gate(self):
        run = SERVER.simulate({"scenario": "nominal_boot"})
        legacy = {"tick": 2, "component": "BIOS_A1", "event": "firmware_ready", "detail": "Synthetic."}
        disguised = {"run": "firmware_ready", "trace_sha256": run["trace_sha256"],
                     "payload_sha256": run["trace_sha256"], "emulator": "synthetic", "source": "simulator"}
        stage_events = [e for e in run["events"] if e["event"] == "boot_stage_modeled"]
        for stage in ("x86-reset-release", "psp-bootloader", "host-agesa-pei"):
            for fake in [legacy, disguised] + stage_events:
                doc = copy.deepcopy(REPORT)
                target = entry(stage, doc)
                target["classification"] = "runnable_isolated"
                target["execution_evidence"] = {"basis": "emulated_instruction_trace", "instruction_level_proof": True, "traces": [fake]}
                rejected = bool(errors(doc)) or not authentic_gate_ok(target, doc)
                self.assertTrue(rejected, (stage, fake.get("event") or fake.get("run")))

    def test_every_record_names_reason_legal_and_next_evidence(self):
        for f in REPORT["feasibility"]:
            for key in ("reason", "legal_constraints", "next_evidence"):
                self.assertTrue(f[key].strip(), (f["stage"], key))

    def test_acquired_hashes_match_the_chain_entries(self):
        export = json.loads((ROOT / "apps/bc250-cloud/python/profiles/stock-p3.00.json").read_text())
        hashes = {}
        for d in export["amd_layout"]["directories"]:
            prefix = "psp" if d["signature"] == "$PSP" else "bhd"
            for e in d["entries"]:
                hashes[f"{prefix}-0x{e['type']:02x}"] = e["sha256"]
        for f in REPORT["feasibility"]:
            for a in f["artifacts"]:
                if a["kind"] == "directory_entry":
                    self.assertEqual(a["sha256"], hashes[a["ref"]], (f["stage"], a["ref"]))


if __name__ == "__main__":
    unittest.main()
