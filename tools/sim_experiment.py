"""Deterministic, simulation-only BC-250 experiment vertical slice.

Never imports hardware APIs, launches subprocesses, uses the network, or accepts
commands from manifests. Not a real hardware approval or recovery controller.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT_SCHEMA = ROOT / "schemas/experiment.schema.json"

# Synthetic virtual ticks are NOT physical timing or verified BC-250 behavior.
SCENARIOS = {
    "nominal_boot": {
        "events": [
            (0, "power", "power_on_requested"),
            (1, "power", "power_good_asserted"),
            (2, "fan", "tach_observed"),
            (3, "boot", "ready"),
        ],
        "assertions": {"powered_on", "fan_ok", "no_hardware_writes"},
    },
    "fan_tach_loss": {
        "events": [
            (0, "power", "power_on_requested"),
            (1, "power", "power_good_asserted"),
            (2, "fan", "tach_missing"),
            (3, "safety", "shutdown_modeled"),
        ],
        "assertions": {"fault_detected", "safe_shutdown", "no_hardware_writes"},
    },
    "power_good_timeout": {
        "events": [
            (0, "power", "power_on_requested"),
            (1, "power", "power_good_timeout"),
            (2, "safety", "shutdown_modeled"),
        ],
        "assertions": {"fault_detected", "safe_shutdown", "no_hardware_writes"},
    },
}


class ExperimentRejected(ValueError):
    """A manifest is invalid or exceeds the simulation-only policy."""


def canonical_bytes(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_and_authorize(manifest):
    """Fail-closed. Validation does not confer any hardware permission."""
    with EXPERIMENT_SCHEMA.open(encoding="utf-8") as fh:
        schema = json.load(fh)
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(manifest), key=lambda e: str(e.path))
    if errors:
        raise ExperimentRejected("schema: " + "; ".join(e.message for e in errors[:5]))
    if manifest["target_environment"] != "simulation":
        raise ExperimentRejected("only the simulation environment is implemented")
    if manifest["permission_level"] != 0:
        raise ExperimentRejected("simulator refuses permission levels above L0")
    if manifest.get("approval_id") is not None:
        raise ExperimentRejected("approval IDs are not consumed or trusted by this runner")
    scenario = manifest.get("scenario")
    if scenario not in SCENARIOS:
        raise ExperimentRejected("a known synthetic scenario is required")
    requested = set(manifest["success_criteria"])
    necessary = SCENARIOS[scenario]["assertions"]
    if not necessary.issubset(requested) or not requested.issubset(necessary):
        raise ExperimentRejected("scenario must assert exactly: " + ", ".join(sorted(necessary)))
    # This is only a manifest declaration, not a verified Git revision.
    return scenario


def run_simulation(manifest):
    scenario = validate_and_authorize(manifest)
    events = [{"tick": t, "subsystem": s, "event": e}
              for t, s, e in SCENARIOS[scenario]["events"]]
    observations = sorted(SCENARIOS[scenario]["assertions"])
    trace_digest = digest(canonical_bytes(events))
    report = {
        "schema_version": "0.1",
        "mode": "simulation",
        "evidence_grade": "MODEL_ONLY",
        "scenario": scenario,
        "manifest_id": manifest["id"],
        "manifest_sha256": digest(canonical_bytes(manifest)),
        "simulator_sha256": digest(Path(__file__).read_bytes()),
        "declared_source_revision": manifest["source_revision"],
        "trace_sha256": trace_digest,
        "events": events,
        "assertions": observations,
        "success": all(x in observations for x in manifest["success_criteria"]),
        "limitations": [
            "Synthetic virtual ticks; not electrical timing or real firmware behavior.",
            "No physical BC-250, driver, SMU, fan, or power control was exercised.",
            "The declared source revision is supplied by the manifest, not independently verified.",
            "Output file creation is not an immutable, signed, or externally anchored artifact registry.",
        ],
    }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="JSON experiment manifest")
    parser.add_argument("--output", type=Path, help="new JSON evidence file (will not overwrite)")
    args = parser.parse_args(argv)
    try:
        with args.manifest.open(encoding="utf-8") as fh:
            manifest = json.load(fh)
        report = run_simulation(manifest)
        evidence = json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as fh:
                fh.write(evidence)
        else:
            print(evidence, end="")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("Experiment rejected: " + str(exc), file=sys.stderr)
        return 2
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
