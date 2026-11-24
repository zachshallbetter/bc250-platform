"""Boot the pinned Alpine guest with the VIRT-007 Robin PCI and discovery stub."""

import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import re
import tempfile

import amdgpu_probe_boundary as boundary
import qemu_smoke
from robin_discovery_fixture import qemu_header
import robin_pci_guest_probe as probe

RESEARCH = Path(__file__).resolve().parents[1] / "research" / "virt"
MODEL_SOURCE = RESEARCH / "robin-pci" / "robin-pci-stub.c"
EVIDENCE = RESEARCH / "robin-acquisition-evidence.json"
EVIDENCE_SHA256 = "de84adf293d7af57ea278a32ed865eb1cfa3bdab9c26837153ee9e0021969967"
QEMU_REVISION = "005c61c0ef6f6ae615283440b4bb7be51b2c6ddd"
KERNEL_SHA256 = "1e8ac7aebfab3f0fcb443eae94ad320efbbda51be91b928c32ca1740b44ebe9d"
INITRD_SHA256 = "255d02822102997ba6a01e014bf602a0d6d45b8bca934e4d448f7d3a7540abea"
DRIVER_GUARDS = ("nomodeset", "module_blacklist=amdgpu", "initcall_blacklist=amdgpu_init")
KERNEL_ARGS = ("console=ttyS0,115200", "modules=loop,squashfs,sd-mod,usb-storage", "quiet", *DRIVER_GUARDS)
END = "@@ROBIN-PCI-END@@"
PCI_RESOURCE_TYPE_MASK = 0x102300  # MEM_64, PREFETCH, MEM, IO

GUEST_SCRIPT = (
    boundary.GUEST_SCRIPT
    + "; printf 'CMDLINE '; cat /proc/cmdline; "
    + "for d in /sys/bus/pci/devices/*; do "
    + "[ \"$(cat \"$d/vendor\")/$(cat \"$d/device\")\" = '0x1002/0x13fe' ] || continue; "
    + "driver=none; [ ! -L \"$d/driver\" ] || driver=$(basename \"$(readlink \"$d/driver\")\"); "
    + "echo ROBIN $(basename \"$d\") $(cat \"$d/subsystem_vendor\") $(cat \"$d/subsystem_device\") "
    + "$(cat \"$d/revision\") \"$driver\"; "
    + "head -n 6 \"$d/resource\" | while read -r lo hi flags; do echo RESOURCE \"$lo\" \"$hi\" \"$flags\"; done; "
    + "done; printf '@@%s@@\\n' ROBIN-PCI-END"
)


def parse_guest(text):
    before_end, end, _ = text.rpartition(END)
    inventory, split, details = before_end.rpartition(boundary.END)
    guest = boundary.parse_inventory(inventory + split)
    if guest is None or not end:
        return None
    cmdlines, devices, resources = [], [], []
    for line in details.splitlines():
        if line.startswith("CMDLINE "):
            cmdlines.append(line.removeprefix("CMDLINE ").split())
        elif line.startswith("ROBIN "):
            match = re.fullmatch(r"ROBIN (\S+) 0x([0-9a-f]{4}) 0x([0-9a-f]{4}) 0x([0-9a-f]{2}) ([\w.-]+)", line)
            if match is None:
                return None
            bdf, vendor, device, revision, driver = match.groups()
            devices.append({"bdf": bdf, "subsystem": f"{vendor}:{device}", "revision": revision, "driver": driver})
        elif line.startswith("RESOURCE "):
            match = re.fullmatch(r"RESOURCE (0x[0-9a-f]+) (0x[0-9a-f]+) (0x[0-9a-f]+)", line)
            if match is None:
                return None
            resources.append([int(value, 16) for value in match.groups()])
    if len(cmdlines) != 1:
        return None
    return guest | {"cmdline": cmdlines[0], "robin_devices": devices, "resources": resources}


def parse_guest_discovery(text):
    before_end, end, _ = text.rpartition(probe.END)
    inventory, split, details = before_end.rpartition(END)
    guest = parse_guest(inventory + split)
    if guest is None or not end:
        return None
    return guest | {"discovery": probe.parse_result(details)}


def inventory_serial(text, marker=END):
    before_end, end, _ = text.rpartition(marker)
    _, begin, payload = before_end.rpartition(qemu_smoke.BEGIN)
    return begin + payload + end + "\n" if begin and end else ""


