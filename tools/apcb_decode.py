"""Read-only decoder for the AMD APCB (AGESA configuration block) in a BC-250 SPI image.

Locates the APCB through the BIOS directory (type 0x60, found by
tools/bios_profile.py) and decodes its header, groups, entries and, where an
entry uses the parameter-list format, every parameter: token, size, value and
the image offsets of its attribute word and value bytes.

Format source: oxidecomputer/amd-apcb at commit APCB_FORMAT_SOURCE (V2_HEADER,
GROUP_HEADER, ENTRY_HEADER, the GroupId and per-group entry-id enums, and the
"Naples" ParameterAttributes list: u32 attribute words ending in token 0x1FFF,
followed by the packed values). Token names come from that crate's
ParameterTokenConfig and are recorded as source names: they were written for
other AMD platforms, and a name does not establish what a token means here.

It never executes firmware, writes an image or touches hardware. Images are
untrusted input: every offset and length is bounds-checked, and anything that
does not decode is reported with status UNKNOWN and a reason, never dropped.
The full decode contains configuration values copied from the image, so it is
written only where the caller says (keep real-image output in the git-ignored
firmware-dumps/).
"""
import argparse
import hashlib
import importlib.util
import json
import struct
import sys
from pathlib import Path

DECODER = {"tool": "tools/apcb_decode.py", "version": "0.2"}
APCB_FORMAT_SOURCE = "oxidecomputer/amd-apcb src/ondisk.rs @ 1ec66d607de2437813cdd9ffa91719a4b163b3cf"
APCB_SIGNATURE = b"APCB"
V2_HEADER_SIZE = 0x20
GROUP_HEADER_SIZE = 0x10
ENTRY_HEADER_SIZE = 0x10
TOKEN_LIMIT = 0x1FFF
MAX_PARAMETERS = 1024

GROUP_NAMES = {0x1701: "Psp", 0x1702: "Ccx", 0x1703: "Df", 0x1704: "Memory", 0x1705: "Gnb",
               0x1706: "Fch", 0x1707: "Cbs", 0x1708: "Oem", 0x3000: "Token"}
