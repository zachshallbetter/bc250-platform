#!/usr/bin/env python3
"""BC-250 cloud workbench: synthetic-only, bounded, Python standard-library HTTP.

This service never connects to the physical BC-250, runs user commands, modifies
firmware, or accepts hardware authorization. Public API results are MODEL_ONLY.
"""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs, urlsplit

import fidelity
import firmware
import history
import qemu_lab
import runs
import smu

MODEL_VERSION = "python-control-v0.4"
GENCAD_SHA = "decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8"
COMMUNITY_REV = "f4815845a768ed259693cc75282d6dca4660ba78"
MAX_BODY = 8192
SCENARIOS = (
    "nominal_boot", "power_good_timeout", "fan_tach_loss",
    "memory_training_failure", "flash_identity_conflict", "watchdog_timeout",
)
EXPECTED = {
    "nominal_boot": ("ready", "power_good", "fan_ok", "memory_trained"),
    "power_good_timeout": ("fault_detected", "safe_shutdown"),
    "fan_tach_loss": ("fault_detected", "safe_shutdown"),
    "memory_training_failure": ("fault_detected", "boot_blocked"),
    "flash_identity_conflict": ("review_required", "variants_preserved"),
    "watchdog_timeout": ("fault_detected", "safe_shutdown"),
}
# How a simulated outcome (event, final_state value or modeled assertion) is justified (LAB-014).
# None of these is a board observation.
OUTCOME_BASES = ("initial", "cited_stage", "synthetic_model", "synthetic_fault", "source_claims",
                 "model_rule", "not_modeled")
DEFAULT_FAULT_TICKS = {"power_good_timeout": 2, "fan_tach_loss": 6, "watchdog_timeout": 7}
CLAIMS = (
    ("U25", "AMD APU / graphics", "AMD Robin", None),
    ("BIOS_A1", "BIOS SPI flash", "Macronix MX25L12872FM2I-10G", "Winbond 25Q168JVSQ (literal community claim; possible typo)"),
    ("SIO1_R", "Super I/O firmware flash", "Macronix MX25V4035FM2I", "Macronix MX25L4006E"),
    ("UIO1", "fan and watchdog Super I/O", "Nuvoton NCT6686D(B)", None),
    ("PUA1", "core / graphics regulator", "Renesas ISL69247IRAZ-T-C51", None),
    ("PUIO1", "memory-I/O-labeled regulator", "Renesas ISL95712HRZ-T", "Community calls this a core supply PMIC"),
    ("PUA11/12/21/22/23/24", "power stages", "Renesas ISL99360FRZ-T", None),
    ("U27/29/31/33/37/39/41/43", "GDDR6 packages", "Micron MT61K512M32KPA-14:C", None),
    ("SU1", "platform I/O FCH", "AMD Bolton-D2H", None),
    ("U30", "ethernet controller", "Realtek RTL8111H", None),
    ("M2U2", "PCIe signal mux", "NXP CBTL04083B", None),
)
SCENE_TILES = (
    {"id": "home.games", "title": "Games", "kind": "game", "description": "Original placeholder game library; no installed titles detected."},
    {"id": "home.media", "title": "Media", "kind": "media", "description": "Synthetic media scene; no decoder or streaming backend."},
    {"id": "home.system", "title": "System", "kind": "system", "description": "Source-qualified hardware information, no controls."},
)
ACTIONS = frozenset(("navigate_left", "navigate_right", "confirm", "back"))
WEB_ROOT = Path(__file__).resolve().parent / "web"
# label -> firmware.FirmwareModel; loaded once at startup from BC250_FIRMWARE_PROFILE_DIR.
FIRMWARE: dict = {}
# Copy of research/firmware/psp-boot-chain.json (CAP-021); tests/test_psp_boot_chain.py keeps it identical.
BOOT_CHAIN_PATH = Path(__file__).resolve().parent / "data" / "psp-boot-chain.json"
GRADES = ("code_found", "documented", "source_claimed", "hypothesis")  # strongest first
# Virtual tick at which each boot-chain stage is reported. The graph does not order
# psp-secure-os, smu-firmware-load and abl-silicon-init against each other; this plan
# is one arbitrary order that respects every graph edge (checked at load).
STAGE_TICKS = {
    "onchip-bootrom": 2, "psp-bootloader": 2, "psp-secure-os": 2, "smu-firmware-load": 2,
    "abl-silicon-init": 4,
    "apob-handoff": 5, "x86-reset-release": 5, "host-agesa-pei": 5, "host-agesa-dxe": 5,
}


