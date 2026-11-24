"""Build and interpret the fixed VIRT-007 synthetic BAR5 guest probe."""

import hashlib
import re
import subprocess
from pathlib import Path

import pci_spike
from robin_discovery_fixture import synthetic_discovery

PROBE = Path(__file__).resolve().parents[1] / "research/virt/robin-pci/discovery-probe.s"
SIZE = 10240
END = "@@ROBIN-DISCOVERY-END@@"
NO_READY = 40


def build_probe(directory):
    mc = pci_spike.find_llvm_tool("llvm-mc")
    objcopy = pci_spike.find_llvm_tool("llvm-objcopy")
    readelf = pci_spike.find_llvm_tool("llvm-readelf")
    if not (mc and objcopy and readelf):
        raise ValueError("llvm-mc, llvm-objcopy and llvm-readelf are required")
    obj, raw = directory / "probe.o", directory / "probe.raw"
    subprocess.run([mc, "-triple=x86_64-linux-gnu", "-filetype=obj", str(PROBE), "-o", str(obj)],
                   check=True, timeout=60)
    relocs = subprocess.run([readelf, "-r", str(obj)], check=True, capture_output=True, text=True, timeout=60)
    if "R_X86_64" in relocs.stdout:
        raise ValueError("guest probe must have no relocations")
    subprocess.run([objcopy, "-O", "binary", "-j", ".text", str(obj), str(raw)], check=True, timeout=60)
    binary = pci_spike.elf_wrap(raw.read_bytes())
    (directory / "robinprobe").write_bytes(binary)
    obj.unlink()
    raw.unlink()
    return hashlib.sha256(binary).hexdigest()


def guest_script(guards):
    return (
        "guard=ok; for guard_arg in " + " ".join(guards) + "; do "
        "case \" $(cat /proc/cmdline) \" in *\" $guard_arg \"*) ;; *) guard=missing;; esac; done; "
        "set --; for d in /sys/bus/pci/devices/*; do "
        "[ \"$(cat \"$d/vendor\")/$(cat \"$d/device\")\" != '0x1002/0x13fe' ] || set -- \"$@\" \"$d\"; done; "
        "status=90; if [ \"$guard\" = ok ] && [ \"$#\" -eq 1 ] && "
        "[ ! -L \"$1/driver\" ] && [ ! -d /sys/module/amdgpu ]; then "
        "echo 1 > \"$1/enable\" && mkdir -p /mnt/probe && "
        "mount -t vfat -o ro /dev/vda1 /mnt/probe && "
        "/mnt/probe/robinprobe \"$1/resource5\" > /tmp/robin-discovery.bin; status=$?; fi; "
        "echo DISCOVERY_EXIT \"$status\"; "
        "if [ \"$status\" -eq 0 ]; then "
        "echo DISCOVERY_BYTES $(wc -c < /tmp/robin-discovery.bin); "
        "echo DISCOVERY_SHA256 $(sha256sum /tmp/robin-discovery.bin | cut -d ' ' -f 1); fi; "
        "printf '@@%s@@\\n' ROBIN-DISCOVERY-END"
    )


def parse_result(details):
    announced = [line for line in details.splitlines() if line.startswith("DISCOVERY_")]
    rows = re.findall(r"^DISCOVERY_EXIT ([0-9]{1,3})$", details, re.M)
    counts = re.findall(r"^DISCOVERY_BYTES ([0-9]{1,5})$", details, re.M)
    hashes = re.findall(r"^DISCOVERY_SHA256 ([0-9a-f]{64})$", details, re.M)
    if len(rows) != 1:
        return None
    status = int(rows[0])
    if status == 0 and len(announced) == 3 and len(counts) == len(hashes) == 1:
        return {"exit_code": status, "bytes_read": int(counts[0]), "sha256": hashes[0]}
    if status != 0 and len(announced) == 1:
        return {"exit_code": status, "bytes_read": 0, "sha256": None}
    return None


def evaluate(observed):
    if observed is None:
        return "discovery_report_incomplete"
    if observed["exit_code"] == NO_READY:
        return "discovery_readiness_unavailable"
    if observed["exit_code"]:
        return "discovery_probe_failed"
    if observed["bytes_read"] != SIZE:
        return "discovery_size_mismatch"
    if observed["sha256"] != hashlib.sha256(synthetic_discovery(SIZE)).hexdigest():
        return "discovery_digest_mismatch"
    return "synthetic_discovery_read_driver_gated"
