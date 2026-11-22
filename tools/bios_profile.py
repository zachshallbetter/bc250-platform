"""Read-only BC-250 firmware image profiler: flash layout, UEFI modules and HII setup menus.

Produces a JSON *firmware profile* (schemas/bios-profile.schema.json) that the
synthetic simulator can load. The profile is derived metadata: image hashes,
AMD embedded-firmware/PSP directory locations, firmware-volume module inventory,
the HII setup forms (formsets, forms, questions, options, defaults, varstore
offsets, visibility conditions) and the NVRAM values of setup variables.

It never executes firmware, writes an image, talks to a flash programmer or
reads hardware. A menu question existing in an image does NOT establish what the
option does electrically, that the board honors it, or that changing it is safe.
Images are untrusted input: every offset and length is bounds-checked.
"""
import argparse
import hashlib
import json
import lzma
import struct
import sys
from pathlib import Path

PROFILE_SCHEMA_VERSION = "0.1"
EXTRACTOR = {"tool": "tools/bios_profile.py", "version": "0.2"}
FV_SIGNATURE = b"_FVH"
EFS_SIGNATURE = 0x55AA55AA
EFS_CANDIDATES = (0x020000, 0x820000, 0xC20000, 0xE20000, 0xF20000, 0xFA0000)
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
MAX_SECTION_DEPTH = 8
MAX_DECOMPRESSED = 64 * 1024 * 1024

FFS_TYPES = {
    0x01: "raw", 0x02: "freeform", 0x03: "sec_core", 0x04: "pei_core", 0x05: "dxe_core",
    0x06: "peim", 0x07: "driver", 0x08: "combined_peim_driver", 0x09: "application",
    0x0A: "smm", 0x0B: "fv_image", 0x0C: "combined_smm_dxe", 0x0D: "smm_core",
    0xF0: "pad",
}
SECTION_TYPES = {
    0x01: "compression", 0x02: "guid_defined", 0x03: "disposable", 0x10: "pe32",
    0x11: "pic", 0x12: "te", 0x13: "dxe_depex", 0x14: "version", 0x15: "user_interface",
    0x16: "compatibility16", 0x17: "fv_image", 0x18: "freeform_subtype_guid", 0x19: "raw",
    0x1B: "pei_depex", 0x1C: "smm_depex",
}
# HII IFR opcodes (UEFI 2.x, 33.3.8). Names are the spec's EFI_IFR_*_OP without affixes.
IFR_OPS = {
    0x01: "form", 0x02: "subtitle", 0x03: "text", 0x04: "image", 0x05: "one_of",
    0x06: "checkbox", 0x07: "numeric", 0x08: "password", 0x09: "one_of_option",
    0x0A: "suppress_if", 0x0B: "locked", 0x0C: "action", 0x0D: "reset_button",
    0x0E: "form_set", 0x0F: "ref", 0x10: "no_submit_if", 0x11: "inconsistent_if",
    0x12: "eq_id_val", 0x13: "eq_id_id", 0x14: "eq_id_val_list", 0x15: "and", 0x16: "or",
    0x17: "not", 0x18: "rule", 0x19: "gray_out_if", 0x1A: "date", 0x1B: "time",
    0x1C: "string", 0x1D: "refresh", 0x1E: "disable_if", 0x1F: "animation",
    0x20: "to_lower", 0x21: "to_upper", 0x22: "map", 0x23: "ordered_list",
    0x24: "varstore", 0x25: "varstore_name_value", 0x26: "varstore_efi",
    0x27: "varstore_device", 0x28: "version", 0x29: "end", 0x2A: "match", 0x2B: "get",
    0x2C: "set", 0x2D: "read", 0x2E: "write", 0x2F: "equal", 0x30: "not_equal",
    0x31: "greater_than", 0x32: "greater_equal", 0x33: "less_than", 0x34: "less_equal",
    0x35: "bitwise_and", 0x36: "bitwise_or", 0x37: "bitwise_not", 0x38: "shift_left",
    0x39: "shift_right", 0x3A: "add", 0x3B: "subtract", 0x3C: "multiply", 0x3D: "divide",
    0x3E: "modulo", 0x3F: "rule_ref", 0x40: "question_ref1", 0x41: "question_ref2",
    0x42: "uint8", 0x43: "uint16", 0x44: "uint32", 0x45: "uint64", 0x46: "true",
    0x47: "false", 0x48: "to_uint", 0x49: "to_string", 0x4A: "to_boolean", 0x4B: "mid",
    0x4C: "find", 0x4D: "token", 0x4E: "string_ref1", 0x4F: "string_ref2",
    0x50: "conditional", 0x51: "question_ref3", 0x52: "zero", 0x53: "one", 0x54: "ones",
    0x55: "undefined", 0x56: "length", 0x57: "dup", 0x58: "this", 0x59: "span",
    0x5A: "value", 0x5B: "default", 0x5C: "default_store", 0x5D: "form_map",
    0x5E: "catenate", 0x5F: "guid", 0x60: "security", 0x61: "modal_tag",
    0x62: "refresh_id", 0x63: "warning_if", 0x64: "match2",
}
CONDITION_OPS = {0x0A: "suppress_if", 0x19: "gray_out_if", 0x1E: "disable_if"}
QUESTION_OPS = {0x05, 0x06, 0x07, 0x08, 0x0C, 0x0F, 0x1A, 0x1B, 0x1C, 0x23}
EXPRESSION_OPS = ({0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x20, 0x21, 0x22, 0x2A, 0x2B, 0x2D,
                   0x5A, 0x5E, 0x64} | set(range(0x2F, 0x59)))
OPTION_VALUE_TYPES = {0: ("uint8", 1), 1: ("uint16", 2), 2: ("uint32", 4), 3: ("uint64", 8),
                      4: ("boolean", 1)}


class ImageError(ValueError):
    """Malformed or truncated firmware structure."""


def u8(b, o):
    if o + 1 > len(b):
        raise ImageError(f"read past end at {o:#x}")
    return b[o]


def u16(b, o):
    if o + 2 > len(b):
        raise ImageError(f"read past end at {o:#x}")
    return struct.unpack_from("<H", b, o)[0]


def u24(b, o):
    if o + 3 > len(b):
        raise ImageError(f"read past end at {o:#x}")
    return b[o] | b[o + 1] << 8 | b[o + 2] << 16


def u32(b, o):
    if o + 4 > len(b):
        raise ImageError(f"read past end at {o:#x}")
    return struct.unpack_from("<I", b, o)[0]


def u64(b, o):
    if o + 8 > len(b):
        raise ImageError(f"read past end at {o:#x}")
    return struct.unpack_from("<Q", b, o)[0]


