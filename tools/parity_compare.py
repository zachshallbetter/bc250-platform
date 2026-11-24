"""Compare a physical and a virtual observation record under a paired comparison contract (VIRT-013).

Offline only: it reads JSON files and writes a comparison report. It never touches a
board, runs QEMU or promotes a fidelity gate.

    python3 tools/parity_compare.py observe-robin-report research/virt/robin-pci/report.json --out virtual.json
    python3 tools/parity_compare.py observe-community-capture --out community.json
    python3 tools/parity_compare.py compare --physical physical.json --virtual virtual.json --out report.json

Verdicts, in the order they are decided: inadmissible (a record's provenance fails the
reference profile), mismatch (an exact observation differs), incomplete (a required
observation is missing on either side; never a match) and match.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "research" / "virt" / "parity" / "robin-enumeration-contract.json"
SCHEMAS = {name: ROOT / "schemas" / f"parity-{name}.schema.json" for name in ("contract", "observation", "comparison")}
COMMUNITY_EVIDENCE = ROOT / "research" / "virt" / "robin-acquisition-evidence.json"
GUARDS = ("nomodeset", "module_blacklist=amdgpu", "initcall_blacklist=amdgpu_init")
ROBIN = ("0x1002", "0x13fe")
# Linux struct resource flags (include/linux/ioport.h).
IORESOURCE_IO, IORESOURCE_MEM, IORESOURCE_PREFETCH, IORESOURCE_MEM_64 = 0x100, 0x200, 0x2000, 0x100000
PHYSICAL_ORIGINS = ("board_capture", "synthetic_fixture")
VIRTUAL_ORIGINS = ("qemu_run", "synthetic_fixture")
NOT_PROMOTED = "This comparison promotes no fidelity gate; G2.6 and G3.6 need their own evidence review."


class ParityError(ValueError):
    """An input does not validate against its schema."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_sha256(doc: object) -> str:
    return sha256_bytes(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode())


def validate(doc: object, kind: str) -> None:
    schema = json.loads(SCHEMAS[kind].read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        raise ParityError(f"{kind}: " + "; ".join(f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}"
                                                    for e in errors[:5]))


def load_contract(path: Path = CONTRACT) -> dict:
    contract = json.loads(Path(path).read_text(encoding="utf-8"))
    validate(contract, "contract")
    return contract


def bar_type(flags: int) -> str:
    """Resource type as Linux reports it in /sys/bus/pci/devices/<bdf>/resource."""
    if flags & IORESOURCE_IO:
        return "io"
    if flags & IORESOURCE_MEM:
        return "memory-" + ("64" if flags & IORESOURCE_MEM_64 else "32") + ("-prefetchable" if flags & IORESOURCE_PREFETCH else "")
    return "unknown"


def bar_observations(resources: list) -> dict:
    """``resources`` are [start, end, flags] rows by BAR index, as in the sysfs resource file."""
    out, addresses = {}, {}
    for index, (start, end, flags) in enumerate(resources[:6]):
        if index in (1, 3):
            out[f"gpu.bar{index}.present"] = bool(start or end or flags)
            continue
        if (start, end, flags) == (0, 0, 0):
            out[f"gpu.bar{index}.size_bytes"], out[f"gpu.bar{index}.type"] = 0, "unimplemented"
            continue
        out[f"gpu.bar{index}.size_bytes"] = end - start + 1
        out[f"gpu.bar{index}.type"] = bar_type(flags)
        addresses[str(index)] = hex(start)
    out["gpu.bar_addresses"] = addresses
    return out


