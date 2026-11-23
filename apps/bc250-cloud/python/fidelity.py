"""Read-only view of the virtual Robin fidelity gates for the workbench (VIRT-010).

Loads a bundled copy of research/virt/fidelity-gates.json and of the VIRT-005 negative
records it cites (data/virt/), checks with the standard library the rules the workbench
relies on (the full JSON Schema and cross-reference tests run in the repository), and
serves levels L1 to L4, gates with evidence links, report categories, milestones and the
negative experiments. Nothing is computed or simulated; no trace hash or state changes.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re

DATA_DIR = Path(__file__).resolve().parent / "data" / "virt"
GATES_PATH = DATA_DIR / "fidelity-gates.json"
NEGATIVE_DIR = DATA_DIR / "negative"
REPO_URL = "https://github.com/zachshallbetter/bc250-platform/blob"
LEVEL_STATUSES = ("reached", "partial", "not_yet_validated", "out_of_scope")
GATE_STATUSES = ("met", "partial", "not_met", "blocked_on_board", "out_of_scope")
CATEGORY_STATUSES = ("met", "partial", "not_met")
DECISIONS = ("go", "blocked", "no_go")
DATASET_KINDS = frozenset(("calibration_samples", "held_out_validation"))
PHYSICAL = DATASET_KINDS | {"physical_observation"}


class FidelityError(ValueError):
    """The bundled gates or records break a rule the workbench depends on."""


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise FidelityError(message)


def physical_evidence_problem(required, evidence):
    """Check physical evidence roles and provenance before promoting a gate."""
    required = PHYSICAL.intersection(required)
    datasets = {}
    for kind in sorted(required & DATASET_KINDS):
        datasets[kind] = [
            art for art in evidence
            if art["kind"] == kind
            and all(isinstance(art.get(field), str) and art[field].strip()
                    for field in ("path", "sha256", "board_fingerprint"))
            and re.fullmatch(r"[0-9a-f]{64}", art["sha256"])
        ]
        if not datasets[kind]:
            return f"missing pinned physical evidence of kind {kind} with a board fingerprint"
    if len(datasets) == 2 and not any(
        calibration["board_fingerprint"] == validation["board_fingerprint"]
        and calibration["path"] != validation["path"]
        and calibration["sha256"] != validation["sha256"]
        for calibration in datasets["calibration_samples"]
        for validation in datasets["held_out_validation"]
    ):
        return "calibration and held-out validation need distinct physical datasets from the same board"
    if "physical_observation" in required and not any(art["kind"] in PHYSICAL for art in evidence):
        return "physical gate met without physical evidence"
    return None


def validate(doc: object, negative_records: dict) -> dict:
    """``negative_records`` maps record file name to its raw bytes."""
    _require(isinstance(doc, dict) and doc.get("gates_kind") == "bc250_virtual_robin_fidelity_gates"
             and doc.get("schema_version") == "0.1", "not a v0.1 fidelity-gates record")
    claims = doc.get("claims") or {}
    for key in ("one_to_one_claimed", "cycle_accurate_claimed", "hardware_fidelity_claimed"):
        _require(claims.get(key) is False, f"{key} must be false")
    artifacts = doc.get("artifacts")
    _require(isinstance(artifacts, dict) and artifacts, "artifacts missing")
    for level in doc.get("levels", []):
        _require(level.get("status") in LEVEL_STATUSES, f"{level.get('id')}: unknown level status")
        for gate in level.get("gates", []):
            gid = gate.get("id")
            _require(gate.get("status") in GATE_STATUSES, f"{gid}: unknown gate status")
            refs = gate.get("evidence", [])
            for ref in refs:
                _require(ref in artifacts, f"{gid}: unknown artifact {ref}")
            kinds = {artifacts[r]["kind"] for r in refs}
            if gate["status"] in ("met", "partial"):
                _require(bool(refs), f"{gid}: {gate['status']} without evidence")
                _require(kinds != {"negative_record"}, f"{gid}: negative records alone cannot meet a gate")
            if gate["status"] == "met":
                problem = physical_evidence_problem(gate.get("evidence_required", []), [artifacts[r] for r in refs])
                if problem:
                    raise FidelityError(f"{gid}: {problem}")
        if level["status"] == "reached":
            _require(all(g["status"] == "met" for g in level["gates"] if g.get("in_scope")),
                     f"{level['id']}: reached with an in-scope gate not met")
    for cat in doc.get("report_categories", []):
        _require(cat.get("status") in CATEGORY_STATUSES, f"{cat.get('id')}: unknown category status")
    for ms in doc.get("milestones", []):
        _require(ms.get("decision") in DECISIONS, f"{ms.get('id')}: unknown decision")
        if ms["decision"] == "go":
            _require(ms.get("justified_by") == "existing_source_evidence" and ms.get("evidence"),
                     f"{ms['id']}: go must rest on existing evidence")
    negatives = doc.get("negative_experiments")
    _require(isinstance(negatives, list) and negatives, "negative_experiments missing")
    for neg in negatives:
        art = artifacts.get(neg.get("record"))
        _require(art is not None and art.get("kind") == "negative_record", f"{neg.get('id')}: record is not a negative record")
        name = Path(art["path"]).name
        raw = negative_records.get(name)
        _require(raw is not None, f"{neg['id']}: bundled record {name} missing")
        _require(hashlib.sha256(raw).hexdigest() == art["sha256"],
                 f"{neg['id']}: bundled record does not match its pinned SHA-256")
        record = json.loads(raw)
        _require(record.get("passed") is False, f"{neg['id']}: a negative record must not pass")
        codes = {d.get("code") for d in record.get("diagnostics", [])}
        _require(set(neg.get("codes", [])) <= codes, f"{neg['id']}: listed codes are not in the record")
    return doc


def load(gates_path: Path = GATES_PATH, negative_dir: Path = NEGATIVE_DIR) -> "Fidelity":
    raw = Path(gates_path).read_bytes()
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise FidelityError(f"invalid JSON ({exc.msg})") from None
    records = {p.name: p.read_bytes() for p in Path(negative_dir).glob("*.json")}
    return Fidelity(validate(doc, records), hashlib.sha256(raw).hexdigest(), records)


class Fidelity:
    def __init__(self, doc: dict, sha256: str, records: dict):
        self._doc, self.sha256, self._records = doc, sha256, records

    def _evidence(self, refs: list) -> list:
        arts = self._doc["artifacts"]
        return [{"id": r, "path": arts[r]["path"], "sha256": arts[r]["sha256"], "kind": arts[r]["kind"],
                 "issue": arts[r].get("issue"), "note": arts[r].get("note"),
                 "link": f"{REPO_URL}/main/{arts[r]['path']}"} for r in refs]

    def view(self) -> dict:
        doc = self._doc
        levels = []
        for level in doc["levels"]:
            gates = [{**{k: copy.deepcopy(g[k]) for k in ("id", "statement", "evidence_required", "status",
                                                          "blocked_on", "in_scope", "notes")},
                      "evidence": self._evidence(g["evidence"])} for g in level["gates"]]
            levels.append({k: level[k] for k in ("id", "name", "status", "scope")} | {"gates": gates})
        negatives = []
        for neg in doc["negative_experiments"]:
            art = doc["artifacts"][neg["record"]]
            record = json.loads(self._records[Path(art["path"]).name])
            negatives.append({
                "id": neg["id"], "record": self._evidence([neg["record"]])[0], "codes": list(neg["codes"]),
                "trace_schema": neg["trace_schema"], "trace_integrity": neg["trace_integrity"],
                "record_sha256_matches_pin": True, "passed": record["passed"],
                "normalized_hash": record.get("normalized_hash"), "runs": len(record.get("runs", [])),
                "diagnostics": [{"code": d.get("code"), "message": d.get("message")} for d in record.get("diagnostics", [])],
                "label": record.get("label"),
            })
        return {
            "mode": "MODEL_ONLY", "issue": doc["issue"], "as_of": doc["as_of"], "base_commit": doc["base_commit"],
            "record": {"path": "research/virt/fidelity-gates.json", "bundled_sha256": self.sha256},
            "claims": copy.deepcopy(doc["claims"]), "levels": levels,
            "report_categories": [{**{k: c[k] for k in ("id", "status", "note")}, "evidence": self._evidence(c["evidence"])}
                                  for c in doc["report_categories"]],
            "milestones": [{**{k: m[k] for k in ("id", "model", "decision", "justified_by", "criterion")},
                            "evidence": self._evidence(m["evidence"])} for m in doc["milestones"]],
            "negative_experiments": negatives,
            "workbench_surfacing": copy.deepcopy(doc["workbench_surfacing"]),
            "limitations": list(doc["limitations"]),
            "physical_board_connected": False,
        }