def guid(b, o):
    if o + 16 > len(b):
        raise ImageError(f"guid past end at {o:#x}")
    a, b1, c = struct.unpack_from("<IHH", b, o)
    rest = b[o + 8:o + 16].hex()
    return f"{a:08x}-{b1:04x}-{c:04x}-{rest[:4]}-{rest[4:]}"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def align(value, boundary):
    return (value + boundary - 1) & ~(boundary - 1)


def ascii_z(b, o, limit=256):
    end = b.find(b"\0", o, o + limit)
    if end < 0:
        raise ImageError(f"unterminated ascii name at {o:#x}")
    return b[o:end].decode("ascii", errors="replace")


def ucs2_z(b, o, limit=1024):
    out = []
    for p in range(o, min(len(b) - 1, o + limit), 2):
        ch = u16(b, p)
        if ch == 0:
            return "".join(out)
        out.append(chr(ch))
    raise ImageError(f"unterminated UCS-2 string at {o:#x}")


# --------------------------------------------------------------------------- AMD flash layout

def amd_layout(image):
    """Locate the AMD Embedded Firmware Structure and PSP/BIOS directory headers."""
    size = len(image)
    efs = None
    for cand in EFS_CANDIDATES:
        if cand + 0x30 <= size and u32(image, cand) == EFS_SIGNATURE:
            efs = cand
            break
    if efs is None:
        return {"efs_offset": None, "directories": []}

    def to_offset(ptr):
        if ptr in (0, 0xFFFFFFFF):
            return None
        off = ptr & (size - 1) if ptr >= size else ptr
        return off if off + 16 <= size else None

    pointers = {}
    for field, rel in (("psp_directory", 0x14), ("combo_psp_directory", 0x14),
                       ("bios_directory_family17_model00", 0x18),
                       ("bios_directory_family17_model10", 0x1C),
                       ("bios_directory_family17_model30", 0x20), ("bios_directory_new", 0x24)):
        if field == "combo_psp_directory":
            continue
        pointers[field] = to_offset(u32(image, efs + rel))
    seen, directories = set(), []
    for field, off in pointers.items():
        if off is None or off in seen:
            continue
        seen.add(off)
        directories.append(_amd_directory(image, off, field, depth=0, seen=seen))
    return {"efs_offset": efs, "efs_pointers": pointers, "source_names": PSPTOOL_SOURCE,
            "directories": [d for d in directories if d]}


# Entry classification and type names follow PSPTool (psptool/file.py and
# psptool/header_file.py at the commit below). The names are PSPTool's, recorded
# as source names; this project has not confirmed what any entry contains.
PSPTOOL_SOURCE = "PSPTool psptool/file.py @ bf7f6bde711f51d1c2d4716bb6de10ad83bc865f"
PSP_SOURCE_NAMES = {
    0x01: "PSP_FW_BOOT_LOADER", 0x02: "PSP_FW_TRUSTED_OS", 0x08: "SMU_OFFCHIP_FW",
    0x09: "SEC_DBG_PUBLIC_KEY", 0x12: "SMU_OFF_CHIP_FW_2", 0x13: "DEBUG_UNLOCK",
    0x20: "HARDWARE_IP_CONFIG", 0x24: "SEC_GASKET", 0x28: "DRIVER_ENTRIES", 0x30: "ABL0",
    0x31: "ABL1", 0x32: "ABL2", 0x33: "ABL3", 0x34: "ABL4", 0x44: "FW_XHCI",
    0x45: "TOS_SECURITY_POLICY", 0x4F: "UMC_FW", 0x50: "BL_PUBLIC_KEY", 0x51: "TOS_PUBLIC_KEY",
}
BIOS_SOURCE_NAMES = {0x60: "APCB", 0x61: "APOB", 0x62: "BIOS", 0x63: "APOB_NV_COPY"}
PUBKEY_TYPES = {0x00, 0x05, 0x09, 0x0A, 0x0D, 0x43, 0x4E, 0x53, 0x81, 0x97, 0xAD}
KEY_STORE_TYPES = {0x50, 0x51}
DIRECTORY_TYPES = {0x40, 0x48, 0x49, 0x4A, 0x70}
NO_HEADER_TYPES = {0x04, 0x06, 0x07, 0x0B, 0x1A, 0x21, 0x22, 0x38, 0x46, 0x54, 0x5F, 0x60, 0x61,
                   0x62, 0x63, 0x66, 0x67, 0x68, 0x69, 0x6D, 0x7C, 0x7D, 0x7E, 0x7F, 0x82, 0x84,
                   0x8D, 0x98, 0xA8}
ADDRESS_MODES = ("physical", "relative_to_bios", "relative_to_directory", "relative_to_slot")
SIGNATURE_TYPES = {0: "SHA256", 2: "SHA384"}  # PSPTool SignatureType names


def _entry_class(etype):
    if etype in DIRECTORY_TYPES:
        return "directory"
    if etype in PUBKEY_TYPES:
        return "public_key"
    if etype in KEY_STORE_TYPES:
        return "key_store"
    if etype in NO_HEADER_TYPES:
        return "no_header"
    return "header"


def _psp_header(image, off, size, entry_class):
    """Parse the 0x100-byte AMD firmware header at `off` (PSPTool's HeaderFile layout).

    Only metadata is read: magic, sizes, flags, the version bytes and the
    signing key id. IVs, wrapped keys and body bytes are never copied out.
    Anything that does not fit the layout is reported as UNKNOWN with a reason.
    """
    if entry_class == "public_key" and image[off + 0x10:off + 0x14] != b"$PS1":
        return {"status": "not_expected"}
    window = image[off:off + min(size, 0x100)]
    if size and window == b"\xff" * len(window):
        return {"status": "erased"}
    if size < 0x100:
        return {"status": "UNKNOWN", "reason": f"entry size {size:#x} is smaller than a 0x100 header"}
    h = image[off:off + 0x100]
    signed, sig_type = u32(h, 0x30), u32(h, 0x34)
    out = {"status": "parsed", "magic": h[0x10:0x14].hex(),
           "version": ".".join(f"{b:X}" for b in h[0x60:0x64][::-1]),
           "version_bytes": h[0x60:0x64][::-1].hex(),
           "size_signed": u32(h, 0x14), "rom_size": u32(h, 0x6C),
           "encrypted": u32(h, 0x18) == 1, "compressed": u32(h, 0x48) == 1,
           "signed": signed in (1, 0xFFFF0000), "signature_type": None,
           "signature_key_id": None}
    # Checks run in PSPTool's order, so the first failure matches the warning PSPTool gives.
    if struct.unpack_from(">I", h, 0x58)[0] & 0b11 == 0b11:  # PSPTool reads this field big-endian
        return {"status": "UNKNOWN", "reason": "both sha256 and sha384 checksum bits set"}
    if off + out["rom_size"] > len(image):
        return {"status": "UNKNOWN", "reason": f"header size {out['rom_size']:#x} runs past the image"}
    if signed not in (0, 1, 0xFFFF0000):
        return {"status": "UNKNOWN", "reason": f"signed field {signed:#x} is not 0, 1 or 0xffff0000"}
    if out["signed"]:
        if sig_type not in SIGNATURE_TYPES:
            return {"status": "UNKNOWN", "reason": f"unknown signature type {sig_type:#x}"}
        out["signature_type"] = SIGNATURE_TYPES[sig_type]
        out["signature_key_id"] = h[0x38:0x48].hex()
    return out