def observe_robin_report(path: Path, contract: dict) -> dict:
    """Observation record for an archived VIRT-007 enumeration report (tools/robin_pci_boot.py)."""
    raw = Path(path).read_bytes()
    report = json.loads(raw)
    guest, qemu, inputs = report.get("guest") or {}, report.get("qemu") or {}, report.get("inputs") or {}
    obs = {}
    if guest:
        targets = [p for p in guest.get("pci", []) if (p["vendor"], p["device"]) == ROBIN]
        obs["gpu.function_count"] = len(targets)
        if len(targets) == 1 and len(guest.get("robin_devices", [])) == 1:
            pci, dev = targets[0], guest["robin_devices"][0]
            obs.update({"gpu.vendor_device": "1002:13fe", "gpu.subsystem": dev["subsystem"],
                        "gpu.revision": dev["revision"], "gpu.class": pci["class"].removeprefix("0x"),
                        "gpu.driver": dev["driver"], "gpu.bdf": dev["bdf"]})
            if len(guest.get("resources", [])) >= 6:
                obs.update(bar_observations(guest["resources"]))
        obs.update({"guest.amdgpu_module": guest.get("amdgpu_sysfs_module"), "guest.drm_nodes": guest.get("drm_nodes"),
                    "guest.driver_guards_present": set(GUARDS).issubset(guest.get("cmdline", [])),
                    "guest.kernel_release": guest.get("kernel"),
                    "platform.other_pci_functions": sorted(f"{p['vendor']}:{p['device']}" for p in guest.get("pci", [])
                                                          if (p["vendor"], p["device"]) != ROBIN)})
    obs = {k: v for k, v in obs.items() if v is not None}
    record = {
        "schema_version": "0.1", "contract_id": contract["contract_id"],
        "reference_profile_id": contract["reference_profile"]["id"], "side": "virtual", "origin": "qemu_run",
        "provenance": {"source": str(Path(path).resolve().relative_to(ROOT)) if Path(path).resolve().is_relative_to(ROOT)
                       else Path(path).name, "source_sha256": sha256_bytes(raw),
                       "guest_image_sha256": inputs.get("image_sha256"), "kernel_sha256": inputs.get("kernel_sha256"),
                       "initrd_sha256": inputs.get("initrd_sha256"), "kernel_args": guest.get("cmdline"),
                       "qemu_version": qemu.get("version"), "qemu_binary_sha256": qemu.get("binary_sha256"),
                       "stub_source_sha256": qemu.get("stub_source_sha256"),
                       "stub_discovery": report.get("discovery") or "off"},
        "observations": obs,
    }
    validate(record, "observation")
    return record


def observe_community_capture(contract: dict, path: Path = COMMUNITY_EVIDENCE) -> dict:
    """Observation record for the community unit A PCI capture in the VIRT-007 acquisition evidence."""
    raw = Path(path).read_bytes()
    cap = json.loads(raw)["pci_capture"]
    resources = [[0, 0, 0] for _ in range(6)]
    for bar in cap["bars"]:
        start = int(bar["observed_host_start"], 16)
        resources[bar["index"]] = [start, start + bar["size_bytes"] - 1, int(bar["raw_linux_flags"], 16)]
    obs = {"gpu.vendor_device": cap["vendor_device"], "gpu.subsystem": cap["subsystem"], "gpu.revision": cap["revision_id"],
           "gpu.class": cap["class"], "gpu.driver": cap["driver"], "gpu.bdf": cap["bdf"],
           "guest.kernel_release": cap["kernel"], **bar_observations(resources)}
    # A 64-bit BAR0/BAR2 occupies BAR1/BAR3; the capture lists only the BARs it reports.
    obs["gpu.bar1.present"] = obs["gpu.bar3.present"] = False
    record = {
        "schema_version": "0.1", "contract_id": contract["contract_id"],
        "reference_profile_id": contract["reference_profile"]["id"], "side": "physical", "origin": "community_capture",
        "provenance": {"source": "research/virt/robin-acquisition-evidence.json#pci_capture", "source_sha256": sha256_bytes(raw),
                       "board_fingerprint": None, "installed_bios_sha256": cap.get("installed_bios_sha256"),
                       "bios_label": f"reported {cap.get('reported_bios')}", "boot": None, "kernel_args": None,
                       "guest_image_sha256": None, "kernel_sha256": None, "initrd_sha256": None},
        "observations": obs,
    }
    validate(record, "observation")
    return record


def admissibility(record: dict, contract: dict) -> list:
    """Reasons the record does not meet the reference profile; empty when admissible."""
    profile, prov, problems = contract["reference_profile"], record["provenance"], []
    if record["contract_id"] != contract["contract_id"] or record["reference_profile_id"] != profile["id"]:
        problems.append("record names a different contract or reference profile")
    guest = profile["guest"]
    for key, want in (("guest_image_sha256", guest["image_sha256"]), ("kernel_sha256", guest["kernel_sha256"]),
                      ("initrd_sha256", guest["initrd_sha256"])):
        if prov.get(key) != want:
            problems.append(f"{key} {'unknown' if prov.get(key) is None else 'differs from the profile'}")
    if prov.get("kernel_args") != guest["kernel_args"]:
        problems.append("kernel arguments " + ("unknown" if prov.get("kernel_args") is None else "differ from the profile"))
    if record["side"] == "physical":
        if record["origin"] not in PHYSICAL_ORIGINS:
            problems.append(f"origin {record['origin']} is not a project board capture")
        if not prov.get("board_fingerprint"):
            problems.append("no project board fingerprint")
        if prov.get("installed_bios_sha256") != profile["bios"]["image_sha256"]:
            problems.append("installed BIOS hash " + ("unknown" if prov.get("installed_bios_sha256") is None
                                                       else "differs from stock P3.00"))
        if prov.get("boot") != "cold":
            problems.append("boot is not recorded as cold")
    else:
        if record["origin"] not in VIRTUAL_ORIGINS:
            problems.append(f"origin {record['origin']} is not a virtual run")
        if not str(prov.get("qemu_version", "")).startswith("QEMU emulator version 11.1.3"):
            problems.append("QEMU build is not 11.1.3")
        if not prov.get("stub_source_sha256"):
            problems.append("stub source hash missing")
        if prov.get("stub_discovery") != "off":
            problems.append("stub discovery must be off for this scenario")
    if record["observations"].get("gpu.driver") not in (None, "none"):
        problems.append(f"driver {record['observations']['gpu.driver']} bound; the scenario requires AMDGPU disabled")
    return problems