# Entry ids per group that amd-apcb names (only those its enums map to a number).
ENTRY_NAMES = {
    0x1701: {0x01: "DefaultParameters", 0x02: "Parameters", 0x60: "BoardIdGettingMethod"},
    0x1702: {0x03: "DefaultParameters", 0x04: "Parameters"},
    0x1703: {0x05: "DefaultParameters", 0x06: "Parameters", 0xCC: "SlinkConfig", 0xCD: "XgmiTxEq",
             0xD0: "XgmiPhyOverride"},
    0x1704: {0x07: "DefaultParameters", 0x08: "Parameters", 0x31: "DimmInfoSmbus",
             0x50: "ConsoleOutControl", 0x51: "EventControl", 0x52: "ErrorOutControl",
             0x53: "ExtVoltageControl"},
    0x1705: {0x09: "DefaultParameters", 0x0A: "Parameters", 0x1001: "EarlyPcieConfig"},
    0x1706: {0x0B: "DefaultParameters", 0x0C: "Parameters"},
    0x1707: {0x0D: "DefaultParameters", 0x0E: "Parameters"},
}
# ParameterTokenConfig names other than the generic Cbs00..CbsFF.
TOKEN_NAMES = {
    0x0101: "CcxMinSevAsid",
    0x0301: "DfGmiEncrypt", 0x0302: "DfXgmiEncrypt", 0x0303: "DfSaveRestoreMemEncrypt",
    0x0304: "DfSysStorageAtTopOfMem", 0x0305: "DfProbeFilter", 0x0306: "DfBottomIo",
    0x0307: "DfMemInterleaving", 0x0308: "DfMemInterleavingSize", 0x0309: "DfMemInterleavingHash",
    0x030A: "DfPciMmioSize", 0x030B: "DfCakeCrcThreshPerfBounds", 0x030C: "DfMemClear",
    0x0701: "MemBottomIo", 0x0702: "MemHoleRemapping", 0x0703: "MemLimitToBelow1TiB",
    0x0704: "MemUserTimingMode", 0x0705: "MemClockValue", 0x0706: "MemEnableChipSelectInterleaving",
    0x0707: "MemEnableChannelInterleaving", 0x0708: "MemEnableEccFeature", 0x0709: "MemEnablePowerDown",
    0x070A: "MemEnableParity", 0x070B: "MemEnableBankSwizzle", 0x070C: "MemEnableClearing",
    0x070D: "MemUmaMode", 0x070E: "MemUmaSize", 0x070F: "MemRestoreControl",
    0x0710: "MemSaveMemContextControl", 0x0711: "MemIsCapsuleMode", 0x0712: "MemForceTraining",
    0x0713: "MemDimmTypeMixedConfig", 0x0714: "MemEnableAmp", 0x0715: "MemDramDoubleRefreshRate",
    0x0716: "MemPmuTrainingMode", 0x0717: "MemEccRedirection", 0x0718: "MemScrubDramRate",
    0x0719: "MemScrubL2Rate", 0x071A: "MemScrubL3Rate", 0x071B: "MemScrubInstructionCacheRate",
    0x071C: "MemScrubDataCacheRate", 0x071D: "MemEccSyncFlood", 0x071E: "MemEccSymbolSize",
    0x071F: "MemDqsTrainingControl", 0x0720: "MemUmaAbove4GiB", 0x0721: "MemUmaAlignment",
    0x0722: "MemEnableAllClocks", 0x0723: "MemBusFrequencyLimit", 0x0724: "MemPowerDownMode",
    0x0725: "MemIgnoreSpdChecksum", 0x0726: "MemModeUnganged", 0x0727: "MemQuadRankCapable",
    0x0728: "MemRdimmCapable", 0x0729: "MemLrdimmCapable", 0x072A: "MemUdimmCapable",
    0x072B: "MemSodimmCapable", 0x072C: "MemEnableDoubleRefreshRate", 0x072D: "MemDimmTypeDdr4Capable",
    0x072E: "MemDimmTypeDdr3Capable", 0x072F: "MemDimmTypeLpddr3Capable", 0x0730: "MemEnableZqReset",
    0x0731: "MemEnableBankGroupSwap", 0x0732: "MemEnableOdtsCmdThrottle", 0x0733: "MemEnableSwCmdThrottle",
    0x0734: "MemEnableForcePowerDownThrotle", 0x0735: "MemOdtsCmdThrottleCycles",
    0x0736: "MemSwCmdThrottleCycles", 0x0737: "MemDimmSensorConf", 0x0738: "MemDimmSensorUpper",
    0x0739: "MemDimmSensorLower", 0x073A: "MemDimmSensorCritical", 0x073B: "MemDimmSensorResolution",
    0x073C: "MemAutoRefreshFineGranMode", 0x073D: "MemEnablePState", 0x073E: "MemSolderedDown",
    0x073F: "MemDdrRouteBalancedTee", 0x0740: "MemEnableMbistTest", 0x0746: "MemEnableTsme",
    0x074A: "MemPlatformSpecificErrorHandling", 0x074B: "MemEnableTemperatureControlledRefresh",
    0x074D: "MemEnableBankGroupSwapAlt", 0x074E: "MemEnd",
    0x1801: "GnbBmcSocketNumber", 0x1802: "GnbBmcStartLane", 0x1803: "GnbBmcEndLane",
    0x1804: "GnbBmcDevice", 0x1805: "GnbBmcFunction", 0x1806: "GnbPcieResetControl", 0x1807: "GnbEnd",
    0x1C01: "FchConsoleOutEnable", 0x1C02: "FchConsoleOutSerialPort", 0x1C03: "FchSmbusSpeed",
    0x1C04: "FchEnd",
}
PARAMETER_ENTRY_IDS = {(g, e) for g, ids in ENTRY_NAMES.items() for e, n in ids.items()
                       if n in ("DefaultParameters", "Parameters")}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def _token_name(group_id, token):
    if group_id == 0x1707 and token <= 0xFF:
        return f"Cbs{token:02x}"
    return TOKEN_NAMES.get(token, "UNKNOWN")