def _following_headers(image, off, size, first):
    """Further $PS1 headers packed back to back after the first one inside one entry.

    PSPTool sizes a file by its first header, so it reports only that one; the
    BC-250 FW_XHCI slot holds three. Stops at the first gap, parse failure or
    zero header size. Returns the headers and the entry bytes they leave uncovered.
    """
    found, pos, end = [], off + first["rom_size"], off + size
    while first["rom_size"] and pos + 0x100 <= end and image[pos + 0x10:pos + 0x14] == b"$PS1":
        header = _psp_header(image, pos, end - pos, "header")
        found.append(header)
        if header["status"] != "parsed" or header["rom_size"] == 0 or pos + header["rom_size"] > end:
            break
        pos += header["rom_size"]
    return found, max(end - pos, 0)


def _amd_entry(image, e, bios_style):
    etype = u8(image, e)
    flags = u16(image, e + 2)
    size = u32(image, e + 4)
    loc = u64(image, e + 8)
    mode = ADDRESS_MODES[(loc >> 62) & 3]
    loc_off = loc & (len(image) - 1) if loc not in (0, 0xFFFFFFFFFFFFFFFF) else None
    names = BIOS_SOURCE_NAMES if bios_style else PSP_SOURCE_NAMES
    item = {"type": etype, "source_name": names.get(etype, "UNKNOWN"), "flags": flags,
            "size": size, "offset": loc_off, "address_mode": mode}
    if bios_style:
        item.update(region_type=u8(image, e + 1), subprogram=flags >> 8 & 0x7,
                    instance=flags >> 4 & 0xF, destination=u64(image, e + 16))
    else:
        item.update(subprogram=u8(image, e + 1), instance=flags >> 3 & 0xF)
    entry_class = _entry_class(etype)
    item["entry_class"] = entry_class
    if loc_off is not None and mode in ("relative_to_directory", "relative_to_slot"):
        # Not resolvable without the directory/slot base; seen in no BC-250 image so far.
        item["offset"] = loc_off = None
        item["content_status"] = "UNKNOWN"
    elif loc_off is None:
        item["content_status"] = "no_location"
    elif size == 0:
        item["content_status"] = "zero_size"
    elif loc_off + size > len(image):
        item["content_status"] = "out_of_bounds"
    else:
        item["content_status"] = "hashed"
    item["sha256"] = sha256(image[loc_off:loc_off + size]) \
        if item["content_status"] == "hashed" else None
    if entry_class in ("directory", "no_header"):
        item["header"] = {"status": "not_expected"}
    elif item["content_status"] == "hashed":
        try:
            item["header"] = _psp_header(image, loc_off, size, entry_class)
            if item["header"]["status"] == "parsed" and item["header"]["rom_size"] < size:
                following, uncovered = _following_headers(image, loc_off, size, item["header"])
                if following:
                    item["following_headers"] = following
                    item["bytes_after_headers"] = uncovered
        except ImageError as exc:
            item["header"] = {"status": "UNKNOWN", "reason": str(exc)}
    elif item["content_status"] == "UNKNOWN":
        item["header"] = {"status": "UNKNOWN", "reason": f"{mode} address not resolved"}
    else:
        item["header"] = {"status": "UNKNOWN", "reason": f"entry bytes {item['content_status']}"}
    return item


def _amd_directory(image, off, via, depth, seen):
    sig = image[off:off + 4]
    if sig not in (b"$PSP", b"$BHD", b"$PL2", b"$BL2", b"2PSP", b"2BHD"):
        return {"offset": off, "via": via, "signature": None, "valid": False}
    count = u32(image, off + 8)
    if count > 256:
        raise ImageError(f"implausible AMD directory entry count at {off:#x}")
    bios_style = sig in (b"$BHD", b"$BL2", b"2BHD")
    entry_size = 24 if bios_style else 16
    entries, children = [], []
    for i in range(count):
        item = _amd_entry(image, off + 16 + i * entry_size, bios_style)
        entries.append(item)
        etype, loc_off = item["type"], item["offset"]
        # Level-2 directory pointers: PSP type 0x40, BIOS type 0x70.
        if etype in (0x40, 0x70) and loc_off is not None and loc_off not in seen and depth < 2:
            seen.add(loc_off)
            children.append(_amd_directory(image, loc_off, f"{sig.decode()}:{etype:#04x}",
                                           depth + 1, seen))
    return {"offset": off, "via": via, "signature": sig.decode(), "valid": True,
            "checksum": u32(image, off + 4), "entry_count": count, "entries": entries,
            "children": children}


# --------------------------------------------------------------------------- UEFI FV / FFS

def find_volumes(image):
    vols, pos = [], 0
    while True:
        hit = image.find(FV_SIGNATURE, pos)
        if hit < 0:
            return vols
        pos = hit + 4
        off = hit - 0x28
        if off < 0 or off + 0x48 > len(image):
            continue
        length = u64(image, off + 0x20)
        hdr_len = u16(image, off + 0x30)
        revision = u8(image, off + 0x37)
        if not (0x48 <= hdr_len <= 0x1000 and 0 < length <= len(image) - off and revision == 2):
            continue
        if sum(struct.unpack_from(f"<{hdr_len // 2}H", image, off)) & 0xFFFF:
            continue
        vols.append(off)
        pos = off + length if not vols or off + length > pos else pos


