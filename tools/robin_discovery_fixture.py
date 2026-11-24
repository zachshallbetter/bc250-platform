"""Replay the VIRT-007 indexed discovery read in a synthetic Python fixture."""

import argparse
import hashlib
import json
from pathlib import Path
import struct

RESEARCH = Path(__file__).resolve().parents[1] / "research" / "virt"
MANIFEST = RESEARCH / "robin-discovery-fixture.json"
EVIDENCE = RESEARCH / "robin-acquisition-evidence.json"

# Linux v6.18.52 uses dword register indices. Accesses here use byte offsets.
MM_INDEX = 0x00
MM_DATA = 0x04
MM_INDEX_HI = 0x18
READ_ENABLE = 1 << 31
WORD = struct.Struct("<I")
HEADER = struct.Struct("<I4H")
TABLE = struct.Struct("<4H")
IPDS = struct.Struct("<4sHHIH")
IP_RECORD = struct.Struct("<H6B")
SIGNATURE = 0x28211407
TABLE_OFFSET = HEADER.size + 6 * TABLE.size
DIE_OFFSET = TABLE_OFFSET + 80
TEST_HW_ID = 0xFF00


class FixtureStop(ValueError):
    def __init__(self, reason, offset=None):
        super().__init__(reason)
        self.reason = reason
        self.offset = offset


def checksum(data):
    return sum(data) & 0xFFFF


def synthetic_discovery(buffer_size):
    """Generate one fictional IP descriptor from the published structure layout."""
    record = IP_RECORD.pack(TEST_HW_ID, 0, 1, 1, 2, 3, 0) + WORD.pack(0)
    die = struct.pack("<HH", 0, 1) + record
    ipds = IPDS.pack(b"IPDS", 2, 80 + len(die), 0, 1)
    directory = (ipds + struct.pack("<HH", 0, DIE_OFFSET)).ljust(80, b"\0") + die
    tables = TABLE.pack(TABLE_OFFSET, checksum(directory), len(directory), 0) + bytes(5 * TABLE.size)
    body = struct.pack("<H", TABLE_OFFSET + len(directory)) + tables + directory
    header = struct.pack("<I3H", SIGNATURE, 0, 0, checksum(body))
    return (header + body).ljust(buffer_size, b"\0")


def corrupt_checksum(buffer):
    return buffer[:8] + bytes([buffer[8] ^ 1]) + buffer[9:]


def corrupt_ipds_directory(buffer, *, bounds):
    """Change only the selected IPDS directory field and repair the outer sum."""
    changed = bytearray(buffer)
    if bounds:
        struct.pack_into("<H", changed, HEADER.size, len(buffer) - WORD.size)
    else:
        changed[HEADER.size + 2] ^= 1
    declared_size = HEADER.unpack_from(changed)[-1]
    struct.pack_into("<H", changed, 8, checksum(changed[10:declared_size]))
    return bytes(changed)


def validate_discovery(buf):
    """Check the signatures, bounds and sums for the fixture's one-table format."""
    if len(buf) < TABLE_OFFSET:
        raise FixtureStop("invalid_discovery_header")
    signature, major, minor, expected, size = HEADER.unpack_from(buf)
    if (signature, major, minor) != (SIGNATURE, 0, 0) or not DIE_OFFSET + 4 <= size <= len(buf):
        raise FixtureStop("invalid_discovery_header")
    if checksum(buf[10:size]) != expected:
        raise FixtureStop("invalid_discovery_checksum")
    offset, expected, extent, _ = TABLE.unpack_from(buf, HEADER.size)
    if offset != TABLE_OFFSET or offset + extent != size:
        raise FixtureStop("invalid_discovery_table_bounds")
    if any(buf[HEADER.size + TABLE.size:offset]):
        raise FixtureStop("unsupported_discovery_layout")
    if checksum(buf[offset:size]) != expected:
        raise FixtureStop("invalid_discovery_table_checksum")
    signature, version, length, _, dies = IPDS.unpack_from(buf, offset)
    die_id, die_offset = struct.unpack_from("<HH", buf, offset + IPDS.size)
    header_id, records = struct.unpack_from("<HH", buf, DIE_OFFSET)
    pos = DIE_OFFSET + 4
    if ((signature, version, length, dies, die_id, die_offset, header_id, records)
            != (b"IPDS", 2, extent, 1, 0, DIE_OFFSET, 0, 1) or pos + IP_RECORD.size > size):
        raise FixtureStop("unsupported_discovery_layout")
    hw_id, instance, bases, major, minor, revision, _ = IP_RECORD.unpack_from(buf, pos)
    if bases != 1 or pos + IP_RECORD.size + WORD.size != size:
        raise FixtureStop("unsupported_discovery_layout")
    return {"table_size": size, "ipds_version": version, "hardware_id": hw_id,
            "instance": instance, "ip_version": [major, minor, revision]}