def load_boot_chain(path: Path = BOOT_CHAIN_PATH) -> dict:
    """Load the CAP-021 stage graph and fail closed on anything that would overstate it.

    Full JSON Schema validation runs in the repository tests; the runtime image is stdlib-only.
    """
    raw = path.read_bytes()
    doc = json.loads(raw)
    if (doc.get("schema_version"), doc.get("model_kind")) != ("0.1", "bc250_psp_boot_chain"):
        raise ValueError("unsupported boot-chain model")
    if doc.get("ordering_observed_on_board") is not False or doc.get("board_physically_validated") is not False:
        raise ValueError("boot-chain model must not claim board observation")
    stages = {s["id"]: s for s in doc["stages"]}
    if set(stages) != set(STAGE_TICKS):
        raise ValueError("boot-chain stages do not match the simulator tick plan")
    for stage in stages.values():
        if stage["status"] != "modeled_unverified":
            raise ValueError(f"stage {stage['id']} has unsupported status {stage['status']!r}")
        if stage["authentic_gate"]["satisfied"] is not False:
            raise ValueError("a synthetic boot model cannot carry a satisfied authentic-boot gate")
    entries = {e["id"]: e for e in doc["entries"]}
    for edge in doc["edges"]:
        if edge["from"] not in stages or edge["to"] not in stages:
            raise ValueError(f"edge {edge['id']} cites an unknown stage")
        if edge["grade"] not in GRADES:
            raise ValueError(f"edge {edge['id']} has unsupported grade {edge['grade']!r}")
        if not edge["sources"]:
            raise ValueError(f"edge {edge['id']} is missing a source")
        if STAGE_TICKS[edge["from"]] > STAGE_TICKS[edge["to"]]:
            raise ValueError(f"tick plan violates edge {edge['id']}")
    # Topological order (Kahn), ties broken by tick then stage id, so the order is deterministic.
    incoming = {s: sum(e["to"] == s for e in doc["edges"]) for s in stages}
    order = []
    while len(order) < len(stages):
        ready = sorted((s for s, n in incoming.items() if n == 0 and s not in order),
                       key=lambda s: (STAGE_TICKS[s], s))
        if not ready:
            raise ValueError("boot-chain graph has a cycle")
        order.append(ready[0])
        for edge in doc["edges"]:
            if edge["from"] == ready[0]:
                incoming[edge["to"]] -= 1
    for stage in stages.values():
        if any(r["entry"] not in entries for r in stage["entries"]):
            raise ValueError(f"stage {stage['id']} cites an unknown entry")
        if any(r["grade"] not in GRADES for r in stage["entries"] + stage["interfaces"]):
            raise ValueError(f"stage {stage['id']} cites an unsupported grade")
    siblings = {s for u in doc["unknown_edges"] if u["discrepancy"] == "boot-order-siblings" for s in u["stages"]}
    return {"doc": doc, "stages": stages, "entries": entries, "order": order, "siblings": siblings,
            "sha256": hashlib.sha256(raw).hexdigest()}


BOOT_CHAIN = load_boot_chain()
# Source-qualified SMU model (CAP-020), bundled at models/smu-model.json; loading refuses a
# model that grants access or claims verified power behavior.
SMU_MODEL = smu.load_model()
SMU_MODEL_SHA = hashlib.sha256(smu.DEFAULT_MODEL_PATH.read_bytes()).hexdigest()
SMU_STAGE = "smu-firmware-load"
SMU_INTERFACES = ("if.driver_mailbox", "if.smu_q0")
SMU_QUERY_PARAMS = frozenset(("interface",))
# Local-only generic QEMU lab (VIRT-009). Off unless BC250_QEMU_ENABLED=1 and a pinned image are present;
# the deployed image ships without the harness, so the lab reports itself unavailable there.
QEMU_LAB = qemu_lab.QemuLab()
# Virtual Robin fidelity gates (VIRT-010), bundled under data/virt/ with the negative records they cite.
FIDELITY = fidelity.load()
HISTORY = history.load()
RUNS = runs.RunLog()
LOOPBACK_CLIENTS = frozenset(("127.0.0.1", "::1", "::ffff:127.0.0.1"))


def loopback_client(host: str) -> bool:
    """QEMU runs may be started and inspected only on the machine running the lab."""
    return host in LOOPBACK_CLIENTS