def decode_parameters(body, body_offset, group_id):
    """Decode an amd-apcb ParameterAttributes list; returns (parameters, status, reason)."""
    attributes, pos = [], 0
    while True:
        if len(attributes) > MAX_PARAMETERS:
            return [], "UNKNOWN", "more than MAX_PARAMETERS attribute words"
        if pos + 4 > len(body):
            return [], "UNKNOWN", "attribute list has no 0x1FFF terminator"
        word = struct.unpack_from("<I", body, pos)[0]
        token = word >> 8 & 0x1FFF
        if token == TOKEN_LIMIT:
            values_at = pos + 4
            break
        attributes.append((pos, word))
        pos += 4
    params, cursor = [], values_at
    for index, (attr_pos, word) in enumerate(attributes):
        size = (word >> 21 & 0x7) + 1
        token = word >> 8 & 0x1FFF
        item = {"index": index, "token": token, "source_name": _token_name(group_id, token),
                "time_point": word & 0xFF, "size": size,
                "attribute_offset": body_offset + attr_pos, "value_offset": body_offset + cursor,
                "reserved": word >> 24}
        if size not in (1, 2, 4, 8):
            item.update(value=None, status="UNKNOWN", reason=f"value size {size} is not 1, 2, 4 or 8")
        elif cursor + size > len(body):
            item.update(value=None, status="UNKNOWN", reason="value runs past the entry")
        else:
            item.update(value=int.from_bytes(body[cursor:cursor + size], "little"), status="decoded")
            cursor += size
        params.append(item)
    return params, "decoded", None, len(body) - cursor


def decode_apcb(data, base_offset=0):
    """Decode APCB bytes. `base_offset` is where `data` starts in the image (for image offsets)."""
    out = {"decoder": dict(DECODER), "format_source": APCB_FORMAT_SOURCE, "image_offset": base_offset,
           "status": "decoded", "reason": None, "header": None, "groups": []}
    if len(data) < V2_HEADER_SIZE or data[:4] != APCB_SIGNATURE:
        out.update(status="UNKNOWN", reason="no APCB signature")
        return out
    _, header_size, version, apcb_size, instance, checksum = struct.unpack_from("<4sHHIIB", data, 0)
    out["header"] = {"header_size": header_size, "version": version, "apcb_size": apcb_size,
                     "unique_apcb_instance": instance, "checksum_byte": checksum}
    if header_size < V2_HEADER_SIZE or apcb_size < header_size or apcb_size > len(data):
        out.update(status="UNKNOWN", reason=f"header size {header_size:#x} / APCB size {apcb_size:#x} "
                                            f"inconsistent with {len(data):#x} available bytes")
        return out
    body = data[:apcb_size]
    out["header"]["checksum_valid"] = sum(body) & 0xFF == 0
    out["sha256"] = sha256(body)
    pos = header_size
    while pos < apcb_size:
        group = {"offset": base_offset + pos, "apcb_offset": pos}
        if pos + GROUP_HEADER_SIZE > apcb_size:
            group.update(status="UNKNOWN", reason="group header runs past the APCB")
            out["groups"].append(group)
            break
        sig, gid, ghs, gver, _, gsize = struct.unpack_from("<4sHHHHI", body, pos)
        group.update(signature=sig.decode("ascii", "replace"), group_id=gid,
                     source_name=GROUP_NAMES.get(gid, "UNKNOWN"), header_size=ghs, version=gver,
                     size=gsize, entries=[])
        if ghs < GROUP_HEADER_SIZE or gsize < ghs or pos + gsize > apcb_size:
            group.update(status="UNKNOWN", reason=f"group size {gsize:#x} does not fit")
            out["groups"].append(group)
            break
        group["status"] = "decoded"
        group["reason"] = None if gid in GROUP_NAMES else \
            f"group id {gid:#06x} is not defined by the source; its header and entry headers are read only"
        e = pos + ghs
        while e < pos + gsize:
            entry = _decode_entry(body, e, pos + gsize, gid, base_offset)
            group["entries"].append(entry)
            if entry["status"] == "UNKNOWN" and entry.get("size") is None:
                break
            e += (entry["size"] + 3) & ~3
        out["groups"].append(group)
        pos += gsize
    if out["groups"] and any(g["status"] == "UNKNOWN" for g in out["groups"]):
        out.update(status="UNKNOWN", reason="a group did not decode")
    out["end_offset"] = pos
    return out