def compare(physical: dict, virtual: dict, contract: dict) -> dict:
    validate(physical, "observation")
    validate(virtual, "observation")
    if (physical["side"], virtual["side"]) != ("physical", "virtual"):
        raise ParityError("compare needs one physical and one virtual record")
    admit = {"physical": admissibility(physical, contract), "virtual": admissibility(virtual, contract)}
    rows, differing, missing = [], [], []
    for spec in contract["observations"]:
        oid, rule = spec["id"], spec["rule"]
        p, v = physical["observations"].get(oid), virtual["observations"].get(oid)
        absent = [side for side, val in (("physical", p), ("virtual", v)) if val is None]
        if rule == "not_compared":
            outcome = "not_compared"
        elif absent and spec["required"]:
            outcome = "missing"
            missing.append(oid)
        elif absent:
            outcome = "not_observed"
        elif rule == "allowed_difference":
            outcome = "allowed_difference"
        else:
            outcome = "equal" if p == v else "differs"
            if outcome == "differs":
                differing.append(oid)
        rows.append({"id": oid, "rule": rule, "physical": p, "virtual": v, "outcome": outcome})
    if admit["physical"] or admit["virtual"]:
        verdict = "inadmissible"
    elif differing:
        verdict = "mismatch"
    elif missing:
        verdict = "incomplete"
    else:
        verdict = "match"
    report = {
        "schema_version": "0.1", "report_kind": "parity_comparison", "contract_id": contract["contract_id"],
        "contract_version": contract["contract_version"], "contract_sha256": canonical_sha256(contract),
        "inputs": {side: {"origin": rec["origin"], "source": rec["provenance"].get("source"),
                          "record_sha256": canonical_sha256(rec)} for side, rec in (("physical", physical), ("virtual", virtual))},
        "admissibility": admit, "verdict": verdict, "differing": differing, "missing": missing, "rows": rows,
        "counts_as_evidence": verdict == "match" and physical["origin"] == "board_capture" and virtual["origin"] == "qemu_run",
        "gates_promoted": [], "note": NOT_PROMOTED,
    }
    validate(report, "comparison")
    return report


def write(doc: dict, out: Path) -> None:
    with Path(out).open("x", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=2, sort_keys=True)
        handle.write("\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    robin = sub.add_parser("observe-robin-report", help="observation record from a VIRT-007 enumeration report")
    robin.add_argument("report", type=Path)
    community = sub.add_parser("observe-community-capture", help="observation record from the community unit A capture")
    cmp_ = sub.add_parser("compare", help="compare a physical and a virtual observation record")
    cmp_.add_argument("--physical", type=Path, required=True)
    cmp_.add_argument("--virtual", type=Path, required=True)
    for p in (robin, community, cmp_):
        p.add_argument("--out", type=Path, required=True, help="new file (never overwritten)")
        p.add_argument("--contract", type=Path, default=CONTRACT)
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"{args.out} exists; outputs are never overwritten")
    try:
        contract = load_contract(args.contract)
        if args.command == "observe-robin-report":
            doc = observe_robin_report(args.report, contract)
        elif args.command == "observe-community-capture":
            doc = observe_community_capture(contract)
        else:
            doc = compare(json.loads(args.physical.read_text(encoding="utf-8")),
                          json.loads(args.virtual.read_text(encoding="utf-8")), contract)
    except (ParityError, OSError, ValueError, KeyError) as exc:
        print(f"parity_compare: {exc}", file=sys.stderr)
        return 2
    write(doc, args.out)
    print(doc["verdict"] if args.command == "compare" else f"{doc['side']} record: {len(doc['observations'])} observations")
    return 0 if args.command != "compare" or doc["verdict"] == "match" else 1


if __name__ == "__main__":
    raise SystemExit(main())
