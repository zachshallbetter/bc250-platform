"""VIRT-007 read-only PCI inventory in the pinned, offline QEMU guest."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil

import qemu_smoke

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "research/virt/qemu-baseline/generic-qemu-manifest.json"
END = "@@VIRT007-END@@"
TIMEOUT_SECONDS = 90
EDU = ("0x1234", "0x11e8", "0x00ff00")
SKILLFISH2_IDS = {"0x13fe", "0x143f"}
PCI_ROW = re.compile(r"PCI [0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7] 0x[0-9a-f]{4} 0x[0-9a-f]{4} 0x[0-9a-f]{6}")
GUEST_SCRIPT = (
    qemu_smoke.INVENTORY
    + "; if [ -d /sys/module/amdgpu ]; then echo AMDGPU_MODULE present; else echo AMDGPU_MODULE absent; fi; "
    + "if [ -d /dev/dri ]; then for n in /dev/dri/card* /dev/dri/renderD*; "
    + "do [ ! -c \"$n\" ] || echo DRM_NODE \"$n\"; done; fi; "
    + "printf '@@%s@@\\n' VIRT007-END"
)


def parse_inventory(text):
    serial = inventory_serial(text)
    guest = qemu_smoke.parse_inventory(serial)
    if guest is None:
        return None
    inventory, _, extras = serial.partition(qemu_smoke.END)
    if any(not PCI_ROW.fullmatch(line) for line in inventory.splitlines() if line.startswith("PCI ")):
        return None
    module = [line.split()[1] for line in extras.splitlines()
              if line in ("AMDGPU_MODULE present", "AMDGPU_MODULE absent")]
    if len(module) != 1:
        return None
    return {
        "kernel": guest["kernel"],
        "arch": guest["arch"],
        "pci": guest["pci"],
        "amdgpu_sysfs_module": module[0],
        "drm_nodes": [line.split()[1] for line in extras.splitlines() if line.startswith("DRM_NODE /dev/dri/")],
    }


def inventory_serial(text):
    """Return the complete marked inventory section, excluding console banners and command echo."""
    before_end, end, _ = text.rpartition(END)
    _, begin, inventory = before_end.rpartition(qemu_smoke.BEGIN)
    return begin + inventory + end + "\n" if begin and end else ""


def probe_boundary(guest, boot_failure):
    if boot_failure or guest is None:
        return "guest_inventory_unavailable"
    if any(row["vendor"] == "0x1002" and row["device"] in SKILLFISH2_IDS for row in guest["pci"]):
        return "unexpected_skillfish2_identity"
    if not any((row["vendor"], row["device"], row["class"]) == EDU for row in guest["pci"]):
        return "edu_control_missing"
    return "robin_pci_function_absent"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.log.exists() or args.output.resolve() == args.log.resolve():
        parser.error("choose separate new paths for the log and output")
    qemu = shutil.which("qemu-system-x86_64")
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    if not qemu or qemu_smoke.sha256_file(qemu) != baseline["qemu"]["binary_sha256"]:
        parser.error("QEMU binary does not match the baseline pin")
    if not args.image.is_file() or qemu_smoke.sha256_file(args.image) != baseline["image"]["sha256"]:
        parser.error("guest ISO does not match the baseline pin")

    session = qemu_smoke.SerialSession(script=GUEST_SCRIPT, end=END, parse=parse_inventory)
    result, _ = qemu_smoke.run(qemu, args.image, TIMEOUT_SECONDS, args.log, session=session,
                               extra_args=("-device", "edu"))
    stop = probe_boundary(result["inventory"], result["failure"])
    inventory_log = inventory_serial(args.log.read_text(encoding="utf-8"))
    record = {
        "issue": "VIRT-007",
        "classification": {"origin": "derived_analysis", "verification": "unverified",
                           "availability": "not_assessed", "risk_level": "L0"},
        "qemu": {key: baseline["qemu"][key] for key in ("version", "binary_sha256", "accelerator", "machine", "network")},
        "image_sha256": baseline["image"]["sha256"],
        "timeout_seconds": TIMEOUT_SECONDS,
        "boot_failure": result["failure"],
        "guest": result["inventory"],
        "stop": stop,
        "amdgpu_probe_triggered_by_harness": False,
        "serial_sha256": qemu_smoke.sha256_file(args.log),
        "inventory_serial_sha256": hashlib.sha256(inventory_log.encode("utf-8")).hexdigest() if inventory_log else None,
    }
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
        handle.write("\n")
    print(stop)
    return 0 if stop == "robin_pci_function_absent" else 1


if __name__ == "__main__":
    raise SystemExit(main())