def smu_citation() -> dict:
    """SMU model references for the synthetic SMU-load stage; nothing is sent or observed."""
    summary = SMU_MODEL.summary()
    entries = [{"id": f["id"], "entry_type": f["entry_type"], "offset": f["offset"],
                "header_version_raw": f["header_version_raw"], "executing_slot": f["executing_slot"],
                "evidence": smu.grade_summary(f["claims"]), "disagreements": f["disagreements"]}
               for f in SMU_MODEL.firmware_entries()]
    interfaces = [{"id": i["id"], "evidence": i["evidence"], "disagreements": i["disagreements"]}
                  for i in SMU_MODEL.interfaces() if i["id"] in SMU_INTERFACES]
    mapped = [{"id": m["id"], "message_id": m["message_id"], "names": m["names"],
               "simulator_response": m["simulator_response"], "evidence": m["evidence"]}
              for m in SMU_MODEL.message_ids("if.smu_q0") if m["kernel_mapped"]]
    return {
        "status": "modeled_unverified", "model": "models/smu-model.json", "target_firmware": summary["target_firmware"],
        "firmware_entries": entries, "interfaces": interfaces, "kernel_mapped_messages": mapped,
        "messages_sent": 0, "power_behavior_verified": False, "classification": summary["classification"],
    }