class IndexedDiscovery:
    """Memory-only BAR5 model for the selected source profile and fixture buffer."""

    def __init__(self, registers, start, buffer):
        self.registers = registers
        self.start = start
        self.buffer = buffer
        self.index = self.index_hi = None
        self.trace = []

    def write(self, offset, value):
        self.trace.append(("write32", offset, value))
        if offset == MM_INDEX and READ_ENABLE <= value <= 0xFFFFFFFF and value % WORD.size == 0:
            self.index = value & (READ_ENABLE - 1)
        elif offset == MM_INDEX_HI and value == self.start >> 31:
            self.index_hi = value
        else:
            raise FixtureStop("unmodeled_write", offset)

    def read(self, offset):
        self.trace.append(("read32", offset, None))
        if offset in self.registers:
            value = self.registers[offset]
        elif offset == MM_DATA:
            if self.index is None or self.index_hi is None:
                raise FixtureStop("index_unset", offset)
            relative = ((self.index_hi << 31) | self.index) - self.start
            if not 0 <= relative <= len(self.buffer) - WORD.size:
                raise FixtureStop("address_outside_discovery", offset)
            value, = WORD.unpack_from(self.buffer, relative)
        else:
            raise FixtureStop("unmodeled_read", offset)
        self.trace[-1] = ("read32", offset, value)
        return value


def load_profile():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    read_size = manifest["discovery_bytes"]
    distance_from_end = manifest["distance_from_vram_end_bytes"]
    if (read_size, distance_from_end, manifest["driver_binding"]) != (10 << 10, 64 << 10, "gated"):
        raise ValueError("manifest exceeds the supported discovery scope")
    evidence_bytes = EVIDENCE.read_bytes()
    evidence_digest = hashlib.sha256(evidence_bytes).hexdigest()
    if evidence_digest != manifest["acquisition_evidence_sha256"]:
        raise ValueError("acquisition evidence hash mismatch")
    evidence = json.loads(evidence_bytes)
    if evidence["discovery"]["stable_upstream_reference"]["revision"] != manifest["linux_reference"]:
        raise ValueError("Linux reference pin mismatch")
    registers = {row["name"]: (int(row["bar5_offset"], 16), int(row["value"], 16))
                 for row in evidence["register_observations"]["repeated_values"]}
    return manifest, evidence, registers, evidence_digest


def qemu_header():
    manifest, evidence, registers, _ = load_profile()
    ready_offset, ready = registers["MP0.MP0_SMN_C2PMSG_33"]
    size_offset, size_mib = registers["NBIO.RCC_DEV0_EPF0_RCC_CONFIG_MEMSIZE"]
    start = int(evidence["discovery"]["inferred_vram_relative_offset_for_captured_8192_mib"], 16)
    size = manifest["discovery_bytes"]
    defines = {"ROBIN_READY_OFFSET": ready_offset, "ROBIN_READY_VALUE": ready, "ROBIN_SIZE_OFFSET": size_offset,
               "ROBIN_SIZE_MIB": size_mib, "ROBIN_DISCOVERY_START": start, "ROBIN_MM_INDEX": MM_INDEX,
               "ROBIN_MM_DATA": MM_DATA, "ROBIN_MM_INDEX_HI": MM_INDEX_HI, "ROBIN_READ_ENABLE": READ_ENABLE}
    payload = synthetic_discovery(size).rstrip(b"\0")
    rows = ["    " + ", ".join(f"0x{value:02x}" for value in payload[i:i + 12]) + ","
            for i in range(0, len(payload), 12)]
    nominal = synthetic_discovery(size)
    patches = []
    for suffix, modified in (("checksum", corrupt_ipds_directory(nominal, bounds=False)),
                             ("bounds", corrupt_ipds_directory(nominal, bounds=True))):
        patches.append(f"static const RobinDiscoveryPatch robin_ipds_bad_{suffix}[] = {{")
        for offset in range(0, HEADER.size + TABLE.size, WORD.size):
            mask = WORD.unpack_from(nominal, offset)[0] ^ WORD.unpack_from(modified, offset)[0]
            if mask:
                patches.append(f"    {{ 0x{offset:x}, 0x{mask:08x}U }},")
        patches.append("};")
    return "\n".join([
        "/* Generated by tools/robin_discovery_fixture.py --qemu-header. Synthetic data only. */",
        *(f"#define {name} 0x{value:x}ULL" for name, value in defines.items()),
        f"static const uint8_t robin_discovery[{size}] = {{", *rows, "};", "",
        "typedef struct RobinDiscoveryPatch { uint32_t offset; uint32_t mask; } RobinDiscoveryPatch;",
        *patches, "",
    ])