def boundary_stop(guest, boot_failure, profile):
    if boot_failure or guest is None:
        return "guest_inventory_unavailable"
    if not set(DRIVER_GUARDS).issubset(guest["cmdline"]):
        return "driver_guards_missing"
    if guest["amdgpu_sysfs_module"] != "absent" or guest["drm_nodes"]:
        return "unexpected_graphics_driver_activity"
    targets = [dev for dev in guest["pci"] if (dev["vendor"], dev["device"]) == ("0x1002", "0x13fe")]
    if len(targets) != 1 or len(guest["robin_devices"]) != 1:
        return "robin_identity_missing_or_ambiguous"
    target, = targets
    device, = guest["robin_devices"]
    if device["driver"] != "none":
        return "unexpected_driver_binding"
    if (target["bdf"], target["class"], profile["subsystem"], profile["revision_id"]) != (
            device["bdf"], f"0x{profile['class']}", device["subsystem"], device["revision"]):
        return "robin_identity_mismatch"
    if len(guest["resources"]) != 6:
        return "bar_inventory_incomplete"
    expected = {bar["index"]: bar for bar in profile["bars"]}
    for index, (start, end, flags) in enumerate(guest["resources"]):
        if index not in expected:
            if (start, end, flags) != (0, 0, 0):
                return "unexpected_bar"
            continue
        bar = expected[index]
        if not start or end - start + 1 != bar["size_bytes"]:
            return "bar_size_mismatch"
        if (flags ^ int(bar["raw_linux_flags"], 16)) & PCI_RESOURCE_TYPE_MASK:
            return "bar_type_mismatch"
    return "robin_enumerated_driver_gated"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qemu", "image", "kernel", "initrd", "log", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--discovery", choices=tuple(probe.EXPECTED_STOPS),
                        help="select the guarded synthetic BAR5 guest experiment")
    args = parser.parse_args()
    if args.output.exists() or args.log.exists() or args.output.resolve() == args.log.resolve():
        parser.error("choose separate new paths for the log and report")
    baseline = json.loads(boundary.BASELINE.read_text(encoding="utf-8"))
    evidence = EVIDENCE.read_bytes()
    if hashlib.sha256(evidence).hexdigest() != EVIDENCE_SHA256:
        parser.error("PCI acquisition evidence hash mismatch")
    for path, digest in ((args.image, baseline["image"]["sha256"]), (args.kernel, KERNEL_SHA256),
                         (args.initrd, INITRD_SHA256)):
        if not path.is_file() or qemu_smoke.sha256_file(path) != digest:
            parser.error(f"guest input does not match its pin: {path}")
    binary = str(args.qemu.resolve())
    if not args.qemu.is_file():
        parser.error("the patched QEMU executable was not found")
    version = qemu_smoke.qemu_version(binary)
    if version.split()[:4] != ["QEMU", "emulator", "version", "11.1.3"]:
        parser.error("use the patched QEMU v11.1.3 build described in the research note")
    profile = json.loads(evidence)["pci_capture"]
    guest_script, marker, parse = GUEST_SCRIPT, END, parse_guest
    expected_stop = "robin_enumerated_driver_gated"
    probe_sha256 = None
    decode_record = args.discovery == "ipds-record"
    device = "robin-pci-stub"
    with (tempfile.TemporaryDirectory() if args.discovery else nullcontext()) as drive:
        drive_args = []
        if args.discovery:
            device += ",discovery=off" if args.discovery == "off" else ",discovery=on"
            if args.discovery.startswith("bad-"):
                device += f",discovery-{args.discovery}=on"
            probe_sha256 = probe.build_probe(Path(drive), decode_record=decode_record)
            drive_args = ["-drive", f"file=fat:ro:{drive},if=none,id=probe,format=raw",
                          "-device", "virtio-blk-pci,drive=probe"]
            range_checks = args.discovery == "out-of-range"
            if range_checks:
                drive_args += ["-d", "guest_errors"]
            guest_script += "; " + probe.guest_script(DRIVER_GUARDS, range_checks=range_checks,
                                                      decode_record=decode_record)
            marker, parse = probe.END, parse_guest_discovery
            expected_stop = probe.EXPECTED_STOPS[args.discovery]
        session = qemu_smoke.SerialSession(script=guest_script, end=marker, parse=parse)
        result, _ = qemu_smoke.run(binary, args.image, boundary.TIMEOUT_SECONDS, args.log, session=session, extra_args=(
            "-device", device, "-kernel", str(args.kernel), "-initrd", str(args.initrd),
            "-append", " ".join(KERNEL_ARGS), *drive_args,
        ))
    stop = boundary_stop(result["inventory"], result["failure"], profile)
    serial = args.log.read_text(encoding="utf-8")
    refusals = probe.range_refusals(serial) if args.discovery == "out-of-range" else None
    if args.discovery and stop == "robin_enumerated_driver_gated":
        stop = probe.evaluate(result["inventory"]["discovery"], refusals, require_ip_record=decode_record)
    excerpt = inventory_serial(serial, marker)
    report = {
        "issue": "VIRT-007", "profile": "q35-robin-pci-enumeration-only",
        "classification": {"origin": "derived_analysis", "verification": "unverified",
                           "availability": "not_assessed", "risk_level": "L0"},
        "qemu": {"version": version, "binary_sha256": qemu_smoke.sha256_file(binary),
                 "declared_build_base": QEMU_REVISION, "stub_source_sha256": qemu_smoke.sha256_file(MODEL_SOURCE),
                 "machine": "q35", "accelerator": "tcg", "network": "none"},
        "inputs": {"image_sha256": baseline["image"]["sha256"], "kernel_sha256": KERNEL_SHA256,
                   "initrd_sha256": INITRD_SHA256, "acquisition_sha256": EVIDENCE_SHA256},
        "timeout_seconds": boundary.TIMEOUT_SECONDS, "boot_failure": result["failure"],
        "guest": result["inventory"], "stop": stop, "driver_binding": "gated",
        "physical_device_accessed": False, "serial_sha256": qemu_smoke.sha256_file(args.log),
        "inventory_serial_sha256": hashlib.sha256(excerpt.encode()).hexdigest() if excerpt else None,
    }
    if args.discovery:
        report.update(profile="q35-robin-synthetic-discovery", discovery=args.discovery,
                      guest_probe_sha256=probe_sha256,
                      guest_probe_source_sha256=qemu_smoke.sha256_file(probe.PROBE),
                      generated_header_sha256=hashlib.sha256(qemu_header().encode()).hexdigest(),
                      expected_outcome_observed=stop == expected_stop)
    if refusals is not None:
        report["qemu_refusals"] = refusals
    if decode_record:
        report["guest_record_decoder_sha256"] = qemu_smoke.sha256_file(probe.RECORD_DECODER)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print(stop)
    return 0 if stop == expected_stop else 1


if __name__ == "__main__":
    raise SystemExit(main())