def _decode_entry(body, e, group_end, gid, base_offset):
    entry = {"offset": base_offset + e, "apcb_offset": e}
    if e + ENTRY_HEADER_SIZE > group_end:
        entry.update(size=None, status="UNKNOWN", reason="entry header runs past the group")
        return entry
    (g2, eid, esz, iid, ctype, cfmt, unit, prio, ksize, kpos,
     bmask) = struct.unpack_from("<HHHHBBBBBBH", body, e)
    entry.update(group_id=g2, entry_id=eid, source_name=ENTRY_NAMES.get(gid, {}).get(eid, "UNKNOWN"),
                 size=esz, instance_id=iid, context_type=ctype, context_format=cfmt, unit_size=unit,
                 priority_mask=prio, key_size=ksize, key_pos=kpos, board_instance_mask=bmask)
    if esz < ENTRY_HEADER_SIZE or e + esz > group_end:
        entry.update(size=None, status="UNKNOWN", reason=f"entry size {esz:#x} does not fit the group")
        return entry
    payload = body[e + ENTRY_HEADER_SIZE:e + esz]
    entry["sha256"] = sha256(payload)
    if g2 != gid:
        entry.update(format="UNKNOWN", status="UNKNOWN", reason="entry group id differs from its group")
    elif ctype == 0 and (gid, eid) in PARAMETER_ENTRY_IDS:
        params, status, reason, *rest = decode_parameters(payload, base_offset + e + ENTRY_HEADER_SIZE,
                                                           gid)
        entry.update(format="parameters", format_basis="source_entry_id", parameters=params,
                     status=status, reason=reason)
        if rest:
            entry["unused_value_bytes"] = rest[0]
    elif ctype == 0 and entry["source_name"] == "UNKNOWN":
        # The source does not name this entry id. Accept the parameter-list reading only when it
        # is exact: a terminator, every value inside the entry and at most 3 bytes of padding left.
        params, status, reason, *rest = decode_parameters(payload, base_offset + e + ENTRY_HEADER_SIZE,
                                                           gid)
        if status == "decoded" and rest and rest[0] < 4 and all(p["status"] == "decoded" for p in params):
            entry.update(format="parameters", format_basis="structure_only", parameters=params,
                         status="decoded", reason=None, unused_value_bytes=rest[0])
        else:
            entry.update(format="UNKNOWN", status="UNKNOWN",
                         reason=f"entry id {eid:#x} is not named by the source and is not an exact "
                                "parameter list")
    elif ctype == 0 and (gid, eid) in STRUCT_DECODERS:
        layout, fields, reason = STRUCT_DECODERS[(gid, eid)](payload)
        if fields is None:
            entry.update(format="UNKNOWN", status="UNKNOWN", reason=reason)
        else:
            entry.update(format="struct", layout=layout, fields=fields, status="decoded", reason=None)
    elif ctype > 2:
        entry.update(format="UNKNOWN", status="UNKNOWN",
                     reason=f"context type {ctype} is not defined by the source (ContextType 0-2, line 1240)")
    else:
        entry.update(format="UNKNOWN", status="UNKNOWN",
                     reason=f"context type {ctype} / entry id {eid:#x} has no decoder here")
    return entry


# Fixed-layout entries, each against the struct of the same name in the format source
# (src/ondisk.rs line given). Each returns (layout, fields, reason); fields None means UNKNOWN.
def _dimm_info_smbus(p):
    if not p or len(p) % 8:
        return None, None, f"{len(p)} bytes is not a whole number of 8-byte DimmInfoSmbusElement (line 2105)"
    names = ("dimm_slot_present", "socket_id", "channel_id", "dimm_id", "dimm_smbus_address",
             "i2c_mux_address", "mux_control_address", "mux_channel")
    return "DimmInfoSmbusElement[] (src/ondisk.rs line 2105)", \
        [dict(zip(names, p[i:i + 8])) for i in range(0, len(p), 8)], None