def parse_volume(data, base, depth=0):
    length = u64(data, base + 0x20)
    hdr_len = u16(data, base + 0x30)
    ext_off = u16(data, base + 0x34)
    fs_guid = guid(data, base + 0x10)
    vol = {"offset": base, "size": length, "filesystem_guid": fs_guid,
           "attributes": u32(data, base + 0x2C), "files": []}
    start = base + hdr_len
    if ext_off:
        ext_size = u32(data, base + ext_off + 16)
        vol["name_guid"] = guid(data, base + ext_off)
        start = base + ext_off + ext_size
    pos, end = align(start, 8), base + length
    while pos + 24 <= end:
        if data[pos:pos + 24] == b"\xff" * 24:
            break
        attrs = u8(data, pos + 0x13)
        fsize = u24(data, pos + 0x14)
        hdr = 24
        if attrs & 0x01:
            fsize = u64(data, pos + 0x18)
            hdr = 32
        if fsize < hdr or pos + fsize > end:
            raise ImageError(f"FFS file at {pos:#x} overruns its volume")
        ftype = u8(data, pos + 0x12)
        file_guid = guid(data, pos)
        body = data[pos + hdr:pos + fsize]
        entry = {"guid": file_guid, "type": FFS_TYPES.get(ftype, f"{ftype:#04x}"),
                 "offset": pos, "size": fsize}
        if ftype != 0xF0:
            sections = []
            if ftype not in (0x01,):
                try:
                    sections = parse_sections(body, depth)
                except ImageError as exc:
                    entry["parse_error"] = str(exc)
            entry["sections"] = sections
            name = _first(sections, "user_interface")
            if name:
                entry["name"] = name
        vol["files"].append(entry)
        pos = align(pos + fsize, 8)
    return vol


def _first(sections, kind):
    for s in sections:
        if s["type"] == kind and "name" in s:
            return s["name"]
        found = _first(s.get("children", []), kind)
        if found:
            return found
    return None


def parse_sections(data, depth):
    if depth > MAX_SECTION_DEPTH:
        raise ImageError("section nesting too deep")
    out, pos = [], 0
    while pos + 4 <= len(data):
        size = u24(data, pos)
        stype = u8(data, pos + 3)
        hdr = 4
        if size == 0xFFFFFF:
            size = u32(data, pos + 4)
            hdr = 8
        if size < hdr or pos + size > len(data):
            raise ImageError(f"section at {pos:#x} overruns its file")
        body = bytes(data[pos + hdr:pos + size])
        sec = {"type": SECTION_TYPES.get(stype, f"{stype:#04x}"), "size": size}
        if stype == 0x15:
            sec["name"] = ucs2_z(body, 0, len(body))
        elif stype == 0x14:
            sec["build"] = u16(body, 0)
            sec["name"] = None
            sec.pop("name")
        elif stype in (0x10, 0x12, 0x19, 0x18):
            payload = body[20:] if stype == 0x18 else body
            if stype == 0x18:
                sec["subtype_guid"] = guid(body, 0)
            sec["sha256"] = sha256(payload)
            sec["_payload"] = payload
        elif stype == 0x02:
            sguid = guid(body, 0)
            data_off = u16(body, 16) - hdr
            sec["section_guid"] = sguid
            inner = body[data_off:]
            if sguid == LZMA_GUID:
                inner = _lzma(inner)
                sec["compression"] = "lzma"
            elif u16(body, 18) & 0x01:
                sec["compression"] = "unsupported"
                inner = None
            if inner is not None:
                sec["children"] = parse_sections(inner, depth + 1)
        elif stype == 0x01:
            ctype = u8(body, 4)
            if ctype == 0:
                sec["children"] = parse_sections(body[5:], depth + 1)
                sec["compression"] = "none"
            else:
                sec["compression"] = "efi_tiano_unsupported"
        elif stype == 0x17:
            vols = [o for o in find_volumes(body)]
            sec["volumes"] = [parse_volume(body, o, depth + 1) for o in vols[:1]]
        out.append(sec)
        pos = align(pos + size, 4)
    return out


def _lzma(blob):
    if len(blob) < 13:
        raise ImageError("truncated LZMA section")
    declared = u64(blob, 5)
    if declared > MAX_DECOMPRESSED:
        raise ImageError("LZMA section exceeds decompression cap")
    try:
        dec = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=256 * 1024 * 1024)
        out = dec.decompress(blob, max_length=MAX_DECOMPRESSED)
    except lzma.LZMAError as exc:
        raise ImageError(f"LZMA decode failed: {exc}") from exc
    return out


def iter_files(volumes):
    for vol in volumes:
        for f in vol["files"]:
            yield f
            for sec in _walk_sections(f.get("sections", [])):
                for inner in sec.get("volumes", []):
                    yield from iter_files([inner])


def _walk_sections(sections):
    for s in sections:
        yield s
        yield from _walk_sections(s.get("children", []))


def module_payloads(file_entry):
    """Executable/data payloads of one FFS file, keyed by section type."""
    return [(s["type"], s["_payload"]) for s in _walk_sections(file_entry.get("sections", []))
            if "_payload" in s]


# --------------------------------------------------------------------------- HII strings

def find_string_packages(blob):
    """Scan a module for HII string packages; return {language: {id: text}}."""
    packages, pos = {}, 0
    while True:
        hit = blob.find(b"\x04", pos)
        if hit < 0:
            return packages
        pos = hit + 1
        start = hit - 3
        if start < 0 or start + 0x2E > len(blob):
            continue
        length = u24(blob, start)
        hdr_size = u32(blob, start + 4)
        info_off = u32(blob, start + 8)
        if not (0x2E <= hdr_size == info_off <= 0x60 and hdr_size < length <= len(blob) - start):
            continue
        try:
            lang = ascii_z(blob, start + 0x2E, hdr_size - 0x2E)
        except ImageError:
            continue
        if not lang or not all(c.isalnum() or c in "-;" for c in lang):
            continue
        strings = _decode_string_blocks(blob[start + info_off:start + length])
        if strings is None:
            continue
        packages.setdefault(lang, {}).update(strings)
        pos = start + length


