"""Deterministic synthetic BC-250 power/fan state-machine laboratory.

Only synthetic virtual states are modeled. This is not a real BC-250 emulator,
hardware safety proof, authenticated controller, or physical permission system.
The tool never executes a manifest command, imports a hardware driver, or
creates a hardware adapter.

This runner is a legacy power/fan fixture (LAB-014). It keeps its own small event
vocabulary, shared with the paused Rust crate bc250-sim. It does not follow the
cloud workbench's evidence-cited boot model (CAP-021): it emits no boot-stage
events, and its "boot ready" state is the end of this state machine, not firmware
execution. See docs/SIMULATION.md.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas/experiment.schema.json"

SCENARIOS = {
    "nominal_boot": {"fault": "none", "expected": {"powered_on", "fan_ok", "no_hardware_writes"}},
    "fan_tach_loss": {"fault": "fan_tach_loss", "expected": {"fault_detected", "safe_shutdown", "no_hardware_writes"}},
    "power_good_timeout": {"fault": "power_good_timeout", "expected": {"fault_detected", "safe_shutdown", "no_hardware_writes"}},
}
FAULTS = {"none", "fan_tach_loss", "power_good_timeout"}
# The only (subsystem, event) pairs this legacy fixture may emit. crates/bc250-sim emits the same set.
EVENT_VOCABULARY = frozenset({
    ("power", "power_on_requested"), ("power", "power_good_asserted"), ("power", "power_good_timeout"),
    ("fan", "tach_observed"), ("fan", "tach_missing"),
    ("safety", "shutdown_modeled"),
    ("boot", "ready"),
})
LEGACY_LIMITATION = ("Legacy power/fan fixture: its events do not follow the cloud workbench's evidence-cited "
                     "boot-stage vocabulary (CAP-021); see docs/SIMULATION.md.")


class ExperimentRejected(ValueError):
    """A manifest violates schema or synthetic-only policy."""


def canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def validate_and_authorize(manifest):
    """Reject unsupported manifests; this does not authorize hardware work."""
    with SCHEMA.open(encoding="utf-8") as stream:
        schema = json.load(stream)
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(manifest), key=lambda e: str(e.path))
    if errors:
        raise ExperimentRejected("schema: " + "; ".join(e.message for e in errors[:5]))
    if manifest["target_environment"] != "simulation":
        raise ExperimentRejected("real hardware target not implemented")
    if manifest["permission_level"] != 0:
        raise ExperimentRejected("only L0 synthetic work is permitted")
    if manifest.get("approval_id") is not None:
        raise ExperimentRejected("external approval IDs are not trusted by the simulator")
    scenario = manifest.get("scenario")
    if scenario not in SCENARIOS:
        raise ExperimentRejected("choose one allowlisted synthetic scenario")
    expected = set(manifest["success_criteria"])
    if expected != SCENARIOS[scenario]["expected"]:
        raise ExperimentRejected("unexpected success criteria for scenario")
    return scenario


class SyntheticBoard:
    """Small deterministic state machine. No timing/electrical calibration."""

    def __init__(self):
        self.power = "off"
        self.power_good = False
        self.fan = "unknown"
        self.boot = "off"
        self.fault = None
        self.events = []

    def event(self, tick, subsystem, name):
        if (subsystem, name) not in EVENT_VOCABULARY:
            raise ValueError(f"event {subsystem}/{name} is outside the legacy fixture vocabulary")
        self.events.append({"tick": tick, "subsystem": subsystem, "event": name})

    def shutdown(self, tick):
        self.power = "off"
        self.boot = "stopped"
        self.event(tick, "safety", "shutdown_modeled")

    def step(self, tick, fault, fault_tick):
        if tick == 0:
            self.power = "starting"
            self.boot = "starting"
            self.event(tick, "power", "power_on_requested")
            return
        if self.power == "off":
            return
        if tick == fault_tick and fault == "power_good_timeout":
            self.fault = "power_good_timeout"
            self.event(tick, "power", "power_good_timeout")
            self.shutdown(tick)
            return
        if tick == 1 and fault != "power_good_timeout":
            self.power_good = True
            self.power = "on"
            self.event(tick, "power", "power_good_asserted")
        if tick == fault_tick and fault == "fan_tach_loss":
            self.fault = "fan_tach_loss"
            self.fan = "missing"
            self.event(tick, "fan", "tach_missing")
            self.shutdown(tick)
            return
        if tick == 2 and self.power_good:
            self.fan = "observed"
            self.event(tick, "fan", "tach_observed")
        if tick >= 3 and self.power_good and self.fan == "observed" and self.boot != "ready":
            self.boot = "ready"
            self.event(tick, "boot", "ready")

    def assertions(self):
        actual = {"no_hardware_writes"}  # Invariant of this synthetic-only implementation.
        if self.power_good:
            actual.add("powered_on")
        if self.fan == "observed":
            actual.add("fan_ok")
        if self.fault is not None:
            actual.add("fault_detected")
        if self.fault is not None and self.power == "off" and self.boot == "stopped":
            actual.add("safe_shutdown")
        if self.boot == "ready":
            actual.add("boot_ready")
        return actual


def run_simulation(manifest):
    scenario = validate_and_authorize(manifest)
    options = manifest.get("simulation_inputs") or {}
    fault = options.get("fault", SCENARIOS[scenario]["fault"])
    if fault not in FAULTS:
        raise ExperimentRejected("unknown synthetic fault")
    fault_tick = options.get("fault_tick", 2)
    board = SyntheticBoard()
    # timeout_seconds bounds *virtual* ticks, not real time or a hardware watchdog.
    for tick in range(min(manifest["timeout_seconds"], 120)):
        board.step(tick, fault, fault_tick)
        if board.power == "off" and tick > 0:
            break
        if board.boot == "ready" and fault == "none":
            break
    observations = sorted(board.assertions())
    missing = sorted(set(manifest["success_criteria"]) - set(observations))
    return {
        "schema_version": "0.2",
        "mode": "simulation",
        "evidence_grade": "MODEL_ONLY",  # Legacy field; use classification for decisions.
        "classification": {
            "origin": "synthetic_model",
            "verification": "unverified",
            "availability": "not_assessed",
            "risk_level": "L0",
        },
        "scenario": scenario,
        "simulation_inputs": {"fault": fault, "fault_tick": fault_tick},
        "manifest_id": manifest["id"],
        "manifest_sha256": digest(canonical_bytes(manifest)),
        "simulator_sha256": digest(Path(__file__).read_bytes()),
        "declared_source_revision": manifest["source_revision"],
        "trace_sha256": digest(canonical_bytes(board.events)),
        "events": board.events,
        "assertions": observations,
        "missing_assertions": missing,
        "success": not missing,
        "limitations": [
            "Original synthetic state machine and virtual ticks; not real electrical timing.",
            "No physical BC-250, driver, firmware, fan, SMU or power control was exercised.",
            "Source revision was declared by the manifest, not independently verified.",
            "Exclusive file creation is not an immutable or signed evidence registry.",
            LEGACY_LIMITATION,
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, help="exclusive-create evidence path")
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        report = run_simulation(manifest)
        encoded = json.dumps(report, sort_keys=True, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(encoded)
        else:
            print(encoded, end="")
        return 0 if report["success"] else 1
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("Experiment rejected: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
