"""Turn a board capture bundle into a VIRT-013 physical observation record (VIRT-022).

Offline only. tools/board_capture_collect.sh writes the bundle in the reference guest on a
commissioned board; this adapter verifies every file against the bundle's MANIFEST.sha256,
parses the Robin enumeration observations, adds the operator's provenance file and writes a
parity-observation record for tools/parity_compare.py. It never touches a board.

    python3 tools/board_capture.py normalize BUNDLE --provenance provenance.json --out physical.json

Collector-measured: the Robin function count, IDs, class, resource rows and bound driver, the
running kernel command line and release, the AMDGPU module and DRM nodes. Operator-declared
(provenance): board fingerprint, installed BIOS hash and settings evidence, boot type and the
guest image, kernel and initramfs hashes. Exit codes: 0 written, 2 invalid input.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator

import parity_compare as parity

ROOT = parity.ROOT
PROVENANCE_SCHEMA = ROOT / "schemas" / "board-capture-provenance.schema.json"
COLLECTOR_HEADER = ("bc250-board-capture 1", "scenario robin-pci-enumeration-driver-gated")
MANIFEST = "MANIFEST.sha256"
MANIFEST_LINE = re.compile(r"([0-9a-f]{64})  \./([A-Za-z0-9_.:/-]+)")
RESOURCE_LINE = re.compile(r"(0x[0-9a-f]{16}) (0x[0-9a-f]{16}) (0x[0-9a-f]{16})")
PCI_FUNCTION = re.compile(r"([0-9a-f]{4}:[0-9a-f]{2}:[01][0-9a-f]\.[0-7]) (0x[0-9a-f]{4}|unknown) (0x[0-9a-f]{4}|unknown)")
ROBIN_IDS = parity.ROBIN


def verify_bundle(bundle: Path) -> tuple[dict, str]:
    """Return {relative path: text} for every listed file and the manifest's SHA-256.

    Refuses a missing manifest, malformed or duplicate lines, path escapes, symlinks, files
    that are listed but absent or differ from their hash, and files that are not listed."""
    bundle = Path(bundle)
    manifest_path = bundle / MANIFEST
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise parity.ParityError(f"{bundle.name}: {MANIFEST} missing")
    raw = manifest_path.read_bytes()
    listed = {}
    for number, line in enumerate(raw.decode("ascii").splitlines(), 1):
        match = MANIFEST_LINE.fullmatch(line)
        if not match:
            raise parity.ParityError(f"{MANIFEST} line {number} is malformed")
        digest, rel = match.groups()
        if any(part in ("", ".", "..") for part in rel.split("/")) or rel == MANIFEST:
            raise parity.ParityError(f"{MANIFEST} line {number} names an invalid path")
        if rel in listed:
            raise parity.ParityError(f"{MANIFEST} lists {rel} twice")
        listed[rel] = digest
    present = set()
    for path in bundle.rglob("*"):
        if path.is_symlink():
            raise parity.ParityError(f"bundle contains a symlink: {path.relative_to(bundle)}")
        if path.is_file() and path != manifest_path:
            present.add(path.relative_to(bundle).as_posix())
    if present - set(listed):
        raise parity.ParityError("bundle files not in the manifest: " + ", ".join(sorted(present - set(listed))))
    if set(listed) - present:
        raise parity.ParityError("manifest files missing from the bundle: " + ", ".join(sorted(set(listed) - present)))
    files = {}
    for rel, digest in listed.items():
        data = (bundle / rel).read_bytes()
        if parity.sha256_bytes(data) != digest:
            raise parity.ParityError(f"{rel} does not match its manifest hash")
        files[rel] = data.decode("ascii")
    return files, parity.sha256_bytes(raw)


def parse_resource(text: str) -> list:
    """[start, end, flags] rows from a sysfs ``resource`` file (one row per resource)."""
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        match = RESOURCE_LINE.fullmatch(line)
        if not match:
            raise parity.ParityError(f"resource line {number} is malformed")
        rows.append([int(value, 16) for value in match.groups()])
    if len(rows) < 6:
        raise parity.ParityError(f"resource lists {len(rows)} rows; six BARs are needed")
    return rows


def _attr(files: dict, bdf: str, name: str, pattern: str) -> str | None:
    text = files.get(f"sys/bus/pci/devices/{bdf}/{name}")
    if text is None:
        return None
    value = text.strip()
    if not re.fullmatch(pattern, value):
        raise parity.ParityError(f"{bdf} {name} value {value!r} is malformed")
    return value


def observations(files: dict) -> dict:
    """Contract observations from a verified bundle; an absent file leaves its observation out."""
    if tuple(files.get("collector.txt", "").splitlines()) != COLLECTOR_HEADER:
        raise parity.ParityError("collector.txt does not name collector version 1 and the Robin enumeration scenario")
    functions = []
    for number, line in enumerate(files.get("state/pci_functions", "").splitlines(), 1):
        match = PCI_FUNCTION.fullmatch(line)
        if not match:
            raise parity.ParityError(f"state/pci_functions line {number} is malformed")
        functions.append(match.groups())
    robin = [bdf for bdf, vendor, device in functions if (vendor, device) == ROBIN_IDS]
    obs: dict = {}
    if "state/pci_functions" in files:
        obs["gpu.function_count"] = len(robin)
        obs["platform.other_pci_functions"] = sorted(f"{v}:{d}" for _, v, d in functions if (v, d) != ROBIN_IDS)
    if len(robin) == 1:
        bdf = robin[0]
        obs["gpu.bdf"] = bdf
        vendor, device = (_attr(files, bdf, name, r"0x[0-9a-f]{4}") for name in ("vendor", "device"))
        if vendor and device:
            obs["gpu.vendor_device"] = f"{vendor[2:]}:{device[2:]}"
        sub_vendor, sub_device = (_attr(files, bdf, name, r"0x[0-9a-f]{4}")
                                  for name in ("subsystem_vendor", "subsystem_device"))
        if sub_vendor and sub_device:
            obs["gpu.subsystem"] = f"{sub_vendor[2:]}:{sub_device[2:]}"
        if revision := _attr(files, bdf, "revision", r"0x[0-9a-f]{2}"):
            obs["gpu.revision"] = revision[2:]
        if pci_class := _attr(files, bdf, "class", r"0x[0-9a-f]{6}"):
            obs["gpu.class"] = pci_class[2:]
        if driver := _attr(files, bdf, "driver.name", r"[-a-zA-Z0-9_]+"):
            obs["gpu.driver"] = driver
        if (resource := files.get(f"sys/bus/pci/devices/{bdf}/resource")) is not None:
            obs.update(parity.bar_observations(parse_resource(resource)))
    if (cmdline := files.get("proc/cmdline")) is not None:
        obs["guest.driver_guards_present"] = set(parity.GUARDS).issubset(cmdline.split())
    if (release := files.get("proc/sys/kernel/osrelease")) is not None and release.strip():
        obs["guest.kernel_release"] = release.strip()
    if (module := files.get("state/amdgpu_module")) is not None:
        if module.strip() not in ("absent", "present"):
            raise parity.ParityError("state/amdgpu_module must be absent or present")
        obs["guest.amdgpu_module"] = module.strip()
    if (nodes := files.get("state/dri_nodes")) is not None:
        obs["guest.drm_nodes"] = sorted(nodes.split())
    return obs


def load_provenance(path: Path) -> dict:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    schema = json.loads(PROVENANCE_SCHEMA.read_text(encoding="utf-8"))
    errors = sorted(Draft202012Validator(schema).iter_errors(doc), key=lambda e: list(e.path))
    if errors:
        raise parity.ParityError("provenance: " + "; ".join(
            f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors[:5]))
    return doc


def normalize(bundle: Path, provenance: dict, contract: dict) -> dict:
    """Physical observation record for a verified bundle and its operator provenance."""
    files, manifest_sha = verify_bundle(bundle)
    resolved = Path(bundle).resolve()
    source = resolved.relative_to(ROOT).as_posix() if resolved.is_relative_to(ROOT) else resolved.name
    cmdline = files.get("proc/cmdline")
    record = {
        "schema_version": "0.1", "contract_id": contract["contract_id"],
        "reference_profile_id": contract["reference_profile"]["id"], "side": "physical",
        "origin": provenance["origin"],
        "provenance": {
            "source": f"{source}/{MANIFEST}", "source_sha256": manifest_sha,
            "kernel_args": cmdline.split() if cmdline is not None else None,
            **{key: provenance[key] for key in (
                "board_fingerprint", "installed_bios_sha256", "bios_label", "bios_settings_state",
                "bios_settings_evidence_sha256", "boot", "guest_image_sha256", "kernel_sha256", "initrd_sha256")},
        },
        "observations": observations(files),
    }
    parity.validate(record, "observation")
    return record


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    norm = sub.add_parser("normalize", help="observation record from a verified capture bundle")
    norm.add_argument("bundle", type=Path)
    norm.add_argument("--provenance", type=Path, required=True)
    norm.add_argument("--out", type=Path, required=True, help="new file (never overwritten)")
    norm.add_argument("--contract", type=Path, default=parity.CONTRACT)
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"{args.out} exists; outputs are never overwritten")
    try:
        contract = parity.load_contract(args.contract)
        record = normalize(args.bundle, load_provenance(args.provenance), contract)
    except (parity.ParityError, OSError, ValueError, UnicodeDecodeError) as exc:
        print(f"board_capture: {exc}", file=sys.stderr)
        return 2
    parity.write(record, args.out)
    problems = parity.admissibility(record, contract)
    print(f"{record['origin']} record: {len(record['observations'])} observations; "
          + ("admissible" if not problems else "inadmissible: " + "; ".join(problems)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