def _decode_string_blocks(blocks):
    sid, out, p = 1, {}, 0
    try:
        while p < len(blocks):
            kind = blocks[p]
            p += 1
            if kind == 0x00:
                return out
            if kind == 0x14:
                text = ucs2_z(blocks, p, len(blocks) - p)
                out[sid] = text
                sid += 1
                p += 2 * (len(text) + 1)
            elif kind == 0x15:
                count = u16(blocks, p)
                p += 2
                for _ in range(count):
                    text = ucs2_z(blocks, p, len(blocks) - p)
                    out[sid] = text
                    sid += 1
                    p += 2 * (len(text) + 1)
            elif kind == 0x16 or kind == 0x17:
                p += 1
                count = u16(blocks, p) if kind == 0x17 else 1
                p += 2 if kind == 0x17 else 0
                for _ in range(count):
                    text = ucs2_z(blocks, p, len(blocks) - p)
                    out[sid] = text
                    sid += 1
                    p += 2 * (len(text) + 1)
            elif kind == 0x10 or kind == 0x12:
                if kind == 0x12:
                    p += 1
                end = blocks.index(b"\0", p)
                out[sid] = blocks[p:end].decode("latin-1")
                sid += 1
                p = end + 1
            elif kind == 0x20:
                p += 2
                sid += 1
            elif kind == 0x21:
                sid += blocks[p]
                p += 1
            elif kind == 0x22:
                sid += u16(blocks, p)
                p += 2
            elif kind == 0x30:
                p += 1 + blocks[p + 1] - 2 if blocks[p + 1] >= 2 else 1
            elif kind == 0x31:
                p += 1 + u16(blocks, p + 1) - 3
            elif kind == 0x32:
                p += 1 + u32(blocks, p + 1) - 5
            elif kind == 0x40:
                p += 4
            else:
                return None
    except (ImageError, ValueError, IndexError):
        return None
    return None


# --------------------------------------------------------------------------- HII forms (IFR)

def find_form_packages(blob):
    """Return (offset, bytes) for each HII form package (type 0x02 beginning with FormSet)."""
    found, pos = [], 0
    while True:
        hit = blob.find(b"\x02\x0e", pos)
        if hit < 0:
            return found
        pos = hit + 1
        start = hit - 3
        if start < 0:
            continue
        length = u24(blob, start)
        if not (8 < length <= len(blob) - start):
            continue
        body = blob[start + 4:start + length]
        if len(body) < 2 or body[0] != 0x0E or (body[1] & 0x7F) < 0x18:
            continue
        if _ifr_walk_ok(body):
            found.append((start, body))
            pos = start + length


def _ifr_walk_ok(body):
    p, depth = 0, 0
    while p < len(body):
        if p + 2 > len(body):
            return False
        ln = body[p + 1] & 0x7F
        if ln < 2 or p + ln > len(body):
            return False
        if body[p + 1] & 0x80:
            depth += 1
        if body[p] == 0x29:
            depth -= 1
            if depth < 0:
                return False
        p += ln
    return depth == 0


def _value(b, o, vtype):
    name, size = OPTION_VALUE_TYPES.get(vtype, (None, 0))
    if name is None:
        return None, None
    raw = b[o:o + size]
    if len(raw) < size:
        raise ImageError("truncated option value")
    v = int.from_bytes(raw, "little")
    return (bool(v) if name == "boolean" else v), name


def parse_ifr(body, strings):
    """Parse one form package into formset/forms/questions with scoped conditions.

    Conditions (suppress_if / gray_out_if / disable_if) are kept as the raw
    postfix expression of IFR tokens so a consumer can evaluate them against
    variable values; they are attached to every statement, question and option
    inside their scope, outermost first.
    """
    def s(sid):
        return strings.get(sid, f"<string {sid:#x}>") if sid else ""

    formset, varstores, default_stores = None, {}, {}
    forms, form, question = [], None, None
    scope = []        # one entry per opened IFR scope: "condition", "form", "question" or "other"
    cond_stack = []   # active conditions, outermost first
    collecting = None  # condition whose expression tokens are still being read
    p = 0
    while p < len(body):
        op, ln = body[p], body[p + 1] & 0x7F
        opens = bool(body[p + 1] & 0x80)
        rec = body[p:p + ln]
        kind = "other"
        # AMD CBS encodes some expression opcodes with the scope bit set and closes
        # them with End; those scopes belong to the expression, not to the form.
        if collecting is not None and op in EXPRESSION_OPS:
            collecting["expression"].append(_expr_token(op, rec))
            if opens:
                scope.append("expression")
            p += ln
            continue
        if op == 0x29 and scope and scope[-1] == "expression":
            scope.pop()
            p += ln
            continue
        collecting = None
        if op == 0x0E:
            formset = {"guid": guid(rec, 2), "title": s(u16(rec, 18)), "help": s(u16(rec, 20)),
                       "class_guids": [guid(rec, 23 + 16 * i) for i in range(rec[22] & 0x3)
                                       if 23 + 16 * (i + 1) <= ln]}
        elif op == 0x24:
            vid = u16(rec, 18)
            varstores[vid] = {"id": vid, "kind": "buffer", "guid": guid(rec, 2),
                              "size": u16(rec, 20), "name": ascii_z(rec, 22, ln - 22)}
        elif op == 0x26:
            vid = u16(rec, 2)
            varstores[vid] = {"id": vid, "kind": "efi", "guid": guid(rec, 4),
                              "attributes": u32(rec, 20), "size": u16(rec, 24),
                              "name": ascii_z(rec, 26, ln - 26)}
        elif op == 0x25:
            vid = u16(rec, 2)
            varstores[vid] = {"id": vid, "kind": "name_value", "guid": guid(rec, 4), "name": None}
        elif op == 0x5C:
            default_stores[u16(rec, 4)] = s(u16(rec, 2))
        elif op == 0x01:
            form = {"id": u16(rec, 2), "title": s(u16(rec, 4)), "items": []}
            forms.append(form)
            kind = "form"
        elif op in CONDITION_OPS:
            collecting = {"kind": CONDITION_OPS[op], "expression": []}
            kind = "condition"
        elif op in (0x02, 0x03) and form is not None:
            item = {"kind": IFR_OPS[op], "prompt": s(u16(rec, 2)), "help": s(u16(rec, 4)),
                    "conditions": list(cond_stack)}
            if op == 0x03:
                item["text_two"] = s(u16(rec, 6))
            form["items"].append(item)
        elif op in QUESTION_OPS and form is not None:
            question = _question(op, rec, s, varstores)
            question["conditions"] = list(cond_stack)
            question["_depth"] = len(cond_stack)
            form["items"].append(question)
            kind = "question"
        elif op == 0x09 and question is not None:
            value, vname = _value(rec, 6, rec[5])
            option = {"text": s(u16(rec, 2)), "value": value, "value_type": vname,
                      "default": bool(rec[4] & 0x10), "manufacturing_default": bool(rec[4] & 0x20)}
            if len(cond_stack) > question["_depth"]:
                option["conditions"] = cond_stack[question["_depth"]:]
            question.setdefault("options", []).append(option)
        elif op == 0x5B and question is not None:
            value, _ = _value(rec, 5, rec[4])
            question.setdefault("defaults", []).append({"default_id": u16(rec, 2), "value": value})
        elif op == 0x29:
            closed = scope.pop() if scope else None
            if closed == "condition":
                cond_stack.pop()
            elif closed == "question":
                question.pop("_depth", None)
                question = None
            elif closed == "form":
                form = None
        if opens:
            scope.append(kind)
            if kind == "condition":
                cond_stack.append(collecting)
        p += ln
    for f in forms:
        for item in f["items"]:
            item.pop("_depth", None)
            if item["kind"] in ("one_of", "checkbox", "numeric", "ordered_list"):
                item["default_value"] = _effective_default(item)
    return {"formset": formset, "varstores": sorted(varstores.values(), key=lambda v: v["id"]),
            "default_stores": [{"id": k, "name": v} for k, v in sorted(default_stores.items())],
            "forms": forms}


