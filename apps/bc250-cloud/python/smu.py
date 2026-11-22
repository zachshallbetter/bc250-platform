"""Read-only access to the source-qualified BC-250 SMU model for the synthetic workbench.

The model (research/firmware/smu-model.json, schema schemas/smu-model.schema.json) records
what pinned sources say about the SMU message interface, power states, clock domains and
limits, each with an evidence grade. This module loads a bundled copy, checks the
invariants the workbench relies on with the standard library (the full JSON Schema runs
in the repository tests), and answers queries from memory. It sends no message, opens no
device, socket or file other than the model, and never presents a record as verified.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

DEFAULT_MODEL_PATH = Path(__file__).resolve().parent / "models" / "smu-model.json"
MAX_MODEL_BYTES = 4 * 1024 * 1024
# Strongest first. None of these is a verification level; see docs/EVIDENCE-CONTRACT.md.
GRADES = ("code_found", "documented", "source_claimed", "hypothesis")
CLASSIFICATION = {"origin": "derived_analysis", "verification": "unverified",
                  "availability": "not_assessed", "risk_level": "L0"}
RECORD_LISTS = ("firmware_entries", "interfaces", "response_codes", "messages", "features",
                "clock_domains", "power_states", "limits", "telemetry")
BLOCKING_HAZARDS = frozenset(("arbitrary_smn_write", "reported_hang", "gated_secure_access"))
ID_RE = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)+$")
MESSAGE_ID_RE = re.compile(r"^0x[0-9A-F]{2}$")


class SmuModelError(ValueError):
    """The model file is malformed or claims more than the workbench allows."""


class SmuQueryError(ValueError):
    """A query names something the model does not contain."""


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise SmuModelError(message)


def _check_claims(claims: object, sources: dict, where: str) -> None:
    _require(isinstance(claims, list) and claims, f"{where}: needs at least one claim")
    for claim in claims:
        _require(isinstance(claim, dict), f"{where}: claim must be an object")
        _require(claim.get("grade") in GRADES, f"{where}: unknown grade {claim.get('grade')!r}")
        _require(claim.get("source") in sources, f"{where}: unknown source {claim.get('source')!r}")
        _require(isinstance(claim.get("locator"), str) and claim["locator"],
                 f"{where}: claim locator missing")
        _require(isinstance(claim.get("statement"), str) and claim["statement"],
                 f"{where}: claim statement missing")


def validate_model(doc: object, origin: str = "smu model") -> dict:
    """Invariants the workbench depends on. Raises SmuModelError on the first violation."""
    _require(isinstance(doc, dict), f"{origin}: model must be an object")
    _require(doc.get("model_id") == "bc250-smu-model" and doc.get("schema_version") == 1,
             f"{origin}: not a version 1 SMU model")
    _require(doc.get("hardware_access") == "none", f"{origin}: hardware_access must be none")
    _require(doc.get("power_behavior_verified") is False, f"{origin}: power behavior must stay unverified")
    _require(doc.get("classification") == CLASSIFICATION,
             f"{origin}: classification must be derived_analysis/unverified/not_assessed/L0")
    sources = doc.get("sources")
    _require(isinstance(sources, dict) and sources, f"{origin}: sources missing")
    seen = set()
    for name in RECORD_LISTS:
        records = doc.get(name)
        _require(isinstance(records, list), f"{origin}: {name} missing")
        for record in records:
            rid = record.get("id") if isinstance(record, dict) else None
            _require(isinstance(rid, str) and ID_RE.match(rid) is not None, f"{origin}: {name} record id malformed")
            _require(rid not in seen, f"{origin}: duplicate id {rid}")
            seen.add(rid)
            _check_claims(record.get("claims"), sources, f"{origin}: {rid}")
    for interface in doc["interfaces"]:
        _require(interface.get("access_in_this_project") == "none",
                 f"{origin}: {interface['id']} must grant no access")
    interface_ids = {i["id"] for i in doc["interfaces"]}
    for msg in doc["messages"]:
        mid = msg["id"]
        _require(msg.get("interface") in interface_ids, f"{origin}: {mid} names an unknown interface")
        _require(isinstance(msg.get("message_id"), str) and MESSAGE_ID_RE.match(msg["message_id"]) is not None,
                 f"{origin}: {mid} message_id malformed")
        _require(msg.get("simulator_response") in ("source_defined", "unmodeled"),
                 f"{origin}: {mid} simulator_response unknown")
        hazards = msg.get("hazards")
        _require(isinstance(hazards, list), f"{origin}: {mid} hazards missing")
        if BLOCKING_HAZARDS.intersection(hazards):
            _require(msg["simulator_response"] == "unmodeled",
                     f"{origin}: {mid} is hazard-flagged and may not have a modeled response")
    target = doc.get("target_firmware")
    _require(target in {f["id"] for f in doc["firmware_entries"]}, f"{origin}: target_firmware unknown")
    disagreements = doc.get("disagreements")
    _require(isinstance(disagreements, list), f"{origin}: disagreements missing")
    for dis in disagreements:
        _require(isinstance(dis, dict) and isinstance(dis.get("id"), str), f"{origin}: disagreement malformed")
        positions = dis.get("positions")
        _require(isinstance(positions, list) and len(positions) >= 2,
                 f"{origin}: {dis.get('id')} needs at least two positions")
        _check_claims(positions, sources, f"{origin}: {dis['id']}")
    return doc


def load_model(path: Path | str = DEFAULT_MODEL_PATH) -> "SmuModel":
    path = Path(path)
    data = path.read_bytes()
    _require(len(data) <= MAX_MODEL_BYTES, f"{path.name}: model exceeds {MAX_MODEL_BYTES} bytes")
    try:
        doc = json.loads(data)
    except json.JSONDecodeError as exc:
        raise SmuModelError(f"{path.name}: invalid JSON ({exc.msg})") from None
    return SmuModel(validate_model(doc, path.name))


def grade_summary(claims: list) -> dict:
    """Grades present on a record, strongest first. Not a verification level."""
    present = {c["grade"] for c in claims}
    grades = [g for g in GRADES if g in present]
    return {"grades": grades, "strongest": grades[0]}


class SmuModel:
    """In-memory, read-only view. Every result is a copy; callers cannot alter the model."""

    def __init__(self, doc: dict):
        self._doc = doc
        self._by_id = {r["id"]: r for name in RECORD_LISTS for r in doc[name]}
        self._disputes = {}
        for dis in doc["disagreements"]:
            for record_id in self._related_ids(dis):
                self._disputes.setdefault(record_id, []).append(dis["id"])

    def _related_ids(self, dis: dict) -> list:
        doc = self._doc
        targets = {
            "dis.version_notation": [f["id"] for f in doc["firmware_entries"]],
            "dis.table_firmware_build": [f["id"] for f in doc["firmware_entries"]],
            "dis.second_smu_slot": [f["id"] for f in doc["firmware_entries"]],
            "dis.q0_0x2e": ["msg.q0.0x2e"],
            "dis.queue_count": [i["id"] for i in doc["interfaces"] if i["id"].startswith("if.smu_q")],
            "dis.secure_group": [f"msg.q3.0x{n:02x}" for n in range(0x27, 0x30)],
            "dis.q2_transfer_hang": ["msg.q2.0x11", "msg.q2.0x12"],
            "dis.vclk_dclk_source": ["clk.vclk", "clk.dclk"],
            "dis.core_count": ["limit.core_count", "clk.cclk"],
            "dis.feature_state": [f["id"] for f in doc["features"]] + ["msg.q0.0x3d"],
            "dis.pstate_provenance": ["ps.cpu.acpi_pss"],
        }
        return [i for i in targets.get(dis["id"], []) if i in self._by_id]

    def _view(self, record: dict, fields: tuple) -> dict:
        out = {k: copy.deepcopy(record[k]) for k in fields if k in record}
        out["evidence"] = grade_summary(record["claims"])
        out["claims"] = copy.deepcopy(record["claims"])
        out["disagreements"] = list(self._disputes.get(record["id"], []))
        return out

    def summary(self) -> dict:
        doc = self._doc
        return {
            "model_id": doc["model_id"], "schema_version": doc["schema_version"], "as_of": doc["as_of"],
            "issue": doc["issue"], "classification": dict(doc["classification"]),
            "hardware_access": doc["hardware_access"], "power_behavior_verified": doc["power_behavior_verified"],
            "target_firmware": doc["target_firmware"],
            "counts": {name: len(doc[name]) for name in RECORD_LISTS + ("disagreements",)},
            "grade_definitions": dict(doc["grade_definitions"]),
        }

    def power_states(self, domain: str | None = None) -> list:
        fields = ("id", "domain", "kind", "provenance", "levels")
        states = [s for s in self._doc["power_states"] if domain is None or s["domain"] == domain]
        if domain is not None and not states:
            raise SmuQueryError(f"no power states for domain {domain!r}")
        return [self._view(s, fields) for s in states]

    def clock_domains(self) -> list:
        fields = ("id", "name", "units", "min", "max", "settable_via")
        return [self._view(c, fields) for c in self._doc["clock_domains"]]

    def interfaces(self) -> list:
        fields = ("id", "name", "registers", "access_in_this_project")
        return [self._view(i, fields) for i in self._doc["interfaces"]]

    def message_ids(self, interface: str | None = None) -> list:
        """Compact listing: one row per message, with its grade summary and hazards."""
        if interface is not None and interface not in {i["id"] for i in self._doc["interfaces"]}:
            raise SmuQueryError(f"unknown interface {interface!r}")
        rows = []
        for m in self._doc["messages"]:
            if interface is not None and m["interface"] != interface:
                continue
            rows.append({
                "id": m["id"], "interface": m["interface"], "message_id": m["message_id"],
                "names": [n["name"] for n in m["names"]], "kernel_mapped": m["kernel_mapped"],
                "effect": m["effect"], "effect_basis": m["effect_basis"], "hazards": list(m["hazards"]),
                "simulator_response": m["simulator_response"], "evidence": grade_summary(m["claims"]),
            })
        return rows

    def message(self, interface: str, message_id: str) -> dict:
        key = message_id.upper().replace("0X", "0x") if isinstance(message_id, str) else None
        for m in self._doc["messages"]:
            if m["interface"] == interface and m["message_id"] == key:
                return self._view(m, ("id", "interface", "message_id", "names", "kernel_mapped", "argument",
                                      "response", "effect", "effect_basis", "hazards", "simulator_response"))
        raise SmuQueryError(f"no message {message_id!r} on {interface!r}")

    def firmware_entries(self) -> list:
        fields = ("id", "image", "image_sha256", "directory", "entry_type", "source_name", "offset", "size",
                  "entry_sha256", "header_version_raw", "registry_artifact_id", "executing_slot")
        return [self._view(f, fields) for f in self._doc["firmware_entries"]]

    def limits(self) -> list:
        fields = ("id", "quantity", "units", "min", "max", "enforced_by")
        return [self._view(l, fields) for l in self._doc["limits"]]

    def disagreements(self) -> list:
        return copy.deepcopy(self._doc["disagreements"])