def _console_out_control(p):
    if len(p) != 20:
        return None, None, f"{len(p)} bytes; ConsoleOutControl is 20 (line 2351)"
    if p[4] <= 1:   # the source's own heuristic (lines 2376-2384): a bool here means the newer layout
        return None, None, "newer ConsoleOutControl layout (byte 4 <= 1) is not decoded here"
    port, = struct.unpack_from("<I", p, 4)
    names = ("enable_mem_flow_logging", "enable_mem_setreg_logging", "enable_mem_getreg_logging",
             "enable_mem_status_logging", "enable_mem_pmu_logging", "enable_mem_pmu_sram_read_logging",
             "enable_mem_pmu_sram_write_logging", "enable_mem_test_verbose_logging")
    fields = {"enable_console_logging": p[0], "abl_console_port": port, **dict(zip(names, p[8:16])),
              "enable_breakpoint": p[16], "break_on_all_dies": p[17]}
    return "NaplesConsoleOutControl (src/ondisk.rs lines 2410-2466; chosen by the source's byte-4 rule)", fields, None


def _ext_voltage_control(p):
    if len(p) != 32:
        return None, None, f"{len(p)} bytes; ExtVoltageControl is 32 (line 2553)"
    ip, op, isz, osz, ityp, otyp = struct.unpack_from("<6I", p, 4)
    return "ExtVoltageControl (src/ondisk.rs line 2553)", {
        "enabled": p[0], "input_port": ip, "output_port": op, "input_port_size": isz, "output_port_size": osz,
        "input_port_type": ityp, "output_port_type": otyp, "clear_acknowledgement": p[28]}, None


def _error_out_control(p):
    return None, None, (f"{len(p)} bytes; the source defines ErrorOutControl112 and ErrorOutControl116 only "
                        "(lines 4740-4741), so no layout is asserted")


def _board_id_getting_method(p):
    method = struct.unpack_from("<H", p, 0)[0] if len(p) >= 2 else None
    return None, None, (f"access_method {method}; the source's layouts for it (lines 8280-8440) do not "
                        f"account for this {len(p)}-byte payload, so only the method word is read")


STRUCT_DECODERS = {
    (0x1704, 0x31): _dimm_info_smbus,
    (0x1704, 0x50): _console_out_control,
    (0x1704, 0x52): _error_out_control,
    (0x1704, 0x53): _ext_voltage_control,
    (0x1701, 0x60): _board_id_getting_method,
}


def _bios_profile():
    spec = importlib.util.spec_from_file_location("bios_profile", Path(__file__).with_name("bios_profile.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decode_image(image):
    """Find every BIOS-directory APCB slot (type 0x60) plus type 0x63 and decode or classify them."""
    bp = _bios_profile()
    layout = bp.amd_layout(image)
    slots = []
    for directory in layout["directories"]:
        if directory.get("signature") not in ("$BHD", "$BL2", "2BHD"):
            continue
        for entry in directory["entries"]:
            if entry["type"] not in (0x60, 0x63):
                continue
            slot = {"directory_offset": directory["offset"], "type": entry["type"],
                    "source_name": entry["source_name"], "offset": entry["offset"], "size": entry["size"],
                    "sha256": entry["sha256"], "content_status": entry["content_status"]}
            if entry["content_status"] != "hashed":
                slot["apcb"] = None
            else:
                raw = image[entry["offset"]:entry["offset"] + entry["size"]]
                slot["erased"] = raw == b"\xff" * len(raw)
                slot["apcb"] = None if slot["erased"] else decode_apcb(raw, entry["offset"])
            slots.append(slot)
    return {"decoder": dict(DECODER), "format_source": APCB_FORMAT_SOURCE,
            "image_sha256": sha256(image), "slots": slots}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True,
                        help="new file to create (never overwritten); keep real-image output private")
    args = parser.parse_args(argv)
    result = decode_image(args.image.read_bytes())
    with open(args.output, "x", encoding="utf-8") as handle:
        handle.write(json.dumps(result, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