def _effective_default(q):
    """Standard default per UEFI precedence: Default opcode, then option/checkbox flags."""
    explicit = [d["value"] for d in q.get("defaults", []) if d["default_id"] == 0]
    if explicit:
        return explicit[-1]
    flagged = [o["value"] for o in q.get("options", []) if o["default"]]
    if flagged:
        return flagged[0]
    if q["kind"] == "checkbox":
        return bool(q["checkbox_flags"] & 0x01)
    return None


def _expr_token(op, rec):
    name = IFR_OPS.get(op, f"{op:#04x}")
    if op == 0x12:
        return {"op": name, "question_id": u16(rec, 2), "value": u16(rec, 4)}
    if op == 0x13:
        return {"op": name, "question_id": u16(rec, 2), "other_question_id": u16(rec, 4)}
    if op == 0x14:
        count = u16(rec, 4)
        return {"op": name, "question_id": u16(rec, 2),
                "values": [u16(rec, 6 + 2 * i) for i in range(count) if 8 + 2 * i <= len(rec)]}
    if op in (0x42, 0x43, 0x44, 0x45):
        return {"op": name, "value": int.from_bytes(rec[2:2 + (1, 2, 4, 8)[op - 0x42]], "little")}
    if op == 0x40:
        return {"op": name, "question_id": u16(rec, 2)}
    if op == 0x5F:
        return {"op": name, "guid": guid(rec, 2), "data": rec[18:].hex()}
    return {"op": name}


def _question(op, rec, s, varstores):
    vsid, vsinfo = u16(rec, 8), u16(rec, 10)
    store = varstores.get(vsid)
    q = {"kind": IFR_OPS[op], "prompt": s(u16(rec, 2)), "help": s(u16(rec, 4)),
         "question_id": u16(rec, 6), "varstore_id": vsid,
         "varstore": store["name"] if store else None,
         "offset": vsinfo if store and store["kind"] != "name_value" and vsid else None,
         "flags": rec[12]}
    if op in (0x05, 0x07):
        size_code = rec[13] & 0x03
        width = 1 << size_code
        q["width"] = width
        if op == 0x07:
            vals = [int.from_bytes(rec[14 + i * width:14 + (i + 1) * width], "little")
                    for i in range(3)]
            q["minimum"], q["maximum"], q["step"] = vals
            q["display"] = ("dec_signed" if rec[13] & 0x10 else "hex" if rec[13] & 0x20
                            else "dec")
    elif op == 0x06:
        q["width"] = 1
        q["checkbox_flags"] = rec[13]
    elif op == 0x1C:
        q["min_size"], q["max_size"] = rec[13], rec[14]
    elif op == 0x08:
        q["min_size"], q["max_size"] = u16(rec, 13), u16(rec, 15)
    elif op == 0x23:
        q["max_containers"] = rec[13]
    elif op == 0x0F:
        q["target_form_id"] = u16(rec, 13)
        if len(rec) >= 17:
            q["target_question_id"] = u16(rec, 15)
        if len(rec) >= 33:
            q["target_formset_guid"] = guid(rec, 17)
        q["offset"] = None
        q["varstore"] = None if vsid == 0 else q["varstore"]
    return q


# --------------------------------------------------------------------------- AMI NVRAM (NVAR)

NVAR_RUNTIME, NVAR_ASCII_NAME, NVAR_GUID, NVAR_DATA_ONLY = 0x01, 0x02, 0x04, 0x08
NVAR_EXT_HEADER, NVAR_VALID = 0x10, 0x80
NVAR_NO_NEXT = 0xFFFFFF


def _nvar_entries(store, guid_table):
    """Yield (name, guid, data) for the newest valid value of each NVAR variable in `store`.

    AMI NVAR layout: "NVAR", size u16, next u24 (offset of the update entry, or
    0xFFFFFF), attributes u8, then either a guid index byte / full GUID and a
    name (first entry) or bare data (DATA_ONLY update entries).
    """
    pos = 0
    while pos + 10 <= len(store) and store[pos:pos + 4] == b"NVAR":
        size = u16(store, pos + 4)
        nxt = u24(store, pos + 6)
        attrs = u8(store, pos + 9)
        if size < 10 or pos + size > len(store):
            raise ImageError(f"NVAR entry at {pos:#x} overruns its store")
        if attrs & NVAR_EXT_HEADER:
            raise ImageError(f"NVAR extended headers are not supported (entry {pos:#x})")
        if attrs & NVAR_VALID and not attrs & NVAR_DATA_ONLY:
            p = pos + 10
            if attrs & NVAR_GUID:
                var_guid = guid(store, p)
                p += 16
            else:
                var_guid = guid_table(u8(store, p))
                p += 1
            if attrs & NVAR_ASCII_NAME:
                name = ascii_z(store, p, pos + size - p)
                p += len(name) + 1
            else:
                name = ucs2_z(store, p, pos + size - p)
                p += 2 * (len(name) + 1)
            data_start, data_end, link, hops = p, pos + size, pos, 0
            # Follow the update chain to the newest DATA_ONLY entry.
            while nxt != NVAR_NO_NEXT:
                link += nxt
                hops += 1
                if hops > 4096 or link + 10 > len(store) or store[link:link + 4] != b"NVAR":
                    raise ImageError(f"broken NVAR update chain from {pos:#x}")
                lsize, nxt = u16(store, link + 4), u24(store, link + 6)
                if lsize < 10 or link + lsize > len(store):
                    raise ImageError(f"NVAR update at {link:#x} overruns its store")
                data_start, data_end = link + 10, link + lsize
            yield name, var_guid, store[data_start:data_end]
        pos += size


