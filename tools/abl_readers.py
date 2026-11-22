"""Read-only static search of the PSP AGESA bootloaders (ABLs) for APCB parameter reads.

For each PSP directory entry of type 0x30-0x37 it records the AMD firmware
header fields from tools/bios_profile.py. An encrypted body is not opened and
is recorded as a negative result. A compressed body is inflated in memory with
zlib, bounded by the header's uncompressed size. The plaintext is searched,
and never written anywhere.

In the plaintext (Thumb-2 code) it looks for each APCB token loaded into r0 by
an immediate (``movw r0, #token``, or ``movs r0, #token`` for tokens below
0x100) and followed within 24 bytes by a ``bl``. Under the ARM procedure call
standard r0 is the first argument. The most frequent ``bl`` target among the
``movw`` sites (tokens of 0x100 and above) is taken as the ABL's parameter getter, and it is accepted only if its
code, or a function it calls, holds the APCB group ids 0x1701-0x1707 and the
0x1FFF list terminator as immediates.

A site is graded ``code_found`` when every instruction between the load and
the call is recognized and none writes r0. It is graded ``inferred`` when an
instruction is not recognized, when the getter is not verified, or when the
token is below 0x100: PSP tokens share those numbers with CBS tokens, which
the same getter also serves.

A site shows that the ABL asks the APCB library for that token. It does not
show what the ABL does with the value. No code is executed or emulated.
"""
import argparse
import collections
import hashlib
import importlib.util
import json
import struct
import sys
import zlib
from pathlib import Path

SEARCHER = {"tool": "tools/abl_readers.py", "version": "0.1"}
ABL_TYPES = range(0x30, 0x38)
MAX_PLAINTEXT = 4 * 1024 * 1024
CALL_WINDOW = 24
GROUP_IDS = tuple(range(0x1701, 0x1708))
TERMINATOR = 0x1FFF
NO_REGISTER = -1