def stage_citation(stage_id: str, status: str = "modeled_unverified") -> dict:
    """Evidence attached to a synthetic boot-stage event; never an observation."""
    stage = BOOT_CHAIN["stages"][stage_id]
    doc = BOOT_CHAIN["doc"]
    incoming = [{"edge": e["id"], "from": e["from"], "relation": e["relation"], "grade": e["grade"],
                 "sources": sorted({c["source"] for c in e["sources"]})}
                for e in doc["edges"] if e["to"] == stage_id]
    weakest = max((GRADES.index(e["grade"]) for e in incoming), default=None)
    unknown_entries = sorted(r["entry"] for r in stage["entries"]
                             if BOOT_CHAIN["entries"][r["entry"]]["content_status"] == "UNKNOWN"
                             or BOOT_CHAIN["entries"][r["entry"]]["header"]["status"] == "UNKNOWN")
    citation = {
        "stage": stage_id, "status": status, "processor": stage["processor"],
        "entries": [{"entry": r["entry"], "grade": r["grade"]} for r in stage["entries"]],
        "artifacts": [a["ref"] for a in stage["artifacts"]],
        "interfaces": [{"name": i["name"], "grade": i["grade"]} for i in stage["interfaces"]],
        "incoming_edges": incoming,
        "weakest_incoming_grade": None if weakest is None else GRADES[weakest],
        "unknown_edges": sorted(u["id"] for u in doc["unknown_edges"] if stage_id in u["stages"]),
        "unknown_entries": unknown_entries,
        "authentic_gate_satisfied": False,
        "authentic_gate_requires": stage["authentic_gate"]["required_evidence"],
    }
    if stage_id in BOOT_CHAIN["siblings"]:
        citation["order_among_siblings"] = "arbitrary"
    return citation


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sha(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def evidence() -> dict:
    return {"origin": "synthetic_model", "verification": "unverified",
            "availability": "not_assessed", "risk_level": "L0"}


def component_catalog() -> list:
    return [{"designator": d, "role": r, "gencad_part": g, "community_part": c,
             "physical_identity_verified": False} for d, r, g, c in CLAIMS]


def validate_request(request: object) -> tuple:
    if not isinstance(request, dict):
        raise ValueError("request must be a JSON object")
    if set(request) - {"scenario", "variant_profile", "max_ticks", "fault_tick"}:
        raise ValueError("unsupported request field; physical targets are not permitted")
    scenario = request.get("scenario")
    if scenario not in SCENARIOS:
        raise ValueError("scenario is not on the synthetic allowlist")
    variant = request.get("variant_profile", "gencad")
    if variant not in ("gencad", "community"):
        raise ValueError("unknown source variant profile")
    ticks = request.get("max_ticks", 12)
    fault_tick = request.get("fault_tick", DEFAULT_FAULT_TICKS.get(scenario, 8))
    if type(ticks) is not int or not 1 <= ticks <= 32:
        raise ValueError("max_ticks must be an integer between 1 and 32")
    if type(fault_tick) is not int or not 1 <= fault_tick <= 32:
        raise ValueError("fault_tick must be an integer between 1 and 32")
    if scenario == "fan_tach_loss" and fault_tick < 3:
        raise ValueError("fan tach loss is only modeled after tick 2")
    if scenario == "watchdog_timeout" and fault_tick < 5:
        raise ValueError("watchdog timeout is only modeled after tick 4")
    if scenario == "power_good_timeout" and fault_tick < 2:
        raise ValueError("power-good timeout is only modeled after tick 1")
    if scenario in ("memory_training_failure", "flash_identity_conflict") and "fault_tick" in request:
        raise ValueError("this startup fault uses a fixed tick")
    return scenario, variant, ticks, fault_tick


def simulate(request: object) -> dict:
    scenario, variant, max_ticks, fault_tick = validate_request(request)
    state = {"system": "starting", "rails": "off", "firmware": "unknown",
             "fan": "unknown", "memory": "unknown", "apu": "unknown"}
    events, observed = [], set()
    state_basis = {key: {"basis": "initial", "stages": [], "tick": None} for key in state}
    assertion_basis: dict = {}

    def stages_at(tick: int) -> list:
        return [s for s in BOOT_CHAIN["order"] if STAGE_TICKS[s] == tick]

    def set_state(tick: int, key: str, value: str, basis: str, stages: list | None = None) -> None:
        state[key] = value
        state_basis[key] = {"basis": basis, "stages": list(stages or []), "tick": tick}

    def note(tick: int, names: tuple, basis: str, stages: list | None = None) -> None:
        for name in names:
            observed.add(name)
            assertion_basis[name] = {"basis": basis, "stages": list(stages or []), "tick": tick}

    def emit(tick: int, component: str, name: str, detail: str, boot_chain: dict | None = None,
             smu_model: dict | None = None, basis: str = "synthetic_model") -> None:
        if boot_chain is not None:
            basis = "synthetic_fault" if boot_chain["status"] == "synthetic_fault_injected" else "cited_stage"
        event = {"tick": tick, "component": component, "event": name, "detail": detail, "basis": basis}
        if boot_chain is not None:
            event["boot_chain"] = boot_chain
        if smu_model is not None:
            event["smu_model"] = smu_model
        events.append(event)

    def emit_stages(tick: int) -> None:
        for stage_id in BOOT_CHAIN["order"]:
            if STAGE_TICKS[stage_id] == tick:
                label = BOOT_CHAIN["stages"][stage_id]["label"]
                citation = stage_citation(stage_id)
                grade = citation["weakest_incoming_grade"] or "none, root stage"
                emit(tick, "U25", "boot_stage_modeled",
                     f"{label}: modeled from the boot-chain graph (weakest incoming grade: {grade}); "
                     "not executed or observed on a board.",
                     citation, smu_citation() if stage_id == SMU_STAGE else None)

    for tick in range(max_ticks):
        if tick == 0:
            set_state(tick, "rails", "starting", "synthetic_model")
            emit(tick, "PSU", "power_requested", "Synthetic supply request only.")
        elif tick == 1:
            if scenario == "power_good_timeout":
                set_state(tick, "rails", "waiting_power_good", "synthetic_fault")
                emit(tick, "PUA1", "power_good_pending", "Fictional timeout delays power-good.", basis="synthetic_fault")
            else:
                set_state(tick, "rails", "power_good", "synthetic_model")
                note(tick, ("power_good",), "synthetic_model")
                emit(tick, "PUA1", "core_gfx_pgood", "Modeled regulator response.")
                emit(tick, "PUIO1", "memio_pgood", "Modeled memory-I/O regulator response.")
        elif tick == 2 and state["rails"] == "power_good":
            if scenario == "flash_identity_conflict":
                set_state(tick, "firmware", "unverified_variant", "source_claims")
                set_state(tick, "system", "review_required", "source_claims")
                note(tick, ("review_required", "variants_preserved"), "source_claims")
                emit(tick, "BIOS_A1", "identity_conflict", "Both source claims retained; no actual chip inspected.",
                     basis="source_claims")
                emit(tick, "SIO1_R", "identity_conflict", "GenCAD and community part identities differ.",
                     basis="source_claims")
            else:
                set_state(tick, "firmware", "synthetic_ready", "cited_stage", stages_at(tick))
                emit_stages(tick)
                emit(tick, "SIO1_R", "sio_program_not_modeled",
                     "Separate Super I/O program; not part of the PSP boot chain and not acquired (FW-001).",
                     basis="not_modeled")
        elif tick == 3 and state["firmware"] == "synthetic_ready":
            set_state(tick, "fan", "tach_modeled", "synthetic_model")
            note(tick, ("fan_ok",), "synthetic_model")
            emit(tick, "UIO1", "tach_modeled", "Not calibrated against real fan RPM or PWM.")
        elif tick == 4 and state["fan"] == "tach_modeled":
            if scenario == "memory_training_failure":
                set_state(tick, "memory", "training_failed", "synthetic_fault", ["abl-silicon-init"])
                set_state(tick, "system", "review_required", "synthetic_fault", ["abl-silicon-init"])
                note(tick, ("fault_detected", "boot_blocked"), "synthetic_fault", ["abl-silicon-init"])
                emit(tick, "GDDR6", "training_failed",
                     "Injected synthetic fault at the ABL memory-init stage; no GDDR6 emulation.",
                     stage_citation("abl-silicon-init", "synthetic_fault_injected"))
            else:
                set_state(tick, "memory", "trained", "cited_stage", stages_at(tick))
                note(tick, ("memory_trained",), "cited_stage", stages_at(tick))
                emit_stages(tick)
        elif tick == 5 and state["memory"] == "trained":
            set_state(tick, "apu", "enumerated", "cited_stage", stages_at(tick))
            set_state(tick, "system", "ready", "cited_stage", stages_at(tick))
            note(tick, ("ready",), "cited_stage", stages_at(tick))
            emit_stages(tick)
            emit(tick, "SU1", "io_fixture_enumerated", "Synthetic I/O enumeration.")

        fault_conditions = (
            (scenario == "power_good_timeout", "PUA1", "power_good_timeout"),
            (scenario == "fan_tach_loss", "UIO1", "tach_missing"),
            (scenario == "watchdog_timeout", "UIO1", "watchdog_timeout"),
        )
        for active, component, name in fault_conditions:
            if active and tick == fault_tick:
                note(tick, ("fault_detected", "safe_shutdown"), "synthetic_fault")
                set_state(tick, "system", "shutdown", "synthetic_fault")
                set_state(tick, "apu", "stopped", "synthetic_fault")
                if name == "power_good_timeout":
                    set_state(tick, "rails", "off", "synthetic_fault")
                if name == "tach_missing":
                    set_state(tick, "fan", "tach_missing", "synthetic_fault")
                    observed.discard("fan_ok")
                    assertion_basis.pop("fan_ok", None)
                emit(tick, component, name, "Invented virtual-tick fault.", basis="synthetic_fault")
                emit(tick, "UIO1", "shutdown_modeled", "No physical shutdown action.", basis="synthetic_fault")
                break
        if state["system"] in ("shutdown", "review_required") or (scenario == "nominal_boot" and state["system"] == "ready"):
            break
    if state["system"] == "starting" or (state["system"] == "ready" and scenario != "nominal_boot"):
        set_state(tick, "system", "incomplete", "model_rule")

    expected = list(EXPECTED[scenario])
    missing = [item for item in expected if item not in observed]
    flashes = (
        {"BIOS_A1": "Macronix MX25L12872FM2I-10G (source claim)",
         "SIO1_R": "Macronix MX25V4035FM2I (source claim)"}
        if variant == "gencad" else
        {"BIOS_A1": "Winbond 25Q168JVSQ (literal community claim; unverified)",
         "SIO1_R": "Macronix MX25L4006E (source claim)"}
    )
    return {
        "schema_version": "0.1", "model_version": MODEL_VERSION, "mode": "simulation",
        "evidence": evidence(),
        "source_reference": {"gencad_sha256": GENCAD_SHA,
                             "community_revision": COMMUNITY_REV,
                             "physical_revision_verified": False,
                             "boot_chain_model": {"path": "data/psp-boot-chain.json", "sha256": BOOT_CHAIN["sha256"],
                                                  "issue": "CAP-021", "ordering_observed_on_board": False},
                             "smu_model": {"path": "models/smu-model.json", "sha256": SMU_MODEL_SHA,
                                           "issue": "CAP-020", "power_behavior_verified": False}},
        "request": {"scenario": scenario, "variant_profile": variant,
                    "max_ticks": max_ticks, "fault_tick": fault_tick},
        "selected_flash_claims": flashes, "virtual_ticks_executed": (tick + 1),
        "events": events, "final_state": state, "final_state_basis": state_basis,
        "expected_assertions": expected, "modeled_assertions": sorted(observed),
        "assertion_basis": {name: assertion_basis[name] for name in sorted(observed)},
        # Deprecated alias of modeled_assertions, kept for existing clients; nothing here is observed on a board.
        "observed_assertions": sorted(observed),
        "missing_assertions": missing, "success": not missing,
        "trace_sha256": sha(events),
        "authorized_hardware_operations": [],
        "limitations": [
            "Invented virtual ticks; no physical BC-250 was connected.",
            "No CPU/GPU execution, BIOS, GDDR6, rails or firmware is emulated.",
            "Boot-stage events cite the source-qualified PSP boot-chain model (CAP-021); stage order is modeled, "
            "never observed, and no stage satisfies an authentic-boot gate.",
            "The SMU-load stage cites the source-qualified SMU model (CAP-020); no SMU message is sent or "
            "answered, and no power state, clock or limit is observed.",
            "Every event, final_state value and modeled assertion carries a basis label (cited boot-chain stage, "
            "synthetic model, synthetic fault, source claims, model rule or not modeled); none is a board "
            "observation. observed_assertions is a deprecated alias of modeled_assertions.",
            "Source part claims do not verify installed components, electrical safety or compatibility.",
        ],
    }


def replay_scene(request: object) -> dict:
    if not isinstance(request, dict) or set(request) != {"actions"}:
        raise ValueError("scene replay accepts only an actions array")
    actions = request["actions"]
    if not isinstance(actions, list) or len(actions) > 64:
        raise ValueError("actions must be an array of at most 64 semantic actions")
    focus, opened, events = 0, None, []
    for seq, action in enumerate(actions, 1):
        if type(action) is not str or action not in ACTIONS:
            raise ValueError("unknown semantic action")
        if action == "navigate_right" and opened is None:
            focus = (focus + 1) % len(SCENE_TILES)
        elif action == "navigate_left" and opened is None:
            focus = (focus - 1) % len(SCENE_TILES)
        elif action == "confirm":
            opened = SCENE_TILES[focus]["id"]
        elif action == "back":
            opened = None
        events.append({"sequence": seq, "focus_id": SCENE_TILES[focus]["id"],
                       "action": action, "opened_id": opened,
                       "origin": "synthetic_model"})
    return {"mode": "MODEL_ONLY", "scene_id": "home.original.v0", "events": events,
            "final_state": {"focus_id": SCENE_TILES[focus]["id"], "opened_id": opened},
            "trace_sha256": sha(events), "authorized_hardware_operations": []}


def self_test() -> dict:
    results = []
    for scenario in SCENARIOS:
        result = simulate({"scenario": scenario})
        results.append({"scenario": scenario,
                        "passed": result["success"] and result["evidence"]["origin"] == "synthetic_model"
                        and not result["authorized_hardware_operations"]})
    negative = simulate({"scenario": "fan_tach_loss", "max_ticks": 3, "fault_tick": 6})
    results.append({"scenario": "missing_injected_fault_negative",
                    "passed": not negative["success"] and "fault_detected" in negative["missing_assertions"]})
    return {"passed": all(r["passed"] for r in results), "test_count": len(results),
            "results": results, "mode": "MODEL_ONLY", "physical_device_accessed": False}


class Handler(BaseHTTPRequestHandler):
    server_version = "BC250-Synthetic/0.1"
    sys_version = ""

    def log_message(self, fmt: str, *args) -> None:
        print("cloud-request " + fmt % args, flush=True)

    def reply(self, status: int, value: object, content_type: str = "application/json; charset=utf-8") -> None:
        payload = canonical(value) if content_type.startswith("application/json") else value
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            self.reply(200, (WEB_ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/healthz":
            self.reply(200, {"status": "ok", "service": "bc250-cloud-python", "mode": "simulation"})
        elif path == "/v1/model":
            self.reply(200, {
                "schema_version": "0.1", "model_version": MODEL_VERSION, "mode": "simulation",
                "physical_board_connected": False, "backend": "python_synthetic_state_machine",
                "source_claims": {"gencad_sha256": GENCAD_SHA, "community_revision": COMMUNITY_REV,
                                  "physical_board_verified": False},
                "limits": {"max_virtual_ticks": 32, "max_request_bytes": MAX_BODY},
                "firmware_profiles": sorted(FIRMWARE),
                "not_emulated": ["CPU/GPU execution", "physical voltages", "firmware binaries",
                                 "BIOS/PSP execution", "GDDR6 training", "real PCI hardware"],
                "safety": "L0 MODEL_ONLY; no physical operations",
            })
        elif path == "/v1/components":
            self.reply(200, {"schema_version": "0.1", "origin": "external_source",
                             "physical_board_verified": False, "component_models": component_catalog()})
        elif path == "/v1/scenarios":
            self.reply(200, {"schema_version": "0.1", "mode": "simulation",
                             "scenario_names": SCENARIOS, "variant_profiles": ("gencad", "community"),
                             "max_ticks": 32, "request_example": {"scenario": "fan_tach_loss",
                             "variant_profile": "gencad", "fault_tick": 6, "max_ticks": 12}})
        elif path == "/v1/scene":
            self.reply(200, {"scene_id": "home.original.v0", "mode": "MODEL_ONLY",
                             "tiles": SCENE_TILES, "actions": sorted(ACTIONS),
                             "hardware_backends_connected": False})
        elif path == "/v1/self-test":
            result = self_test()
            self.reply(200 if result["passed"] else 500, result)
        elif path == "/v1/firmware":
            self.reply(200, {"mode": "MODEL_ONLY", "profiles": [m.summary() for _, m in sorted(FIRMWARE.items())],
                             "physical_device_accessed": False})
        elif path.startswith("/v1/firmware/"):
            self.firmware_get(path.split("/")[3:])
        elif path == "/v1/fidelity":
            self.reply(200, FIDELITY.view())
        elif path == "/v1/history":
            self.reply(200, HISTORY)
        elif path == "/v1/runs":
            self.runs_get()
        elif path.startswith("/v1/runs/"):
            self.run_get(path.split("/")[3:])
        elif path == "/v1/qemu":
            self.reply(200, QEMU_LAB.status())
        elif path == "/v1/qemu/run":
            self.qemu_run_get(urlsplit(self.path).query)
        elif path == "/v1/qemu/report":
            self.qemu_report_get()
        elif path == "/v1/smu" or path.startswith("/v1/smu/"):
            self.smu_get(path.split("/")[3:], urlsplit(self.path).query)
        else:
            self.reply(404, {"error": "not found", "mode": "simulation"})

    def runs_get(self) -> None:
        view = RUNS.view()
        # QEMU runs stay as private as their live routes: loopback clients of an enabled lab only.
        local = QEMU_LAB.enabled and loopback_client(self.client_address[0])
        view["qemu_runs"] = QEMU_LAB.finished_runs() if local else []
        view["qemu_runs_visible"] = local
        self.reply(200, view)

    def run_get(self, parts: list) -> None:
        entry = RUNS.get(int(parts[0])) if len(parts) == 1 and parts[0].isdecimal() and len(parts[0]) <= 9 else None
        if entry is None:
            self.reply(404, {"error": "run not in this process's history", "persisted": False})
        else:
            self.reply(200, {**entry, "persisted": False, "scope": runs.SCOPE})

    def qemu_results_allowed(self) -> bool:
        if not QEMU_LAB.enabled:
            self.reply(503, {"error": QEMU_LAB.reason, "available": False, "label": qemu_lab.LABEL})
            return False
        if not loopback_client(self.client_address[0]):
            self.reply(403, {"error": "QEMU runs can be inspected only from this machine", "label": qemu_lab.LABEL})
            return False
        return True

    def qemu_report_get(self) -> None:
        if not self.qemu_results_allowed():
            return
        report = QEMU_LAB.report()
        if report is None:
            self.reply(404, {"error": "no finished QEMU run", "label": qemu_lab.LABEL})
            return
        self.reply(200, report)

    def qemu_run_get(self, query: str) -> None:
        if not self.qemu_results_allowed():
            return
        try:
            params = parse_qs(query, keep_blank_values=True, max_num_fields=2)
        except ValueError:
            params = None
        since = (params or {}).get("since", ["0"])
        if params is None or set(params) - {"since"} or len(since) != 1 or not since[0].isdecimal():
            self.reply(400, {"error": "unsupported query parameter", "mode": "MODEL_ONLY"})
            return
        self.reply(200, QEMU_LAB.run_view(int(since[0])))

    def smu_get(self, parts: list, query: str) -> None:
        try:
            params = parse_qs(query, keep_blank_values=True, max_num_fields=4)
        except ValueError:
            params = None
        if params is None or set(params) - SMU_QUERY_PARAMS or any(len(v) != 1 for v in params.values()):
            self.reply(400, {"error": "unsupported query parameter", "mode": "MODEL_ONLY"})
            return
        base = {"mode": "MODEL_ONLY", "physical_device_accessed": False, "messages_sent": 0,
                "model_sha256": SMU_MODEL_SHA}
        try:
            if not parts:
                summary = SMU_MODEL.summary()
                self.reply(200, {**base, "summary": summary, "power_states": SMU_MODEL.power_states(),
                                 "clock_domains": SMU_MODEL.clock_domains(), "interfaces": SMU_MODEL.interfaces(),
                                 "limits": SMU_MODEL.limits(),
                                 "disagreements": [{"id": d["id"], "topic": d["topic"], "status": d["status"]}
                                                   for d in SMU_MODEL.disagreements()]})
            elif parts == ["messages"]:
                interface = params.get("interface", [None])[0]
                self.reply(200, {**base, "messages": SMU_MODEL.message_ids(interface)})
            elif len(parts) == 3 and parts[0] == "messages":
                self.reply(200, {**base, "message": SMU_MODEL.message(parts[1], parts[2])})
            elif parts == ["disagreements"]:
                self.reply(200, {**base, "disagreements": SMU_MODEL.disagreements()})
            else:
                self.reply(404, {"error": "not found", "mode": "MODEL_ONLY"})
        except smu.SmuQueryError as exc:
            self.reply(404, {"error": str(exc), "mode": "MODEL_ONLY"})

    def firmware_get(self, parts: list) -> None:
        model = FIRMWARE.get(parts[0]) if parts else None
        if model is None:
            self.reply(404, {"error": "firmware profile not loaded", "mode": "MODEL_ONLY"})
        elif len(parts) == 1:
            self.reply(200, {**model.summary(), "forms": model.form_index(), "mode": "MODEL_ONLY"})
        elif len(parts) == 4 and parts[1] == "forms" and parts[3].isdecimal() and len(parts[3]) <= 5:
            try:
                self.reply(200, model.form_view(parts[2], int(parts[3])))
            except firmware.SettingsError as error:
                self.reply(404, {"error": str(error), "mode": "MODEL_ONLY"})
        else:
            self.reply(404, {"error": "not found", "mode": "MODEL_ONLY"})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        parts = path.split("/")
        settings_model = None
        if len(parts) == 5 and parts[1:3] == ["v1", "firmware"] and parts[4] == "settings":
            settings_model = FIRMWARE.get(parts[3])
            if settings_model is None:
                self.reply(404, {"error": "firmware profile not loaded", "mode": "MODEL_ONLY"})
                return
        elif path not in ("/v1/simulations", "/v1/scene/replay", "/v1/qemu/runs", "/v1/qemu/input", "/v1/qemu/stop"):
            self.reply(404, {"error": "not found", "mode": "simulation"})
            return
        try:
            raw_len = self.headers.get("Content-Length")
            if raw_len is None or not raw_len.isdecimal():
                raise ValueError("Content-Length required")
            length = int(raw_len)
            if length > MAX_BODY:
                self.reply(413, {"error": "request exceeds 8192 bytes", "mode": "simulation"})
                return
            if self.headers.get_content_type() != "application/json":
                self.reply(415, {"error": "application/json required", "mode": "simulation"})
                return
            body = json.loads(self.rfile.read(length))
            if path == "/v1/qemu/runs":
                self.qemu_start(body)
                return
            if path in ("/v1/qemu/input", "/v1/qemu/stop"):
                self.qemu_interact(path, body)
                return
            if settings_model is not None:
                result = settings_model.apply_settings(body)
                RUNS.record("firmware_settings", body, result, runs.settings_summary(parts[3], result))
            elif path == "/v1/simulations":
                result = simulate(body)
                RUNS.record("simulation", result["request"], result, runs.simulation_summary(result))
            else:
                result = replay_scene(body)
            self.reply(200, result)
        except (ValueError, UnicodeError, json.JSONDecodeError) as error:
            self.reply(400, {"error": str(error), "mode": "simulation",
                             "authorized_hardware_operations": []})


    def qemu_interact(self, path: str, body: object) -> None:
        """Typed input or Stop for the running interactive shell: loopback clients of an enabled lab only."""
        if not self.qemu_results_allowed():
            return
        try:
            if path == "/v1/qemu/input":
                if not isinstance(body, dict) or set(body) != {"text"}:
                    raise ValueError("input accepts only a text field")
                self.reply(202, QEMU_LAB.send_input(body["text"]))
            else:
                if body != {}:
                    raise ValueError("stop takes an empty object")
                self.reply(202, QEMU_LAB.stop_interactive())
        except qemu_lab.LabBusy as error:
            self.reply(409, {"error": str(error), "label": qemu_lab.LABEL})

    def qemu_start(self, body: object) -> None:
        if not isinstance(body, dict) or set(body) != {"experiment"}:
            raise ValueError("QEMU runs accept only an experiment name")
        if QEMU_LAB.enabled and not loopback_client(self.client_address[0]):
            self.reply(403, {"error": "QEMU runs can be started only from this machine", "label": qemu_lab.LABEL})
            return
        try:
            self.reply(202, QEMU_LAB.start(body["experiment"]))
        except qemu_lab.LabUnavailable as error:
            self.reply(503, {"error": str(error), "available": False, "label": qemu_lab.LABEL})
        except qemu_lab.LabBusy as error:
            self.reply(409, {"error": str(error), "label": qemu_lab.LABEL})


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    FIRMWARE.update(firmware.load_profiles(os.environ.get("BC250_FIRMWARE_PROFILE_DIR")))
    print(f"firmware profiles loaded: {sorted(FIRMWARE) or 'none'}", flush=True)
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"BC-250 Python cloud workbench listening on {port}; MODEL_ONLY; no hardware adapters", flush=True)
    server.serve_forever(poll_interval=0.25)


if __name__ == "__main__":
    main()