def parse_nvram(image, volume_offset, volume_size, wanted):
    """Read the AMI NVRAM store; return current and default values of wanted variables.

    `wanted` maps (name, guid) to the IFR varstore size. Only those variables
    keep their bytes; every other variable is reported by name, GUID and size so
    unrelated board data (keys, boot paths, serials) is not copied. Entries in
    the nested StdDefaults/MfgDefaults stores use guid indices that do not
    resolve against the main table on this firmware, so they are matched by
    name and exact varstore size and their GUID is reported as unresolved.
    """
    region = image[volume_offset:volume_offset + volume_size]
    hdr_len = u16(region, 0x30)
    # The store sits at the start of the NVRAM volume; a later "NVAR" is just code or data.
    start = region.find(b"NVAR", hdr_len, hdr_len + 0x100)
    if start < 0:
        return None

    def guid_table(index):
        at = len(region) - 16 * (index + 1)
        if at <= start:
            raise ImageError(f"NVRAM guid index {index} outside the guid table")
        return guid(region, at)

    store = region[start:]
    current, defaults, inventory = {}, {}, []
    for name, var_guid, data in _nvar_entries(store, guid_table):
        inventory.append({"name": name, "guid": var_guid, "size": len(data)})
        key = f"{name}:{var_guid}"
        if (name, var_guid) in wanted:
            current[key] = {"name": name, "guid": var_guid, "size": len(data), "data": data.hex()}
        if name in ("StdDefaults", "MfgDefaults") and data[:4] == b"NVAR":
            kind = "standard" if name == "StdDefaults" else "manufacturing"
            sizes = {}
            for (wname, wguid), wsize in wanted.items():
                sizes.setdefault(wname, set()).add((wguid, wsize))
            for dname, dguid, ddata in _nvar_entries(data, lambda i: f"unresolved-index-{i}"):
                for wguid, wsize in sizes.get(dname, ()):
                    if wsize == len(ddata):
                        defaults.setdefault(kind, {})[f"{dname}:{wguid}"] = {
                            "name": dname, "guid": wguid, "guid_resolution": "name_and_size",
                            "nested_guid_index": dguid, "size": len(ddata), "data": ddata.hex()}
    inventory.sort(key=lambda v: (v["name"], v["guid"]))
    return {"volume_offset": volume_offset, "store_offset": volume_offset + start,
            "current": current, "defaults": defaults, "variable_inventory": inventory}


# --------------------------------------------------------------------------- profile

MENU_MODULES = ("Setup", "CbsSetupDxe")
TAB_MODULE = "AMITSE"
TAB_RECORD = 32  # formset GUID (16) + form id u16 + reserved (14), as laid out by AMITSE


def top_level_tabs(tse_payload, menus):
    """Find AMITSE's ordered top-level page table: runs of (formset GUID, form id) records.

    A run is accepted only if every record names a formset parsed from this
    image and a form that exists in it, and its reserved bytes are zero.
    """
    forms = {(m["formset"]["guid"], f["id"]): f["title"] for m in menus if m["formset"]
             for f in m["forms"]}
    guids = {m["formset"]["guid"] for m in menus if m["formset"]}
    best, pos = [], 0
    while pos + TAB_RECORD <= len(tse_payload):
        run, p = [], pos
        while p + TAB_RECORD <= len(tse_payload):
            g, fid = guid(tse_payload, p), u16(tse_payload, p + 16)
            if g not in guids or (g, fid) not in forms or any(tse_payload[p + 18:p + TAB_RECORD]):
                break
            run.append({"payload_offset": p, "formset_guid": g, "form_id": fid,
                        "title": forms[(g, fid)]})
            p += TAB_RECORD
        if len(run) > len(best):
            best = run
        pos = p if run else pos + 4
    return best if len(best) >= 3 else []


def profile(path, label=None, base=None):
    """Profile the image at `path`; with `base` (another profile), record the difference."""
    src = Path(path)
    return profile_bytes(src.read_bytes(), src.name, label, base)


def profile_bytes(image, file_name, label=None, base=None):
    if len(image) == 0 or len(image) & (len(image) - 1):
        raise ImageError("image size is not a power of two; refusing partial dumps")
    volumes = []
    for off in find_volumes(image):
        if any(v["offset"] <= off < v["offset"] + v["size"] for v in volumes):
            continue
        volumes.append(parse_volume(image, off))
    modules, menus, payload_hashes, tse = [], [], {}, None
    for f in iter_files(volumes):
        if f["type"] == "pad":
            continue
        payloads = module_payloads(f)
        digest = sha256(b"".join(p for _, p in payloads)) if payloads else None
        modules.append({"guid": f["guid"], "name": f.get("name"), "type": f["type"],
                        "file_offset": f["offset"], "file_size": f["size"],
                        "payload_sha256": digest})
        if f.get("name") == TAB_MODULE:
            tse = next((p for t, p in payloads if t == "pe32"), None)
            payload_hashes[TAB_MODULE] = sha256(tse) if tse else None
        if f.get("name") in MENU_MODULES:
            for stype, payload in payloads:
                payload_hashes[f["name"]] = sha256(payload)
                strings = find_string_packages(payload)
                text = strings.get("en-US") or next(iter(strings.values()), {})
                for pkg_off, body in find_form_packages(payload):
                    parsed = parse_ifr(body, text)
                    parsed["module"] = f["name"]
                    parsed["module_guid"] = f["guid"]
                    parsed["package_offset"] = pkg_off
                    parsed["languages"] = sorted(strings)
                    menus.append(parsed)
    tabs = top_level_tabs(tse, menus) if tse else []
    nvram = None
    wanted = {(v["name"], v["guid"]): v["size"] for m in menus for v in m["varstores"]
              if v.get("name") and v["kind"] in ("buffer", "efi")}
    for vol in volumes:
        nvram = parse_nvram(image, vol["offset"], vol["size"], wanted)
        if nvram is not None:
            break
    result = {
        "schema_version": PROFILE_SCHEMA_VERSION,
        "profile_kind": "bc250_firmware_profile",
        "extractor": dict(EXTRACTOR),
        "export": None,
        "label": label or file_name,
        "source": {"file_name": file_name, "size": len(image), "sha256": sha256(image)},
        "evidence": {"origin": "external_source", "verification": "unverified",
                     "availability": "not_assessed", "risk_level": "L0"},
        "amd_layout": amd_layout(image),
        "volumes": [{"offset": v["offset"], "size": v["size"],
                     "filesystem_guid": v["filesystem_guid"], "file_count": len(v["files"])}
                    for v in volumes],
        "modules": modules,
        "menu_module_sha256": payload_hashes,
        "top_level_tabs": tabs,
        "setup_menus": menus,
        "nvram": nvram,
        "default_consistency": default_consistency(menus, nvram),
        "modification": None,
        "limitations": [
            "Derived from an image file; not proof the image is installed on any board.",
            "Menu questions describe firmware UI and storage, not verified hardware effects.",
            "No firmware code is executed or emulated.",
        ],
    }
    if base is not None:
        result["modification"] = diff_profiles(base, result)
    return result