def _bios_profile():
    spec = importlib.util.spec_from_file_location("bios_profile", Path(__file__).with_name("bios_profile.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- Thumb-2 helpers

def movw_r0(value):
    """Encoding of ``movw r0, #value`` (T3)."""
    return struct.pack("<HH", 0xF240 | (value >> 11 & 1) << 10 | value >> 12 & 0xF, (value >> 8 & 7) << 12 | value & 0xFF)


def movs_r0(value):
    """Encoding of ``movs r0, #value`` (T1), value < 0x100."""
    return struct.pack("<H", 0x2000 | value)


def bl_target(code, at):
    """Target of a ``bl`` (T1) at ``at``, or None."""
    if at + 4 > len(code):
        return None
    a, b = struct.unpack_from("<HH", code, at)
    if (a & 0xF800) != 0xF000 or (b & 0xD000) != 0xD000:
        return None
    s = a >> 10 & 1
    i1, i2 = 1 - ((b >> 13 & 1) ^ s), 1 - ((b >> 11 & 1) ^ s)
    offset = s << 24 | i1 << 23 | i2 << 22 | (a & 0x3FF) << 12 | (b & 0x7FF) << 1
    return at + 4 + (offset - (1 << 25) if s else offset)


def written_register(code, at):
    """(length, destination register or NO_REGISTER) for the instruction forms this search accepts, else None."""
    if at + 2 > len(code):
        return None
    h = struct.unpack_from("<H", code, at)[0]
    if h >> 11 in (0b11101, 0b11110, 0b11111):
        if at + 4 > len(code):
            return None
        a, b = struct.unpack_from("<HH", code, at)
        if (a & 0xF800) == 0xF000 and not b & 0x8000 and (a & 0x0200) == 0:
            return 4, b >> 8 & 0xF                       # data processing, modified immediate
        if (a & 0xFA00) == 0xF200 and not b & 0x8000:
            return 4, b >> 8 & 0xF                       # plain binary immediate (ADDW, SUBW, MOVW, MOVT)
        if (a & 0xFFF0) == 0xF8D0:
            return 4, b >> 12 & 0xF                      # LDR.W Rt, [Rn, #imm12]
        if (a & 0xFFF0) in (0xF8C0, 0xF880, 0xF8A0):
            return 4, NO_REGISTER                        # STR.W / STRB.W / STRH.W imm12
        return None
    top = h >> 11
    if top == 0b00100 or top in (0b10101, 0b10011, 0b01001):
        return 2, h >> 8 & 7                             # MOVS imm8, ADD Rd,SP, LDR Rt,[SP], LDR literal
    if h >> 8 == 0x46:
        return 2, (h & 7) | (h >> 4 & 8)                 # MOV Rd, Rm
    if top in (0b01101, 0b01111, 0b10001) or h >> 9 in (0b0001110, 0b0001111):
        return 2, h & 7                                  # LDR/LDRB/LDRH imm5, ADDS/SUBS imm3
    if top in (0b10010, 0b01100, 0b01110, 0b10000):
        return 2, NO_REGISTER                            # stores
    return None


def thumb_immediates(code, start, length):
    """Immediates of every ``movw`` in ``code[start:start+length]``."""
    out = set()
    for at in range(start, min(len(code) - 3, start + length), 2):
        a, b = struct.unpack_from("<HH", code, at)
        if (a & 0xFBF0) == 0xF240 and not b & 0x8000:
            out.add((a & 0xF) << 12 | (a >> 10 & 1) << 11 | (b >> 12 & 7) << 8 | b & 0xFF)
    return out


def calls_in(code, start, length):
    return [t for at in range(start, min(len(code) - 3, start + length), 2)
            if (t := bl_target(code, at)) is not None and 0 <= t < len(code)]


# --------------------------------------------------------------------------- search

def open_body(image, entry):
    """(plaintext or None, status, reason) for one ABL entry; never writes anything."""
    header = entry["header"]
    if entry["content_status"] != "hashed" or header.get("status") != "parsed":
        return None, "UNKNOWN", f"header {header.get('status')}: {header.get('reason', 'not parsed')}"
    if header["encrypted"]:
        return None, "encrypted", "header marks the body encrypted; it is not opened (no decryption attempted)"
    start = entry["offset"] + 0x100
    if not header["compressed"]:
        return image[start:start + header["size_signed"]], "plaintext", None
    zlib_size = struct.unpack_from("<I", image, entry["offset"] + 0x54)[0]
    expected = struct.unpack_from("<I", image, entry["offset"] + 0x50)[0]
    if not 0 < zlib_size <= entry["size"] - 0x100 or not 0 < expected <= MAX_PLAINTEXT:
        return None, "UNKNOWN", f"compressed sizes {zlib_size:#x}/{expected:#x} out of bounds"
    inflater = zlib.decompressobj()
    try:
        plain = inflater.decompress(image[start:start + zlib_size], expected + 1)
    except zlib.error as exc:
        return None, "UNKNOWN", f"zlib: {exc}"
    if len(plain) != expected or not inflater.eof:
        return None, "UNKNOWN", f"inflated {len(plain):#x} bytes, header says {expected:#x}"
    return plain, "decompressed", None


def call_sites(code, token):
    """[(load_offset, call_offset, target, r0_preserved)] for immediate loads of ``token`` into r0."""
    patterns = [movw_r0(token)] + ([movs_r0(token)] if token < 0x100 else [])
    out = []
    for pattern in patterns:
        at = code.find(pattern)
        while at != -1:
            if at % 2 == 0:
                call = next((j for j in range(at + len(pattern), at + len(pattern) + CALL_WINDOW, 2)
                             if bl_target(code, j) is not None), None)
                if call is not None:
                    j, preserved = at + len(pattern), True
                    while j < call:
                        step = written_register(code, j)
                        if step is None or step[1] == 0:
                            preserved = False
                            break
                        j += step[0]
                    out.append((at, call, bl_target(code, call), preserved and j == call))
            at = code.find(pattern, at + 1)
    return out


def verify_getter(code, start, window=0x300):
    """Evidence that the function at ``start`` (or one it calls) walks APCB groups and the 0x1FFF terminator."""
    own = thumb_immediates(code, start, window)
    for callee in [start] + calls_in(code, start, window // 2):
        found = thumb_immediates(code, callee, window)
        if set(GROUP_IDS) <= found and TERMINATOR in found:
            return {"verified": True, "evidence": f"function {callee:#x} holds immediates 0x1701-0x1707 and 0x1fff",
                    "token_limit_immediate": 0x1FFE in own}
    return {"verified": False, "evidence": "no function within reach holds all APCB group ids and 0x1fff",
            "token_limit_immediate": 0x1FFE in own}


def search(image, tokens):
    """ABL inventory and token reader sites for ``tokens`` ({token: group tag})."""
    layout = _bios_profile().amd_layout(image)
    abls = []
    for directory in layout["directories"]:
        if directory.get("signature") not in ("$PSP", "$PL2", "2PSP"):
            continue
        for entry in directory["entries"]:
            if entry["type"] not in ABL_TYPES:
                continue
            header = entry["header"]
            record = {"type": entry["type"], "source_name": entry["source_name"], "offset": entry["offset"],
                      "size": entry["size"], "sha256": entry["sha256"],
                      "header": {k: header.get(k) for k in ("status", "version", "signed", "signature_type",
                                                              "signature_key_id", "encrypted", "compressed")}}
            code, status, reason = open_body(image, entry)
            record.update(body_status=status, reason=reason, getter=None, sites=[])
            if code is not None:
                record.update(plaintext_size=len(code), plaintext_sha256=sha256(code))
                found = {t: call_sites(code, t) for t in tokens}
                # Vote only with movw sites: ``movs r0, #small; bl`` is too common to identify a getter.
                targets = collections.Counter(s[2] for t, sites in found.items() if t >= 0x100 for s in sites)
                if targets:
                    getter = targets.most_common(1)[0][0]
                    record["getter"] = {"offset": getter, "calls": targets[getter], **verify_getter(code, getter)}
                    for token, sites in sorted(found.items()):
                        for load, call, target, preserved in sites:
                            if target != getter:
                                continue
                            grade = "code_found" if preserved and record["getter"]["verified"] and token >= 0x100 \
                                else "inferred"
                            record["sites"].append({"token": token, "group": tokens[token], "load_offset": load,
                                                    "call_offset": call, "r0_preserved": preserved, "grade": grade})
            abls.append(record)
    return {"searcher": dict(SEARCHER), "abls": abls}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("image", type=Path)
    parser.add_argument("--tokens", type=Path, required=True,
                        help="memory-config.json whose parameters give the tokens to search for")
    parser.add_argument("--output", type=Path, required=True, help="new file to create (never overwritten)")
    args = parser.parse_args(argv)
    model = json.loads(args.tokens.read_text(encoding="utf-8"))
    tokens = {p["token"]: p["group"] for p in model["parameters"] if p["group"] != "CBSG"}
    result = search(args.image.read_bytes(), tokens)
    with open(args.output, "x", encoding="utf-8") as handle:
        handle.write(json.dumps(result, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
