"""Offline, read-only BC-250 fingerprint discrepancy advisor.

This validates user-supplied records and produces conservative review guidance,
not electrical approval, an installation permission, or a hardware probe.
It never touches devices, executes shell commands, or modifies the fingerprint.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


def canonical_digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def advise(record):
    schema = json.loads((ROOT / "schemas/board-fingerprint.schema.json").read_text())
    variants = json.loads((ROOT / "research/chips/VARIANTS.json").read_text())
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(record), key=lambda x: str(x.path))
    if errors:
        raise ValueError("invalid fingerprint: " + "; ".join(x.message for x in errors[:5]))

    reasons = []
    source = record["source_baseline"]
    if source["gencad_sha256"] != variants["boardview_sha256"]:
        reasons.append("GenCAD SHA does not match current reference registry")
    if source["community_blob_sha"] != variants["community_blob_sha"]:
        reasons.append("Community source revision differs from pinned variant registry")
    if source["variant_registry_version"] != variants["schema_version"]:
        reasons.append("Variant registry schema version differs")

    known = {v["id"] for v in variants["records"]}
    for difference in record["discrepancies"]:
        if difference["variant_id"] not in known:
            reasons.append("Unknown discrepancy ID: " + difference["variant_id"])
        if difference["classification"] in ("power_safety", "connector_orientation"):
            if difference["state"] != "resolved_for_this_board":
                reasons.append("Unresolved safety-critical source difference: " + difference["variant_id"])
            else:
                reasons.append("Safety-critical difference claims resolution; independent circuit review required")

    required_cold_checks = {
        "pcb_revision", "component_markings", "power_connections",
        "cooling_and_airflow", "connector_identity",
    }
    checked = {c["name"]: c for c in record["checks"] if c["stage"] == "cold"}
    for name in sorted(required_cold_checks):
        if name not in checked or checked[name]["status"] != "pass":
            reasons.append("Cold inspection not verified: " + name)

    candidates = []
    for part in record["components"]:
        observation = part["observed_marking"]
        matched_sources = []
        if part["observation_method"] != "not_observed" and observation:
            matched_sources = [
                candidate["source_id"] for candidate in part["candidates"]
                if observation.casefold() == candidate["part_literal"].casefold()
            ]
            if not matched_sources:
                reasons.append("Observed marking needs source review: " + part["designator"])
        candidates.append({
            "designator": part["designator"],
            "observed_marking": observation,
            "matching_source_ids_exact_text_only": matched_sources,
            "resolution_claim": part["resolution"],
            "independently_verified": False,
        })

    # The record's self-asserted review fields can never create service authority.
    return {
        "schema_version": "0.1",
        "mode": "offline_review_only",
        "fingerprint_sha256": canonical_digest(record),
        "candidate_components": candidates,
        "review_reasons": sorted(set(reasons)),
        "review_required": True,
        "authorized_operations": [],
        "hardware_safe": None,
        "limitations": [
            "No physical device was contacted, powered, inspected or measured.",
            "Matching literal package strings is not proof of a board revision or safe wiring.",
            "Review fields in the input are untrusted claims, not authenticated approvals.",
            "An external supervised electrical clearance and independent authorization are required.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fingerprint", type=Path)
    parser.add_argument("--output", type=Path, help="exclusive-create analysis report")
    args = parser.parse_args(argv)
    try:
        record = json.loads(args.fingerprint.read_text(encoding="utf-8"))
        report = advise(record)
        text = json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.output is not None:
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(text)
        else:
            print(text, end="")
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("Fingerprint review rejected: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