def default_consistency(menus, nvram):
    """Compare each question's IFR default with the bytes stored in NVRAM.

    Agreement is internal evidence that offsets and widths were decoded
    correctly; it says nothing about hardware behavior.
    """
    if not nvram:
        return None
    out = []
    for source in ("current", "standard_defaults"):
        stores = nvram["current"] if source == "current" else nvram["defaults"].get("standard", {})
        for menu in menus:
            for store in menu["varstores"]:
                var = stores.get(f"{store['name']}:{store['guid']}")
                if not var:
                    continue
                data = bytes.fromhex(var["data"])
                match = mismatch = undecidable = 0
                for form in menu["forms"]:
                    for q in form["items"]:
                        if q.get("varstore_id") != store["id"] or q.get("offset") is None \
                                or q.get("default_value") is None or "width" not in q:
                            undecidable += q.get("varstore_id") == store["id"]
                            continue
                        raw = data[q["offset"]:q["offset"] + q["width"]]
                        if len(raw) != q["width"]:
                            mismatch += 1
                        elif int.from_bytes(raw, "little") == int(q["default_value"]):
                            match += 1
                        else:
                            mismatch += 1
                out.append({"variable": store["name"], "guid": store["guid"], "nvram_source": source,
                            "matching": match, "differing": mismatch,
                            "without_comparable_default": undecidable})
    return out


def diff_profiles(base, other):
    """Module- and menu-level difference between two profiles of the same board family."""
    def by_name(p):
        out, seen = {}, {}
        for m in p["modules"]:
            key = m["name"] or m["guid"]
            seen[key] = seen.get(key, 0) + 1
            out[key if seen[key] == 1 else f"{key}#{seen[key]}"] = m["payload_sha256"]
        return out

    a, b = by_name(base), by_name(other)
    changed = sorted(k for k in a.keys() & b.keys() if a[k] != b[k])

    def refs(p):
        out = {}
        for menu in p["setup_menus"]:
            for form in menu["forms"]:
                for item in form["items"]:
                    if item["kind"] == "ref":
                        out.setdefault((menu["module"], form["id"]), []).append(
                            {"prompt": item["prompt"], "target_form_id": item["target_form_id"],
                             "target_formset_guid": item.get("target_formset_guid")})
        return out

    ra, rb = refs(base), refs(other)
    form_changes = [{"module": k[0], "form_id": k[1], "base_refs": ra.get(k, []),
                     "other_refs": rb.get(k, [])}
                    for k in sorted(ra.keys() | rb.keys()) if ra.get(k) != rb.get(k)]
    return {"base_sha256": base["source"]["sha256"], "other_sha256": other["source"]["sha256"],
            "base_label": base["label"], "other_label": other["label"],
            "top_level_tabs": {"base": [t["title"] for t in base["top_level_tabs"]],
                               "other": [t["title"] for t in other["top_level_tabs"]]},
            "changed_modules": changed,
            "added_modules": sorted(b.keys() - a.keys()),
            "removed_modules": sorted(a.keys() - b.keys()),
            "menu_reference_changes": form_changes}


EXPORT_EXCLUSIONS = (
    "NVRAM variable bytes copied from the image (replaced by an IFR-default reconstruction)",
    "NVRAM variable inventory (names, GUIDs, sizes of non-setup variables)",
    "NVRAM default stores (StdDefaults/MfgDefaults contents)",
)


def export_workbench(full):
    """Reduce a complete private profile to the reviewed subset the public workbench may serve.

    Menus, tabs, module/directory inventory metadata, consistency counts and the
    modification diff are kept. No NVRAM bytes leave the private profile: each
    setup variable is rebuilt from IFR defaults (question bytes set to their
    standard default, every other byte zero) so the setup model still has a
    base state. The private profile's matching counts show how faithful that is.
    """
    if full.get("export") is not None:
        raise ImageError("profile is already an export")
    out = json.loads(json.dumps(full))
    nvram = out["nvram"]
    if nvram is not None:
        rebuilt = {}
        for menu in out["setup_menus"]:
            for store in menu["varstores"]:
                key = f"{store['name']}:{store['guid']}"
                if key not in nvram["current"] or store["kind"] == "name_value":
                    continue
                buf = bytearray(store["size"])
                for form in menu["forms"]:
                    for q in form["items"]:
                        if q.get("varstore_id") == store["id"] and q.get("offset") is not None \
                                and q.get("default_value") is not None and "width" in q \
                                and q["offset"] + q["width"] <= len(buf):
                            buf[q["offset"]:q["offset"] + q["width"]] = \
                                int(q["default_value"]).to_bytes(q["width"], "little")
                rebuilt[key] = {"name": store["name"], "guid": store["guid"], "size": len(buf),
                                "data": buf.hex(), "provenance": "reconstructed_from_ifr_defaults"}
        out["nvram"] = {"volume_offset": nvram["volume_offset"], "store_offset": nvram["store_offset"],
                        "current": rebuilt, "defaults": {}, "variable_inventory": []}
    canonical_full = json.dumps(full, sort_keys=True, separators=(",", ":")).encode()
    out["export"] = {"kind": "workbench", "source_profile_sha256": sha256(canonical_full),
                     "excluded": list(EXPORT_EXCLUSIONS)}
    out["limitations"] = out["limitations"] + [
        "Workbench export: setup values are IFR defaults, not the image's stored NVRAM bytes."]
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("image", type=Path, nargs="?")
    parser.add_argument("--export-workbench", type=Path, metavar="PROFILE",
                        help="write the reviewed public subset of an existing complete profile")
    parser.add_argument("--label")
    parser.add_argument("--base", type=Path,
                        help="unmodified image this one was derived from; records the difference")
    parser.add_argument("--base-label", help="label recorded for the --base image")
    parser.add_argument("--output", type=Path, help="new file to create (never overwritten)")
    args = parser.parse_args(argv)
    if (args.image is None) == (args.export_workbench is None):
        parser.error("give either an image or --export-workbench PROFILE")
    try:
        if args.export_workbench:
            result = export_workbench(json.loads(args.export_workbench.read_text(encoding="utf-8")))
        else:
            base = profile(args.base, args.base_label) if args.base else None
            result = profile(args.image, args.label, base)
    except ImageError as exc:
        parser.error(str(exc))
    content = json.dumps(result, indent=1, sort_keys=True) + "\n"
    if args.output:
        with open(args.output, "x", encoding="utf-8") as handle:
            handle.write(content)
    else:
        sys.stdout.write(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