def run(scenario):
    manifest, evidence, registers, evidence_digest = load_profile()
    expected_stop = manifest["expected_stop"][scenario]
    read_size = manifest["discovery_bytes"]
    distance_from_end = manifest["distance_from_vram_end_bytes"]
    ready_offset, ready = registers["MP0.MP0_SMN_C2PMSG_33"]
    size_offset, size_mib = registers["NBIO.RCC_DEV0_EPF0_RCC_CONFIG_MEMSIZE"]
    start = int(evidence["discovery"]["inferred_vram_relative_offset_for_captured_8192_mib"], 16)
    buffer = synthetic_discovery(read_size)
    if scenario == "bad-checksum":
        buffer = corrupt_checksum(buffer)
    device = IndexedDiscovery({ready_offset: ready if scenario != "not-ready" else 0,
                               size_offset: size_mib}, start, buffer)

    decoded, failure = None, None
    result = bytearray()
    try:
        if not device.read(ready_offset) & READ_ENABLE:
            raise FixtureStop("readiness_unmodeled", ready_offset)
        observed_start = (device.read(size_offset) << 20) - distance_from_end
        last_hi = None
        for pos in range(observed_start, observed_start + read_size, WORD.size):
            device.write(MM_INDEX, (pos & 0xFFFFFFFF) | READ_ENABLE)
            hi = pos >> 31
            if hi != last_hi:
                device.write(MM_INDEX_HI, hi)
                last_hi = hi
            result.extend(WORD.pack(device.read(MM_DATA)))
        decoded = validate_discovery(result)
        stop = "discovery_validated_driver_binding_gated"
    except FixtureStop as exc:
        stop = exc.reason
        failure = {"reason": stop, "offset": hex(exc.offset) if exc.offset is not None else None}

    return {
        "issue": "VIRT-007", "profile": manifest["profile"], "scenario": scenario,
        "classification": {"origin": "synthetic_model", "verification": "unverified",
                           "availability": "not_assessed", "risk_level": "L0"},
        "acquisition_evidence_sha256": evidence_digest, "linux_reference": manifest["linux_reference"],
        "vram_relative_start": hex(start), "bytes_read": len(result),
        "synthetic_buffer_sha256": hashlib.sha256(result).hexdigest() if result else None,
        "access_count": len(device.trace), "trace_sha256": hashlib.sha256(
            json.dumps(device.trace, separators=(",", ":")).encode()).hexdigest(),
        "decoded": decoded, "stop": stop, "failure": failure,
        "expected_outcome_observed": stop == expected_stop,
        "driver_binding": "gated", "physical_device_accessed": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("nominal", "not-ready", "bad-checksum"), default="nominal")
    parser.add_argument("--qemu-header", action="store_true",
                        help="emit C definitions for the generated synthetic BAR5 fixture")
    args = parser.parse_args()
    if args.qemu_header:
        if args.scenario != "nominal":
            parser.error("the QEMU header uses the nominal synthetic fixture")
        print(qemu_header(), end="")
        return 0
    report = run(args.scenario)
    print(json.dumps(report, indent=2))
    return 0 if report["expected_outcome_observed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
