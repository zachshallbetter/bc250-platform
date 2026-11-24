"""Build and interpret the fixed VIRT-007 synthetic BAR5 guest probe."""

import hashlib
import re
import subprocess
from pathlib import Path

import pci_spike
from robin_discovery_fixture import corrupt_checksum, corrupt_ipds_directory, synthetic_discovery, validate_discovery

PROBE = Path(__file__).resolve().parents[1] / "research/virt/robin-pci/discovery-probe.s"
RECORD_DECODER = PROBE.with_name("decode-ipds-record.sh")
SIZE = 10240
END = "@@ROBIN-DISCOVERY-END@@"
NO_READY = 40
BAD_CHECKSUM = 43
RANGE_REJECTED = 45
BAD_IPDS_CHECKSUM = 47
BAD_IPDS_BOUNDS = 48
BAD_IPDS_RECORD = 49
EXPECTED_STOPS = {
    "on": "synthetic_discovery_read_driver_gated",
    "off": "discovery_readiness_unavailable",
    "bad-checksum": "discovery_checksum_rejected_driver_gated",
    "out-of-range": "discovery_range_reads_rejected_driver_gated",
    "bad-ipds-checksum": "discovery_ipds_checksum_rejected_driver_gated",
    "bad-ipds-bounds": "discovery_ipds_bounds_rejected_driver_gated",
    "ipds-record": "synthetic_ipds_record_decoded_driver_gated",
}
PAYLOAD_STOPS = {
    0: EXPECTED_STOPS["on"], BAD_CHECKSUM: EXPECTED_STOPS["bad-checksum"],
    BAD_IPDS_CHECKSUM: EXPECTED_STOPS["bad-ipds-checksum"], BAD_IPDS_BOUNDS: EXPECTED_STOPS["bad-ipds-bounds"],
    BAD_IPDS_RECORD: "discovery_ipds_record_rejected",
}
RANGE_REFUSALS = ["indexed read 0x1fffefffc", "indexed read 0x1ffff2800", "BAR5 read 0x8"]


def build_probe(directory, *, decode_record=False):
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
    if decode_record:
        (directory / RECORD_DECODER.name).write_bytes(RECORD_DECODER.read_bytes())
    obj.unlink()
    raw.unlink()
    return hashlib.sha256(binary).hexdigest()


def guest_script(guards, range_checks=False, *, decode_record=False):
    range_arg = " range" if range_checks else ""
    command = (f'sh /mnt/probe/{RECORD_DECODER.name} --read-bar "$1/resource5"' if decode_record else
               f'/mnt/probe/robinprobe "$1/resource5"{range_arg} > /tmp/robin-discovery.bin')
    payload_statuses = "|".join(str(status) for status in PAYLOAD_STOPS)
    return (
        "guard=ok; for guard_arg in " + " ".join(guards) + "; do "
        "case \" $(cat /proc/cmdline) \" in *\" $guard_arg \"*) ;; *) guard=missing;; esac; done; "
        "set --; for d in /sys/bus/pci/devices/*; do "
        "[ \"$(cat \"$d/vendor\")/$(cat \"$d/device\")\" != '0x1002/0x13fe' ] || set -- \"$@\" \"$d\"; done; "
        "status=90; if [ \"$guard\" = ok ] && [ \"$#\" -eq 1 ] && "
        "[ ! -L \"$1/driver\" ] && [ ! -d /sys/module/amdgpu ]; then "
        "echo 1 > \"$1/enable\" && mkdir -p /mnt/probe && "
        "mount -t vfat -o ro /dev/vda1 /mnt/probe && "
        f"{command}; status=$?; fi; "
        "echo DISCOVERY_EXIT \"$status\"; "
        f"case \"$status\" in {payload_statuses}) "
        "echo DISCOVERY_BYTES $(wc -c < /tmp/robin-discovery.bin); "
        "echo DISCOVERY_SHA256 $(sha256sum /tmp/robin-discovery.bin | cut -d ' ' -f 1);; esac; "
        "printf '@@%s@@\\n' ROBIN-DISCOVERY-END"
    )


def parse_result(details):
    announced = [line for line in details.splitlines() if line.startswith("DISCOVERY_")]
    rows = re.findall(r"^DISCOVERY_EXIT ([0-9]{1,3})$", details, re.M)
    counts = re.findall(r"^DISCOVERY_BYTES ([0-9]{1,5})$", details, re.M)
    hashes = re.findall(r"^DISCOVERY_SHA256 ([0-9a-f]{64})$", details, re.M)
    records = re.findall(r"^DISCOVERY_IP_RECORD ([0-9]{1,5}) ([0-9]{1,3}) ([0-9]{1,3}) ([0-9]{1,3}) ([0-9]{1,3})$",
                         details, re.M)
    if len(rows) != 1:
        return None
    status = int(rows[0])
    payload_expected = status in PAYLOAD_STOPS
    if payload_expected and len(counts) == len(hashes) == 1:
        result = {"exit_code": status, "bytes_read": int(counts[0]), "sha256": hashes[0]}
        if len(announced) == 3:
            return result
        if status == 0 and len(announced) == 4 and len(records) == 1:
            hwid, instance, *version = map(int, records[0])
            if hwid <= 65535 and all(value <= 255 for value in (instance, *version)):
                return result | {"ip_record": {"hardware_id": hwid, "instance": instance, "ip_version": version}}
    if not payload_expected and len(announced) == 1:
        return {"exit_code": status, "bytes_read": 0, "sha256": None}
    return None


def range_refusals(log):
    _, sep, stderr = log.partition("\n--- qemu stderr ---\n")
    return re.findall(r"^robin-pci-stub: refused (.+)$", stderr, re.M) if sep else []


def evaluate(observed, refusals=None, *, require_ip_record=False):
    if observed is None:
        return "discovery_report_incomplete"
    status = observed["exit_code"]
    if status == NO_READY:
        return "discovery_readiness_unavailable"
    if status == RANGE_REJECTED:
        return (EXPECTED_STOPS["out-of-range"] if refusals == RANGE_REFUSALS
                else "discovery_range_refusals_missing_or_unexpected")
    if status not in PAYLOAD_STOPS:
        return "discovery_probe_failed"
    if observed["bytes_read"] != SIZE:
        return "discovery_size_mismatch"
    expected = synthetic_discovery(SIZE)
    if status == BAD_CHECKSUM:
        expected = corrupt_checksum(expected)
    elif status in (BAD_IPDS_CHECKSUM, BAD_IPDS_BOUNDS):
        expected = corrupt_ipds_directory(expected, bounds=status == BAD_IPDS_BOUNDS)
    if observed["sha256"] != hashlib.sha256(expected).hexdigest():
        return "discovery_digest_mismatch"
    if require_ip_record and status == 0:
        record = observed.get("ip_record")
        if record is None:
            return "discovery_ipds_record_missing"
        reference = validate_discovery(expected)
        if any(record[key] != reference[key] for key in ("hardware_id", "instance", "ip_version")):
            return "discovery_ipds_record_mismatch"
        return EXPECTED_STOPS["ipds-record"]
    return PAYLOAD_STOPS[status]
