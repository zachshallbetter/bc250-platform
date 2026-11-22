"""Read-only static trace from BC-250 setup questions to the firmware code that reads them.

For each selected HII question this tool records where its value is stored
(varstore name, GUID, offset, width, decoded by tools/bios_profile.py), which
firmware modules read that byte range, the image location of each read, and the
platform effect claimed for the setting together with an evidence grade and a
pinned source. The output follows schemas/setting-dependency.schema.json.

Method (static only; no firmware is executed or emulated):

* A bounds-checked IA32/x64 instruction-length decoder written for this tool
  (standard library only) decodes module code. llvm-objdump can optionally
  re-disassemble every reported instruction as an independent cross-check.
* IA32 modules: every ``push <varstore GUID address>`` that is the GUID argument
  of a GetVariable-shaped call (EFI_PEI_READ_ONLY_VARIABLE2_PPI argument order)
  seeds a flow-insensitive data-flow pass over the enclosing function. It follows
  the variable buffer through frame slots, registers and direct calls (depth 4)
  and records every memory access whose address is buffer + constant.
* AMD CBS IDS NV table builders (functions storing the ``$INV`` signature) are
  traced with argument 0 seeded as the AmdSetup buffer. Each read is tagged with
  the IDS NV identifier the builder stores next to the copied value; the seed is
  corroborated by comparing every entry with the IFR question at that offset.
* Instructions that pass a selected IDS NV identifier to a function that checks
  the ``$INV`` signature are reported as IDS NV consumers.
* x64 modules: varstore GUID references are located (RIP-relative) but their
  data flow is not traced; the record says so.

A read found in code shows only that firmware consumes the stored value. It does
not show what the value does to hardware; that needs documentation or a
measurement on a board, graded separately. Images are untrusted input.
"""
import argparse
import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

SCHEMA_VERSION = "0.1"
TOOL = {"tool": "tools/setting_deps.py", "version": "0.1"}
INV_SIGNATURE = 0x564E4924  # "$INV", AMD IDS NV table header
TRACE_DEPTH = 4
MAX_FUNCTION_BYTES = 0x40000
MAX_PROLOGUE_SEARCH = 0x20000

_spec = importlib.util.spec_from_file_location("bios_profile", Path(__file__).with_name("bios_profile.py"))
bp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bp)
ImageError = bp.ImageError

# --------------------------------------------------------------------------- decoder
PREFIXES = {0x26, 0x2E, 0x36, 0x3E, 0x64, 0x65, 0x66, 0x67, 0xF0, 0xF2, 0xF3}
X64_INVALID = {0x06, 0x07, 0x0E, 0x16, 0x17, 0x1E, 0x1F, 0x27, 0x2F, 0x37, 0x3F, 0x60, 0x61,
               0x62, 0x82, 0x9A, 0xC4, 0xC5, 0xD4, 0xD5, 0xD6, 0xEA}


def _one_byte_forms():
    t = {}
    for base in range(0x00, 0x40, 8):
        for i in range(4):
            t[base + i] = "m"
        t[base + 4], t[base + 5] = "b", "z"
    for op in (0x06, 0x07, 0x0E, 0x16, 0x17, 0x1E, 0x1F, 0x27, 0x2F, 0x37, 0x3F):
        t[op] = ""
    for op in range(0x40, 0x62):
        t[op] = ""
    t.update({0x62: "m", 0x63: "m", 0x68: "z", 0x69: "mz", 0x6A: "b", 0x6B: "mb"})
    for op in range(0x6C, 0x70):
        t[op] = ""
    for op in range(0x70, 0x80):
        t[op] = "b"
    t.update({0x80: "mb", 0x81: "mz", 0x82: "mb", 0x83: "mb"})
    for op in range(0x84, 0x90):
        t[op] = "m"
    for op in range(0x90, 0xA0):
        t[op] = ""
    t[0x9A] = "p"
    for op in range(0xA0, 0xA4):
        t[op] = "a"
    for op in range(0xA4, 0xB0):
        t[op] = ""
    t.update({0xA8: "b", 0xA9: "z"})
    for op in range(0xB0, 0xB8):
        t[op] = "b"
    for op in range(0xB8, 0xC0):
        t[op] = "v"
    t.update({0xC0: "mb", 0xC1: "mb", 0xC2: "w", 0xC3: "", 0xC4: "m", 0xC5: "m", 0xC6: "mb",
              0xC7: "mz", 0xC8: "wb", 0xC9: "", 0xCA: "w", 0xCB: "", 0xCC: "", 0xCD: "b",
              0xCE: "", 0xCF: "", 0xD4: "b", 0xD5: "b", 0xD6: "", 0xD7: ""})
    for op in list(range(0xD0, 0xD4)) + list(range(0xD8, 0xE0)):
        t[op] = "m"
    for op in range(0xE0, 0xE8):
        t[op] = "b"
    t.update({0xE8: "z", 0xE9: "z", 0xEA: "p", 0xEB: "b", 0xF1: "", 0xF4: "", 0xF5: "",
              0xF6: "m", 0xF7: "m", 0xFE: "m", 0xFF: "m"})
    for op in list(range(0xEC, 0xF0)) + list(range(0xF8, 0xFE)):
        t[op] = ""
    return t


def _two_byte_forms():
    t = {}
    m_ops = ([0x00, 0x01, 0x02, 0x03, 0x0D] + list(range(0x10, 0x24)) + list(range(0x28, 0x30))
             + list(range(0x40, 0x70)) + [0x74, 0x75, 0x76] + list(range(0x78, 0x80))
             + list(range(0x90, 0xA0)) + [0xA3, 0xA5, 0xAB, 0xAD, 0xAE, 0xAF]
             + list(range(0xB0, 0xBA)) + list(range(0xBB, 0xC2)) + [0xC3, 0xC7]
             + list(range(0xD0, 0x100)))
    for op in m_ops:
        t[op] = "m"
    for op in (0x70, 0x71, 0x72, 0x73, 0xA4, 0xAC, 0xBA, 0xC2, 0xC4, 0xC5, 0xC6):
        t[op] = "mb"
    for op in range(0x80, 0x90):
        t[op] = "z"
    for op in [0x05, 0x06, 0x07, 0x08, 0x09, 0x0B, 0x0E, 0x77, 0xA0, 0xA1, 0xA2, 0xA8, 0xA9, 0xAA] \
            + list(range(0x30, 0x38)) + list(range(0xC8, 0xD0)):
        t[op] = ""
    return t


ONE_BYTE = _one_byte_forms()
TWO_BYTE = _two_byte_forms()


class Insn:
    """One decoded instruction. ``op`` is the opcode with escape bytes folded in (0x0FB6, 0x0F38xx)."""
    __slots__ = ("off", "length", "op", "opsize16", "rex_w", "mod", "reg", "rm", "mem", "imm", "imm_size", "target")

    def __init__(self, off):
        self.off, self.length, self.op = off, 0, None
        self.opsize16 = self.rex_w = False
        self.mod = self.reg = self.rm = None
        self.mem = None  # {"base": reg|None|"rip", "index": reg|None, "scale": n, "disp": int}
        self.imm = self.imm_size = self.target = None


def _signed(value, bits):
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def decode(data, off, x64=False, limit=None):
    """Decode one instruction at ``data[off]``; None when the bytes are not a supported encoding."""
    end = min(len(data), limit if limit is not None else len(data))
    pos, ins = off, Insn(off)
    rex = 0
    addr16 = False
    while pos < end and data[pos] in PREFIXES:
        ins.opsize16 |= data[pos] == 0x66
        addr16 |= data[pos] == 0x67
        pos += 1
        if pos - off > 14:
            return None
    if x64 and pos < end and 0x40 <= data[pos] <= 0x4F:
        rex = data[pos]
        pos += 1
    if pos >= end:
        return None
    ins.rex_w = bool(rex & 8)
    if addr16 and not x64:
        return None  # 16-bit addressing never appears in this firmware's 32-bit code
    op = data[pos]
    pos += 1
    if op == 0x0F:
        if pos >= end:
            return None
        op2 = data[pos]
        pos += 1
        if op2 in (0x38, 0x3A):
            if pos >= end:
                return None
            ins.op = 0x0F0000 | op2 << 8 | data[pos]
            pos += 1
            form = "m" if op2 == 0x38 else "mb"
        else:
            form = TWO_BYTE.get(op2)
            ins.op = 0x0F00 | op2
    else:
        if x64 and op in X64_INVALID:
            return None
        form = ONE_BYTE.get(op)
        ins.op = op
    if form is None:
        return None
    if "m" in form:
        if pos >= end:
            return None
        modrm = data[pos]
        pos += 1
        mod, reg, rm = modrm >> 6, (modrm >> 3) & 7, modrm & 7
        ins.mod, ins.reg = mod, reg | (8 if rex & 4 else 0)
        if mod == 3:
            ins.rm = rm | (8 if rex & 1 else 0)
        else:
            base, index, scale, disp_size = rm | (8 if rex & 1 else 0), None, 1, 0
            if rm == 4:
                if pos >= end:
                    return None
                sib = data[pos]
                pos += 1
                scale = 1 << (sib >> 6)
                idx = ((sib >> 3) & 7) | (8 if rex & 2 else 0)
                index = None if idx == 4 else idx
                base = (sib & 7) | (8 if rex & 1 else 0)
                if (sib & 7) == 5 and mod == 0:
                    base, disp_size = None, 4
            elif rm == 5 and mod == 0:
                base, disp_size = ("rip" if x64 else None), 4
            if mod == 1:
                disp_size = 1
            elif mod == 2:
                disp_size = 4
            disp = 0
            if disp_size:
                if pos + disp_size > end:
                    return None
                raw = int.from_bytes(data[pos:pos + disp_size], "little")
                disp = _signed(raw, disp_size * 8)
                pos += disp_size
            ins.mem = {"base": base, "index": index, "scale": scale, "disp": disp}
    zsize = 2 if ins.opsize16 else 4
    imm_size = 0
    if "b" in form:
        imm_size += 1
    if "w" in form:
        imm_size += 2
    if "z" in form:
        imm_size += zsize
    if form == "v":
        imm_size = 8 if ins.rex_w else zsize
    elif form == "a":
        imm_size = 8 if x64 else 4
    elif form == "p":
        imm_size = zsize + 2
    if ins.op in (0xF6, 0xF7) and ins.reg & 7 in (0, 1):
        imm_size = 1 if ins.op == 0xF6 else zsize
    if imm_size:
        if pos + imm_size > end:
            return None
        if form == "wb":
            ins.imm = int.from_bytes(data[pos:pos + 2], "little")
        else:
            ins.imm = int.from_bytes(data[pos:pos + imm_size], "little")
        ins.imm_size = imm_size
        pos += imm_size
    ins.length = pos - off
    if ins.op in (0xE8, 0xE9) or 0x70 <= ins.op <= 0x7F or ins.op == 0xEB or 0x0F80 <= ins.op <= 0x0F8F \
            or 0xE0 <= ins.op <= 0xE3:
        ins.target = pos + _signed(ins.imm, ins.imm_size * 8)
    return ins


# --------------------------------------------------------------------------- module images
class ModuleImage:
    """A PE32/PE32+ or TE payload with its section map; offsets index ``data``."""

    def __init__(self, name, guid, kind, data):
        self.name, self.guid, self.kind, self.data = name, guid, kind, data
        self.sha256 = bp.sha256(data)
        self.sections = []  # (va, vsize, file_off, raw_size, characteristics)
        if kind == "te":
            self._parse_te()
        elif kind == "pe32":
            self._parse_pe()
        else:
            raise ImageError(f"{name}: unsupported payload kind {kind}")
        self.x64 = self.machine == 0x8664
        self.arch = {0x14C: "ia32", 0x8664: "x64"}.get(self.machine, f"{self.machine:#06x}")

    def _section_table(self, off, count, adjust):
        for i in range(count):
            h = off + 40 * i
            if h + 40 > len(self.data):
                raise ImageError(f"{self.name}: section table overruns payload")
            vsize, rva, raw_size, raw_ptr = struct.unpack_from("<IIII", self.data, h + 8)
            chars = bp.u32(self.data, h + 36)
            file_off = raw_ptr - adjust
            if file_off < 0 or file_off + raw_size > len(self.data):
                raise ImageError(f"{self.name}: section {i} lies outside the payload")
            self.sections.append((self.image_base + rva, vsize, file_off, raw_size, chars))

    def _parse_te(self):
        if self.data[:2] != b"VZ" or len(self.data) < 40:
            raise ImageError(f"{self.name}: not a TE image")
        self.machine = bp.u16(self.data, 2)
        count, stripped = bp.u8(self.data, 4), bp.u16(self.data, 6)
        self.image_base = bp.u64(self.data, 0x10)
        self._section_table(40, count, stripped - 40)

    def _parse_pe(self):
        if self.data[:2] != b"MZ" or len(self.data) < 0x40:
            raise ImageError(f"{self.name}: not a PE image")
        pe = bp.u32(self.data, 0x3C)
        if pe + 24 > len(self.data) or self.data[pe:pe + 4] != b"PE\0\0":
            raise ImageError(f"{self.name}: missing PE signature")
        self.machine = bp.u16(self.data, pe + 4)
        count, opt_size = bp.u16(self.data, pe + 6), bp.u16(self.data, pe + 20)
        opt = pe + 24
        magic = bp.u16(self.data, opt)
        self.image_base = bp.u32(self.data, opt + 28) if magic == 0x10B else bp.u64(self.data, opt + 24)
        self._section_table(opt + opt_size, count, 0)

    def off_to_va(self, off):
        for va, vsize, foff, raw, _ in self.sections:
            if foff <= off < foff + raw:
                return va + off - foff
        return None

    def va_to_off(self, va):
        for sva, vsize, foff, raw, _ in self.sections:
            if sva <= va < sva + min(vsize or raw, raw):
                return foff + va - sva
        return None

    def code_ranges(self):
        return [(foff, foff + min(vsize or raw, raw)) for _, vsize, foff, raw, chars in self.sections
                if chars & 0x20000020]

    def in_code(self, off):
        return any(a <= off < b for a, b in self.code_ranges())

    def code_end(self, off):
        return next((b for a, b in self.code_ranges() if a <= off < b), None)


def iter_module_images(image):
    """Every named PE32/TE payload in the image, in firmware-volume order."""
    volumes = []
    for off in bp.find_volumes(image):
        if any(v["offset"] <= off < v["offset"] + v["size"] for v in volumes):
            continue
        volumes.append(bp.parse_volume(image, off))
    for f in bp.iter_files(volumes):
        for stype, payload in bp.module_payloads(f):
            if stype in ("pe32", "te"):
                try:
                    yield ModuleImage(f.get("name"), f["guid"], stype, payload)
                except ImageError:
                    continue


# --------------------------------------------------------------------------- function walking
EBP, ESP, ESI, EDI, EBX = 5, 4, 6, 7, 3


def function_start(mod, off):
    """Nearest preceding ``push ebp; mov ebp, esp`` that follows padding or a return."""
    data = mod.data
    section_starts = {a for a, _ in mod.code_ranges()}
    lo = max(0, off - MAX_PROLOGUE_SEARCH)
    pos = off
    while pos >= lo:
        hit = data.rfind(b"\x55\x8b\xec", lo, pos + 3)
        if hit < 0:
            return None
        if hit == 0 or hit in section_starts or data[hit - 1] in (0xCC, 0xC3, 0x90) \
                or (hit >= 2 and data[hit - 2:hit] == b"\x8b\xff"):
            return hit
        pos = hit - 1
    return None


def function_insns(mod, start):
    """Linear decode from ``start`` until a return/jump past every local branch target."""
    end = mod.code_end(start)
    if end is None:
        return [], "start outside code"
    insns, pos, reach = [], start, start
    stop = min(end, start + MAX_FUNCTION_BYTES)
    while pos < stop:
        ins = decode(mod.data, pos, mod.x64, stop)
        if ins is None:
            return insns, f"undecodable bytes at payload offset {pos:#x}"
        insns.append(ins)
        if ins.target is not None and start <= ins.target < stop and ins.op != 0xE8:
            reach = max(reach, ins.target)
        pos += ins.length
        if ins.op in (0xC3, 0xC2) or (ins.op in (0xE9, 0xEB) and not (start <= ins.target < stop)):
            if pos > reach:
                return insns, None
        elif ins.op in (0xE9, 0xEB) and pos > reach and ins.target < pos:
            return insns, None
    return insns, None


def sweep(mod):
    """Linear sweep of every code range; returns (instructions, resync count)."""
    out, resync = [], 0
    for a, b in mod.code_ranges():
        pos = a
        while pos < b:
            ins = decode(mod.data, pos, mod.x64, b)
            if ins is None:
                pos += 1
                resync += 1
                continue
            out.append(ins)
            pos += ins.length
    return out, resync


# --------------------------------------------------------------------------- access classes
BYTE_SRC = {0x8A, 0x02, 0x0A, 0x12, 0x1A, 0x22, 0x2A, 0x32, 0x3A, 0x38, 0x84, 0x0FB6, 0x0FBE}
FULL_SRC = {0x8B, 0x03, 0x0B, 0x13, 0x1B, 0x23, 0x2B, 0x33, 0x3B, 0x39, 0x85}
WORD_SRC = {0x0FB7, 0x0FBF}
COMPARE = {0x38, 0x39, 0x3A, 0x3B, 0x84, 0x85}
REG_DEST = {0x8A, 0x8B, 0x8D, 0x0FB6, 0x0FB7, 0x0FBE, 0x0FBF, 0x02, 0x03, 0x0A, 0x0B, 0x12, 0x13,
            0x1A, 0x1B, 0x22, 0x23, 0x2A, 0x2B, 0x32, 0x33, 0x69, 0x6B, 0x0FAF} | set(range(0x0F40, 0x0F50))
WRITES = {0x88: 1, 0x89: 0, 0xC6: 1, 0xC7: 0}


def access_of(ins):
    """(kind, width) for an instruction's memory operand, or None when it has none."""
    if ins.mem is None:
        return None
    full = 8 if ins.rex_w else (2 if ins.opsize16 else 4)
    op, reg = ins.op, ins.reg & 7 if ins.reg is not None else None
    if op in BYTE_SRC:
        return ("compare" if op in COMPARE else "load", 1)
    if op in FULL_SRC:
        return ("compare" if op in COMPARE else "load", full)
    if op in WORD_SRC:
        return ("load", 2)
    if op in (0x80, 0x81, 0x83):
        width = 1 if op == 0x80 else full
        return ("compare", width) if reg == 7 else ("modify", width)
    if op in (0xF6, 0xF7):
        width = 1 if op == 0xF6 else full
        return ("compare", width) if reg in (0, 1) else ("modify", width)
    if op == 0xFF and reg == 6:
        return ("load", full)
    if op == 0x0FBA and reg == 4:
        return ("compare", full)
    if op in WRITES and not (op in (0xC6, 0xC7) and reg != 0):
        return ("write", WRITES[op] or full)
    if op == 0x8D:
        return None
    return ("other", full)


REG32 = ("eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi")
RM_DEST_MOD3 = {0x00, 0x01, 0x08, 0x09, 0x10, 0x11, 0x18, 0x19, 0x20, 0x21, 0x28, 0x29, 0x30, 0x31,
                0x88, 0x89, 0xC0, 0xC1, 0xC6, 0xC7, 0xD0, 0xD1, 0xD2, 0xD3}
BYTE_DEST = {0x8A, 0x02, 0x0A, 0x12, 0x1A, 0x22, 0x2A, 0x32, 0x88, 0x00, 0x08, 0x10, 0x18, 0x20, 0x28,
             0x30, 0xC0, 0xC6, 0xD0, 0xD2, 0x80, 0xB0, 0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7}
PCD_PPI_GUID = "06e81c58-4ad7-44bc-8390-f10265f72480"
# PCD_PPI member order from EDK2 MdePkg/Include/Ppi/Pcd.h at edk2-stable202405
# (3e722403cd16388a0e4044e705a2b34c841d76ca); 4-byte pointers in PEI.
PCD_PPI_MEMBERS = ("SetSku", "Get8", "Get16", "Get32", "Get64", "GetPtr", "GetBool", "GetSize",
                   "Get8Ex", "Get16Ex", "Get32Ex", "Get64Ex", "GetPtrEx", "GetBoolEx", "GetSizeEx",
                   "Set8", "Set16", "Set32", "Set64", "SetPtr", "SetBool")


PCD_PROTOCOL_GUID = "11b34006-d85b-4d0a-a290-d5a571310ef7"
# PCD_PROTOCOL (MdePkg/Include/Protocol/Pcd.h, same revision): same order, 8-byte pointers in DXE.
PCD_PROTOCOL_MEMBERS = PCD_PPI_MEMBERS


def written_register(ins):
    """32-bit register (0-7) an instruction overwrites wholly or partly, or None."""
    op = ins.op
    if op in REG_DEST:
        reg = ins.reg & 7
        return reg & 3 if op in BYTE_DEST and reg >= 4 else reg
    if ins.mod == 3 and (op in RM_DEST_MOD3 or (op in (0x80, 0x81, 0x83) and ins.reg & 7 != 7)
                         or (op in (0xF6, 0xF7, 0xFE, 0xFF) and ins.reg & 7 in (0, 1, 2, 3))):
        rm = ins.rm & 7
        return rm & 3 if op in BYTE_DEST and rm >= 4 else rm
    if 0xB0 <= op <= 0xB7:
        return (op - 0xB0) & 3
    if 0xB8 <= op <= 0xBF:
        return op - 0xB8
    if 0x58 <= op <= 0x5F or 0x40 <= op <= 0x4F:
        return op & 7
    if op in (0x99, 0x0F32) or (op in (0xF6, 0xF7) and ins.reg & 7 >= 4):
        return 2
    return None


def _byte_value(consts, reg8):
    base = consts.get(reg8 & 3)
    if base is None:
        return None
    return (base >> 8 if reg8 >= 4 else base) & 0xFF


def read_context(mod, insns, index, consts):
    """What the instructions right after a load do with the loaded value (compare, store, call)."""
    ins = insns[index]
    if ins.op not in REG_DEST or ins.op == 0x8D:
        return None
    dest = ins.reg & 7
    byte_dest = ins.op in BYTE_DEST
    out, pushed = {}, []
    for n in insns[index + 1:index + 11]:
        op = n.op
        if op in (0x38, 0x3A, 0x39, 0x3B) and n.mod == 3 and dest in (n.reg & 7, n.rm & 7):
            other = n.rm & 7 if (n.reg & 7) == dest else n.reg & 7
            value = _byte_value(consts, other) if op in (0x38, 0x3A) else consts.get(other)
            out["compared_with"] = value if value is not None else REG32[other]
        elif op in (0x80, 0x83, 0x81) and n.mod == 3 and (n.reg & 7) == 7 and (n.rm & 7) == dest:
            out["compared_with"] = n.imm
        elif op in (0x3C, 0x3D) and dest == 0:
            out["compared_with"] = n.imm
        elif op == 0x50 + dest:
            pushed.append("value")
        elif op in (0x68, 0x6A):
            pushed.append(n.imm)
        elif op == 0xE8:
            if "value" in pushed:
                args = list(reversed(pushed))
                call = {"call_va": mod.off_to_va(n.off), "target_va": mod.off_to_va(n.target) if n.target else None,
                        "arguments": args}
                setter = pcd_setter(mod, n.target) if n.target is not None else None
                if setter:
                    call["pcd_ppi"] = setter
                out["passed_to"] = call
            break
        elif op in (0x88, 0x89) and n.mem is not None and (n.reg & 7) == dest:
            base = n.mem["base"]
            out["stored_to"] = {"base_register": REG32[base] if isinstance(base, int) and base < 8 else None,
                                "displacement": n.mem["disp"]}
            break
        elif written_register(n) == dest:
            break
    if byte_dest and not out:
        return None
    return out or None


def _guid_at(mod, va):
    off = mod.va_to_off(va) if va is not None else None
    if off is None or off + 16 > len(mod.data):
        return None
    return str(uuid.UUID(bytes_le=bytes(mod.data[off:off + 16])))


def _ppi_guids(mod, start, depth=3, seen=None):
    seen = seen if seen is not None else set()
    if start in seen or depth < 0 or not mod.in_code(start):
        return set()
    seen.add(start)
    found = set()
    insns, _ = function_insns(mod, start)
    for ins in insns[:64]:
        if ins.op == 0x68:
            g = _guid_at(mod, ins.imm)
            if g:
                found.add(g)
        elif ins.op == 0xE8 and ins.target is not None:
            found |= _ppi_guids(mod, ins.target, depth - 1, seen)
    return found


def pcd_setter(mod, target):
    """Recognize a thunk 'get PCD_PPI; call [eax+K]' and name the member, or None."""
    if mod.x64 or not mod.in_code(target):
        return None
    insns, _ = function_insns(mod, target)
    if not insns or insns[0].op != 0xE8 or insns[0].target is None:
        return None
    member = next((i for i in insns[1:8] if i.op == 0xFF and (i.reg & 7) == 2 and i.mem
                   and i.mem["base"] == 0 and i.mem["index"] is None), None)
    if member is None or PCD_PPI_GUID not in _ppi_guids(mod, insns[0].target):
        return None
    k = member.mem["disp"]
    name = PCD_PPI_MEMBERS[k // 4] if k % 4 == 0 and 0 <= k // 4 < len(PCD_PPI_MEMBERS) else None
    return {"ppi_guid": PCD_PPI_GUID, "member_offset": k, "member": name}


def pcd_token_consumers(modules, tokens):
    """token -> [(module, insn, member)] for PCD Get/Set calls on a token outside the setting reader.

    x64: ``call F; mov ecx, token; call [rax+K]`` where F (or a function F calls) references the
    PCD_PROTOCOL GUID, i.e. rax is the located PCD protocol. IA32: ``push token`` followed by a
    call to a PCD_PPI thunk.
    """
    out = {}
    if not tokens:
        return out
    for mod in modules:
        if mod.x64:
            if uuid.UUID(PCD_PROTOCOL_GUID).bytes_le not in mod.data:
                continue
            insns, _ = sweep(mod)
            getters = {}
            for i, ins in enumerate(insns):
                if ins.op != 0xB9 or ins.imm not in tokens or i == 0:
                    continue
                call = next((n for n in insns[i + 1:i + 4] if n.op == 0xFF and (n.reg & 7) == 2 and n.mem
                             and n.mem["base"] == 0 and n.mem["index"] is None), None)
                prev = insns[i - 1]
                if call is None or prev.op != 0xE8 or prev.target is None:
                    continue
                if prev.target not in getters:
                    getters[prev.target] = _x64_references_guid(mod, prev.target, PCD_PROTOCOL_GUID)
                if not getters[prev.target]:
                    continue
                k = call.mem["disp"]
                name = PCD_PROTOCOL_MEMBERS[k // 8] if k % 8 == 0 and k // 8 < len(PCD_PROTOCOL_MEMBERS) else None
                out.setdefault(ins.imm, []).append((mod, ins, {"protocol_guid": PCD_PROTOCOL_GUID,
                                                               "member_offset": k, "member": name}))
        elif mod.arch == "ia32" and uuid.UUID(PCD_PPI_GUID).bytes_le in mod.data:
            insns, _ = sweep(mod)
            thunks, getters = {}, {}
            for i, ins in enumerate(insns):
                if ins.op not in (0x68, 0x6A) or ins.imm not in tokens:
                    continue
                direct = next((n for n in insns[i + 1:i + 3] if n.op == 0xFF and (n.reg & 7) == 2 and n.mem
                               and n.mem["base"] == 0 and n.mem["index"] is None), None)
                getter = next((n for n in reversed(insns[max(0, i - 3):i]) if n.op == 0xE8), None)
                if direct is not None and getter is not None and getter.target is not None:
                    # call F (returns PCD_PPI); push token; call [eax+K]
                    if getter.target not in getters:
                        getters[getter.target] = PCD_PPI_GUID in _ppi_guids(mod, getter.target)
                    if getters[getter.target]:
                        k = direct.mem["disp"]
                        name = PCD_PPI_MEMBERS[k // 4] if k % 4 == 0 and k // 4 < len(PCD_PPI_MEMBERS) else None
                        out.setdefault(ins.imm, []).append((mod, ins, {"ppi_guid": PCD_PPI_GUID,
                                                                       "member_offset": k, "member": name}))
                    continue
                call = next((n for n in insns[i + 1:i + 4] if n.op == 0xE8), None)
                if call is None or call.target is None:
                    continue
                if call.target not in thunks:
                    thunks[call.target] = pcd_setter(mod, call.target)
                if thunks[call.target]:
                    out.setdefault(ins.imm, []).append((mod, ins, thunks[call.target]))
    return out


def _x64_references_guid(mod, start, guid_text, depth=2):
    """True when the x64 function at ``start`` (or one it calls) takes the address of the GUID."""
    if depth < 0 or not mod.in_code(start):
        return False
    insns, _ = function_insns(mod, start)
    for ins in insns[:80]:
        if ins.mem and ins.mem["base"] == "rip":
            va = mod.off_to_va(ins.off)
            if va is not None and _guid_at(mod, va + ins.length + ins.mem["disp"]) == guid_text:
                return True
        if ins.op == 0xE8 and ins.target is not None and _x64_references_guid(mod, ins.target, guid_text, depth - 1):
            return True
    return False


def _ebp_disp(ins):
    m = ins.mem
    if m and m["base"] == EBP and m["index"] is None:
        return m["disp"]
    return None


# --------------------------------------------------------------------------- data-flow (IA32)
class Trace:
    """Flow-insensitive tracking of 'pointer = setup buffer + delta' through one module."""

    def __init__(self, mod, varstore_size):
        self.mod, self.size = mod, varstore_size
        self.accesses, self.escapes, self.notes = [], [], []
        self.seen = set()

    def run(self, start, slots=None, regs=None, frame=None, path=(), builder=False):
        key = (start, tuple(sorted((slots or {}).items())), tuple(sorted((regs or {}).items())), frame)
        if key in self.seen or len(path) > TRACE_DEPTH:
            return
        self.seen.add(key)
        insns, problem = function_insns(self.mod, start)
        if problem:
            self.notes.append(f"{self.mod.name} function {self._va(start)}: {problem}")
        slots, regs = dict(slots or {}), dict(regs or {})
        path = path + (self._va(start),)
        pushes, last_id, size_code, consts, last_push_imm = [], None, 0, {}, None
        for index, ins in enumerate(insns):
            op, reg = ins.op, ins.reg
            disp = _ebp_disp(ins)
            acc = access_of(ins)
            # accesses through the frame buffer or a tracked pointer
            offset = None
            if acc and frame and disp is not None and frame[0] <= disp < frame[0] + frame[1]:
                offset = disp - frame[0]
            elif acc and ins.mem["base"] in regs and ins.mem["index"] is None and ins.mem["base"] != EBP:
                offset = regs[ins.mem["base"]] + ins.mem["disp"]
            if offset is not None and 0 <= offset < self.size:
                rec = {"function": start, "insn": ins, "offset": offset, "width": acc[1],
                       "access": acc[0], "path": path}
                if not builder:
                    context = read_context(self.mod, insns, index, consts)
                    if context:
                        rec["context"] = context
                if builder and acc[0] == "load" and last_id is not None:
                    rec["ids_nv_id"], rec["ids_nv_size_code"] = last_id, size_code
                    last_id, size_code = None, 0
                self.accesses.append(rec)
            # register and slot bookkeeping
            if op == 0x8D and ins.mem is not None:
                if frame and disp is not None and frame[0] <= disp < frame[0] + frame[1]:
                    regs[reg] = disp - frame[0]
                elif ins.mem["base"] in regs and ins.mem["index"] is None and ins.mem["base"] != EBP:
                    regs[reg] = regs[ins.mem["base"]] + ins.mem["disp"]
                else:
                    regs.pop(reg, None)
            elif op == 0x8B and ins.mod == 3:
                self._copy(regs, ins.reg, ins.rm)
            elif op == 0x89 and ins.mod == 3:
                self._copy(regs, ins.rm, ins.reg)
            elif op == 0x8B and disp is not None and disp in slots:
                regs[reg] = slots[disp]
            elif op == 0x89 and disp is not None:
                if reg in regs:
                    slots[disp] = regs[reg]
                else:
                    slots.pop(disp, None)
            elif op in REG_DEST:
                regs.pop(reg, None)
            elif disp is not None and acc and acc[0] in ("write", "modify"):
                slots.pop(disp, None)
            written = written_register(ins)
            if op in (0x81, 0x83) and ins.mod == 3 and ins.rm in regs and ins.reg in (0, 5):
                delta = _signed(ins.imm, ins.imm_size * 8)  # add/sub imm keeps a buffer pointer
                regs[ins.rm] += delta if ins.reg == 0 else -delta
            elif 0x40 <= op <= 0x4F and (op & 7) in regs:
                regs[op & 7] += 1 if op < 0x48 else -1
            elif op == 0x0FA2:
                for r in (0, 1, 2, 3):
                    regs.pop(r, None)
            elif written is not None and op not in (0x89, 0x8B, 0x8D) and op not in REG_DEST:
                regs.pop(written, None)
            if builder and 0xB8 <= op <= 0xBF and ins.imm <= 0xFFFF:
                last_id, size_code = ins.imm, 0
            elif builder and op == 0x80 and ins.reg == 1 and ins.mod == 3:
                size_code = ins.imm & 3
            # register constants (for describing compares)
            if 0xB8 <= op <= 0xBF:
                consts[op - 0xB8] = ins.imm
            elif 0x58 <= op <= 0x5F and last_push_imm is not None:
                consts[op - 0x58] = last_push_imm
            elif op in (0x31, 0x33) and ins.mod == 3 and (ins.reg & 7) == (ins.rm & 7):
                consts[ins.reg & 7] = 0
            elif written is not None:
                consts.pop(written, None)
            if op == 0xE8:
                for r in (0, 1, 2):
                    consts.pop(r, None)
            last_push_imm = ins.imm if op in (0x68, 0x6A) else None
            # pushes and calls
            if 0x50 <= op <= 0x57:
                pushes.append(regs.get(op - 0x50))
            elif op in (0x68, 0x6A):
                pushes.append(None)
            elif op == 0xFF and ins.reg == 6:
                pushes.append(slots.get(disp) if disp is not None else None)
            elif op == 0xE8:
                target = ins.target
                args = {8 + 4 * k: v for k, v in enumerate(reversed(pushes)) if v is not None}
                live = {r: v for r, v in regs.items() if r not in (ESP, EBP)}
                if (args or live) and target is not None and self.mod.in_code(target):
                    self.run(target, args, live, None, path)
                for r in (0, 1, 2):
                    regs.pop(r, None)
                pushes = []
            elif op == 0xFF and ins.reg == 2:
                if any(v is not None for v in pushes):
                    self.escapes.append({"insn": ins, "function": start, "path": path})
                for r in (0, 1, 2):
                    regs.pop(r, None)
                pushes = []
            elif op in (0x81, 0x83) and ins.mod == 3 and ins.rm == ESP:
                pushes = []

    @staticmethod
    def _copy(regs, dst, src):
        if src in regs:
            regs[dst] = regs[src]
        else:
            regs.pop(dst, None)

    def _va(self, off):
        va = self.mod.off_to_va(off)
        return f"{va:#x}" if va is not None else f"+{off:#x}"


def _push_imm_sites(mod, value):
    needle = b"\x68" + struct.pack("<I", value & 0xFFFFFFFF)
    pos = 0
    while True:
        hit = mod.data.find(needle, pos)
        if hit < 0:
            return
        if mod.in_code(hit):
            yield hit
        pos = hit + 1


def _ucs2_at(mod, va, limit=64):
    off = mod.va_to_off(va)
    if off is None:
        return None
    try:
        return bp.ucs2_z(mod.data, off, limit * 2)
    except (ImageError, UnicodeDecodeError, struct.error):
        return None


def getvariable_sites(mod, varstore):
    """IA32 GetVariable-shaped calls for one varstore: (function start, guid push insn, buffer disp, size)."""
    guid_bytes = uuid.UUID(varstore["guid"]).bytes_le
    sites, others = [], []
    pos = 0
    while True:
        hit = mod.data.find(guid_bytes, pos)
        if hit < 0:
            break
        pos = hit + 1
        va = mod.off_to_va(hit)
        if va is None:
            continue
        for site in _push_imm_sites(mod, va):
            start = function_start(mod, site)
            insns, _ = function_insns(mod, start) if start is not None else ([], None)
            index = next((i for i, ins in enumerate(insns) if ins.off == site), None)
            if index is None:
                others.append({"payload_offset": site, "reason": "enclosing function not decoded"})
                continue
            parsed = _getvariable_args(mod, insns, index, varstore)
            if parsed is None:
                others.append({"payload_offset": site, "reason": "GUID push is not a GetVariable argument"})
                continue
            sites.append({"function": start, "site": site, **parsed})
    return sites, others


def _getvariable_args(mod, insns, index, varstore):
    nxt = insns[index + 1] if index + 1 < len(insns) else None
    if nxt is None or nxt.op != 0x68 or _ucs2_at(mod, nxt.imm) != varstore["name"]:
        return None
    lea, movimm, pushed = {}, {}, []
    for ins in insns[:index]:
        disp = _ebp_disp(ins)
        if ins.op == 0x8D and disp is not None:
            lea[ins.reg] = disp
        elif ins.op in REG_DEST:
            lea.pop(ins.reg, None)
        if ins.op == 0xC7 and disp is not None and ins.reg == 0:
            movimm[disp] = ins.imm
        if 0x50 <= ins.op <= 0x57:
            pushed.append(("lea", lea.get(ins.op - 0x50)))
        elif ins.op in (0x68, 0x6A):
            pushed.append(("imm", ins.imm))
        elif ins.op == 0xE8 or (ins.op == 0xFF and ins.reg == 2):
            pushed = []
    if len(pushed) < 3 or pushed[-3][0] != "lea" or pushed[-3][1] is None:
        return None
    size_disp = pushed[-2][1] if pushed[-2][0] == "lea" else None
    declared = movimm.get(size_disp) if size_disp is not None else None
    return {"buffer_disp": pushed[-3][1], "declared_size": declared}


def find_builders(mod):
    """Payload offsets of functions that write the ``$INV`` IDS NV table signature."""
    needle = struct.pack("<I", INV_SIGNATURE)
    starts, pos = set(), 0
    while True:
        hit = mod.data.find(needle, pos)
        if hit < 0:
            return sorted(starts)
        pos = hit + 1
        # C7 /0 [reg], imm32 ending at the signature
        for back in (2, 3):
            ins = decode(mod.data, hit - back, mod.x64) if hit - back >= 0 else None
            if ins and ins.op == 0xC7 and ins.reg & 7 == 0 and ins.imm == INV_SIGNATURE \
                    and ins.off + ins.length == hit + 4 and mod.in_code(ins.off):
                start = function_start(mod, ins.off)
                if start is not None:
                    starts.add(start)


def reader_functions(mod, insns):
    """Function starts (by prologue) containing ``cmp dword [reg], '$INV'``."""
    out = set()
    for ins in insns:
        if ins.op == 0x81 and (ins.reg & 7) == 7 and ins.imm == INV_SIGNATURE and ins.mem is not None:
            start = function_start(mod, ins.off) if not mod.x64 else None
            out.add(start if start is not None else ins.off)
    return out


def x64_guid_references(mod, guid_text):
    guid_bytes = uuid.UUID(guid_text).bytes_le
    targets = set()
    pos = 0
    while True:
        hit = mod.data.find(guid_bytes, pos)
        if hit < 0:
            break
        pos = hit + 1
        va = mod.off_to_va(hit)
        if va is not None:
            targets.add(va)
    refs = []
    if not targets:
        return refs
    insns, _ = sweep(mod)
    for ins in insns:
        if ins.mem and ins.mem["base"] == "rip":
            va = mod.off_to_va(ins.off)
            if va is not None and va + ins.length + ins.mem["disp"] in targets:
                refs.append(ins.off)
    return refs


# --------------------------------------------------------------------------- module analysis
def analyze_module(mod, varstores):
    """Accesses to each named varstore in one module. ``varstores`` maps name to {guid, size}."""
    result = {"module": mod.name, "module_guid": mod.guid, "payload_kind": mod.kind, "arch": mod.arch,
              "payload_sha256": mod.sha256, "varstores": {}, "ids_nv_builders": [], "notes": []}
    for name, vs in varstores.items():
        guid_bytes = uuid.UUID(vs["guid"]).bytes_le
        if guid_bytes not in mod.data:
            continue
        entry = {"guid_references": mod.data.count(guid_bytes), "getvariable_sites": [],
                 "unclassified_references": [], "accesses": [], "escapes": [], "traced": False}
        result["varstores"][name] = entry
        if mod.x64:
            entry["rip_relative_references"] = [mod.off_to_va(o) for o in x64_guid_references(mod, vs["guid"])]
            entry["not_traced_reason"] = "x64 data-flow tracing not implemented"
            continue
        if mod.arch != "ia32":
            entry["not_traced_reason"] = f"unsupported machine {mod.arch}"
            continue
        sites, others = getvariable_sites(mod, {"name": name, **vs})
        entry["unclassified_references"] = others
        trace = Trace(mod, vs["size"])
        for s in sites:
            size = s["declared_size"] or vs["size"]
            entry["getvariable_sites"].append({"function_va": mod.off_to_va(s["function"]),
                                               "guid_push_va": mod.off_to_va(s["site"]),
                                               "buffer_frame_offset": s["buffer_disp"],
                                               "declared_size": s["declared_size"]})
            trace.run(s["function"], frame=(s["buffer_disp"], size))
        entry["traced"] = bool(sites)
        entry["accesses"].extend(trace.accesses)
        entry["escapes"].extend(trace.escapes)
        result["notes"].extend(trace.notes)
        if name == "AmdSetup" or vs.get("ids_nv"):
            for start in find_builders(mod):
                btrace = Trace(mod, vs["size"])
                btrace.run(start, slots={8: 0}, builder=True)
                tagged = [a for a in btrace.accesses if "ids_nv_id" in a]
                result["ids_nv_builders"].append({"function": start, "varstore": name, "entries": tagged})
                result["notes"].extend(btrace.notes)
    return result


# --------------------------------------------------------------------------- questions
def question_index(profile):
    """(varstore name, offset) -> question summaries from a bios_profile profile."""
    index = {}
    for menu in profile["setup_menus"]:
        stores = {v["id"]: v for v in menu["varstores"]}
        for form in menu["forms"]:
            for item in form["items"]:
                vs = stores.get(item.get("varstore_id"))
                if item.get("offset") is None or vs is None or not item.get("width"):
                    continue
                q = {"formset_guid": menu["formset"]["guid"], "formset_title": menu["formset"].get("title"),
                     "menu_module": menu["module"], "form_id": form["id"], "form_title": form.get("title"),
                     "question_id": item["question_id"], "prompt": item["prompt"], "kind": item["kind"],
                     "varstore": {"name": vs["name"], "guid": vs["guid"], "size": vs["size"]},
                     "offset": item["offset"], "width": item["width"],
                     "options": [{"value": o["value"], "text": o["text"]} for o in item.get("options", [])]}
                index.setdefault((vs["name"], item["offset"]), []).append(q)
    return index


def varstore_table(profile):
    out = {}
    for menu in profile["setup_menus"]:
        for v in menu["varstores"]:
            if v.get("name") and v["kind"] in ("buffer", "efi"):
                out[v["name"]] = {"guid": v["guid"], "size": v["size"]}
    return out


def _stored_value(profile, name, offset, width):
    current = (profile.get("nvram") or {}).get("current", {})
    var = next((v for k, v in current.items() if k.split(":", 1)[0] == name), None)
    if not var or var.get("data") is None:
        return None
    data = bytes.fromhex(var["data"])
    if offset + width > len(data):
        return None
    return int.from_bytes(data[offset:offset + width], "little")


# --------------------------------------------------------------------------- objdump cross-check
def te_as_pe(data):
    """Rebuild a minimal PE header in front of a TE body so a COFF disassembler can read it."""
    machine, count, subsystem, stripped, entry, code_base, image_base = struct.unpack_from("<HBBHIIQ", data, 2)
    sections = data[40:40 + 40 * count]
    opt = struct.pack("<HBBIIIIIIIIIHHHHHHIIIIHHIIIIII", 0x10B, 0, 0, 0, 0, 0, entry, code_base, 0,
                      image_base & 0xFFFFFFFF, 0x20, 0x20, 0, 0, 0, 0, 0, 0, 0, 0x100000, stripped, 0,
                      subsystem, 0, 0, 0, 0, 0, 0, 0)
    header = (b"MZ" + b"\0" * 58 + struct.pack("<I", 0x40) + b"PE\0\0"
              + struct.pack("<HHIIIHH", machine, count, 0, 0, 0, len(opt), 0x102) + opt + sections)
    if len(header) > stripped:
        raise ImageError("TE stripped header too small to rebuild")
    return header + b"\0" * (stripped - len(header)) + data[40:]


def objdump_version(objdump):
    out = subprocess.run([objdump, "--version"], capture_output=True, text=True, timeout=30, check=False)
    lines = [line.strip() for line in out.stdout.splitlines() if "version" in line.lower()]
    return lines[0] if lines else "unknown"


def objdump_check(objdump, mod, sites):
    """Map payload offset -> True when llvm-objdump decodes an instruction of the same length there."""
    if not sites:
        return {}
    body = te_as_pe(mod.data) if mod.kind == "te" else mod.data
    result = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "module.efi"
        path.write_bytes(body)
        for off, length in sorted(set(sites)):
            va = mod.off_to_va(off)
            proc = subprocess.run([objdump, "-d", f"--start-address={va:#x}", f"--stop-address={va + length:#x}",
                                   str(path)], capture_output=True, text=True, timeout=60, check=False)
            hexes = None
            for line in proc.stdout.splitlines():
                head = line.strip().split(":", 1)
                if len(head) == 2 and head[0].strip().lower() == f"{va:x}":
                    hexes = [t for t in head[1].split("\t")[0].split() if len(t) == 2]
                    break
            result[off] = hexes is not None and len(hexes) == length
    return result


# --------------------------------------------------------------------------- records
def _loc(mod, off):
    va = mod.off_to_va(off)
    return {"payload_offset": off, "virtual_address": va,
            "rva": va - mod.image_base if va is not None else None}


def _consumer(mod, acc, ids_reader=None):
    ins = acc["insn"]
    c = {"module": mod.name, "module_guid": mod.guid, "payload_kind": mod.kind, "arch": mod.arch,
         "payload_sha256": mod.sha256, "function_va": mod.off_to_va(acc["function"]),
         "instruction": {**_loc(mod, ins.off), "length": ins.length},
         "access": acc["access"], "variable_offset": acc["offset"], "width": acc["width"],
         "call_path": list(acc["path"]), "grade": "code_found"}
    if "ids_nv_id" in acc:
        c["ids_nv_id"] = acc["ids_nv_id"]
        c["role"] = "ids_nv_table_builder"
        c["assumption"] = "builder argument 0 is the AmdSetup buffer (seeded from the $INV signature)"
    else:
        c["role"] = "direct_read" if acc["access"] in ("load", "compare") else f"direct_{acc['access']}"
    if acc.get("context"):
        c["context"] = acc["context"]
    return c


def build(image, file_name, select=None, claims=None, objdump=None, include_writes=False):
    """Analyze one image. ``select``: list of (varstore, offset), "all", or None for every claimed question."""
    prof = bp.profile_bytes(image, file_name)
    questions = question_index(prof)
    stores = varstore_table(prof)
    wanted = {k: stores[k] for k in ("AmdSetup", "Setup") if k in stores}
    claims = claims or {"sources": [], "questions": []}
    modules = list(iter_module_images(image))
    analyses = [(m, analyze_module(m, wanted)) for m in modules]

    # IDS NV id map from builders, with IFR corroboration.
    builder_summary, id_by_offset = [], {}
    for mod, a in analyses:
        for b in a["ids_nv_builders"]:
            entries = b["entries"]
            matching = sum(1 for e in entries if any(q["width"] == e["width"]
                           for q in questions.get((b["varstore"], e["offset"]), [])))
            width_ok = sum(1 for e in entries if e["width"] == 1 << e["ids_nv_size_code"])
            builder_summary.append({"module": mod.name, "function_va": mod.off_to_va(b["function"]),
                                    "varstore": b["varstore"], "entries": len(entries),
                                    "entries_matching_ifr_question": matching,
                                    "entries_with_consistent_size_code": width_ok})
            for e in entries:
                id_by_offset.setdefault((b["varstore"], e["offset"]), set()).add(e["ids_nv_id"])

    # IDS NV readers and id references, only for the selected questions.
    selection = _selection(select, claims, questions)
    selected_ids = set()
    for key in selection:
        selected_ids |= id_by_offset.get(key, set())
    id_refs = _ids_references(modules, selected_ids) if selected_ids else {}

    records = []
    checks = []
    for key in selection:
        qs = questions.get(key)
        if not qs:
            continue
        q = qs[0]
        consumers = []
        for mod, a in analyses:
            entry = a["varstores"].get(key[0])
            accs = list(entry["accesses"]) if entry else []
            for b in a["ids_nv_builders"]:
                if b["varstore"] == key[0]:
                    accs.extend(b["entries"])
            for acc in accs:
                if not (acc["offset"] <= key[1] + q["width"] - 1 and key[1] <= acc["offset"] + acc["width"] - 1):
                    continue
                if acc["access"] == "write" and not include_writes:
                    continue
                c = _consumer(mod, acc)
                consumers.append(c)
                checks.append((mod, acc["insn"].off, acc["insn"].length, c))
        ids = sorted(id_by_offset.get(key, set()))
        for ident in ids:
            for mod, ins, reader, verified in id_refs.get(ident, []):
                c = {"module": mod.name, "module_guid": mod.guid, "payload_kind": mod.kind, "arch": mod.arch,
                     "payload_sha256": mod.sha256, "function_va": None,
                     "instruction": {**_loc(mod, ins.off), "length": ins.length},
                     "access": "ids_nv_lookup", "variable_offset": key[1], "width": q["width"],
                     "call_path": [], "ids_nv_id": ident, "role": "ids_nv_consumer",
                     "grade": "code_found" if verified else "hypothesis"}
                if reader is not None:
                    c["ids_nv_reader_va"] = mod.off_to_va(reader)
                consumers.append(c)
                checks.append((mod, ins.off, ins.length, c))
        tokens = {c["context"]["passed_to"]["arguments"][0] for c in consumers
                  if c.get("context", {}).get("passed_to", {}).get("pcd_ppi", {}).get("member", "").startswith("Set")
                  and isinstance(c["context"]["passed_to"]["arguments"][0], int)}
        for token, hits in sorted(pcd_token_consumers(modules, tokens).items()):
            for mod, ins, member in hits:
                if member.get("member", "").startswith("Set"):
                    continue  # other writers of the token are not consumers of this setting
                c = {"module": mod.name, "module_guid": mod.guid, "payload_kind": mod.kind, "arch": mod.arch,
                     "payload_sha256": mod.sha256, "function_va": None,
                     "instruction": {**_loc(mod, ins.off), "length": ins.length},
                     "access": "pcd_get", "variable_offset": key[1], "width": q["width"], "call_path": [],
                     "role": "pcd_consumer", "pcd_token": token, "pcd_call": member, "grade": "code_found",
                     "assumption": "EDK2 dynamic PCD token numbers are one space shared by the PEI and DXE "
                                   "PCD databases of a build"}
                consumers.append(c)
                checks.append((mod, ins.off, ins.length, c))
        x64_readers = sorted({m.name or m.guid for m, a in analyses
                              if m.x64 and key[0] in a["varstores"]})
        records.append(_record(prof, q, qs, key, consumers, ids, claims, x64_readers))

    method = {"decoder": "tools/setting_deps.py built-in IA32/x64 length decoder (standard library)",
              "dataflow": "flow-insensitive setup-buffer tracking from GetVariable sites and $INV builders; "
                          f"direct calls followed to depth {TRACE_DEPTH}",
              "cross_check": None}
    if objdump:
        method["cross_check"] = {"tool": "llvm-objdump", "version": objdump_version(objdump),
                                 "scope": "every reported instruction re-disassembled at its address"}
        by_mod = {}
        for mod, off, length, c in checks:
            by_mod.setdefault(id(mod), (mod, []))[1].append((off, length, c))
        for mod, items in by_mod.values():
            ok = objdump_check(objdump, mod, [(o, n) for o, n, _ in items])
            for off, _, c in items:
                c["instruction"]["objdump_agrees"] = ok.get(off, False)
    module_scan = []
    for mod, a in analyses:
        if not a["varstores"] and not a["ids_nv_builders"]:
            continue
        module_scan.append({
            "module": mod.name, "module_guid": mod.guid, "payload_kind": mod.kind, "arch": mod.arch,
            "payload_sha256": mod.sha256,
            "varstores": {n: {"guid_references": e["guid_references"],
                              "getvariable_sites": e["getvariable_sites"],
                              "unclassified_references": len(e["unclassified_references"]),
                              "accesses": len([x for x in e["accesses"] if x["access"] != "write"]),
                              "writes": len([x for x in e["accesses"] if x["access"] == "write"]),
                              "escapes": len(e["escapes"]), "traced": e["traced"],
                              **({"not_traced_reason": e["not_traced_reason"]} if "not_traced_reason" in e else {})}
                          for n, e in a["varstores"].items()},
            "ids_nv_builders": len(a["ids_nv_builders"]),
            "notes": sorted(set(a["notes"]))[:20]})
    return {
        "schema_version": SCHEMA_VERSION,
        "record_kind": "bc250_setting_dependencies",
        "tool": dict(TOOL),
        "profile_extractor": dict(bp.EXTRACTOR),
        "source": dict(prof["source"]),
        "evidence": {"origin": "derived_analysis", "verification": "unverified",
                     "availability": "not_assessed", "risk_level": "L0"},
        "method": method,
        "sources": claims.get("sources", []),
        "ids_nv_builders": builder_summary,
        "module_scan": module_scan,
        "records": records,
        "limitations": [
            "Static analysis of image files; no firmware executed, emulated or flashed.",
            "A code read shows a stored value is consumed, not what it does to hardware.",
            "x64 (DXE/SMM) modules are located by GUID reference only; their reads are not traced.",
            "Data flow is flow-insensitive and follows direct calls only; indirect calls and "
            "esp-relative frames are not followed, so missing consumers are not evidence of absence.",
        ],
    }


def _selection(select, claims, questions):
    if select == "all":
        return sorted(k for k in questions if k[0] in ("AmdSetup", "Setup"))
    if select is not None:
        return list(dict.fromkeys(select))
    out = []
    for c in claims.get("questions", []):
        key = (c["varstore"], c["offset"])
        if key in questions:
            out.append(key)
    return list(dict.fromkeys(out))


def _ids_references(modules, ids):
    """id -> [(module, insn, reader start or None, verified)] for push/mov of a selected id."""
    out = {}
    for mod in modules:
        if struct.pack("<I", INV_SIGNATURE) not in mod.data:
            continue
        insns, _ = sweep(mod)
        readers = reader_functions(mod, insns)
        if not readers:
            continue
        reader_offs = set(readers)
        builder_spans = []
        if not mod.x64:
            for start in find_builders(mod):
                body, _ = function_insns(mod, start)
                if body:
                    builder_spans.append((start, body[-1].off + body[-1].length))
        for i, ins in enumerate(insns):
            if ins.imm is None or ins.imm not in ids or ins.op not in (0x68, 0xB8, 0xB9, 0xBA, 0xBB, 0xBE, 0xBF):
                continue
            if any(a <= ins.off < b for a, b in builder_spans):
                continue  # the builder's own "mov edx, id" is not a lookup
            call = next((n for n in insns[i + 1:i + 9] if n.op == 0xE8), None)
            if call is None or call.target is None:
                continue
            reader, verified = _reaches_reader(mod, call.target, reader_offs)
            out.setdefault(ins.imm, []).append((mod, ins, reader, verified))
    return out


def _reaches_reader(mod, target, readers):
    if target in readers:
        return target, True
    if mod.x64:
        return None, False
    insns, _ = function_insns(mod, target)
    for ins in insns:
        if ins.op == 0x81 and (ins.reg & 7) == 7 and ins.imm == INV_SIGNATURE:
            return target, True
        if ins.op == 0xE8 and ins.target in readers:
            return ins.target, True
    return None, False


def _record(prof, q, qs, key, consumers, ids, claims, x64_readers=()):
    claim = next((c for c in claims.get("questions", []) if (c["varstore"], c["offset"]) == key), {})
    unknowns = list(claim.get("unknowns", []))
    if claim and claim.get("prompt") != q["prompt"]:
        unknowns.append(f"Claims entry names prompt {claim.get('prompt')!r}; this image has {q['prompt']!r} here.")
        claim = {"unknowns": claim.get("unknowns", []), "registry_edges": claim.get("registry_edges", [])}
    if not consumers:
        unknowns.append("No consuming instruction found by this method.")
    if x64_readers:
        unknowns.append("Not traced: x64 modules that reference this varstore's GUID ("
                        + ", ".join(x64_readers) + ").")
    effects = claim.get("claimed_effects", [])
    stored = _stored_value(prof, key[0], key[1], q["width"])
    comparisons = []
    for cmp_ in claim.get("offset_comparisons", []):
        agrees = cmp_["offset"] == key[1] and cmp_.get("width", q["width"]) == q["width"]
        row = {**cmp_, "decoded_offset": key[1], "decoded_width": q["width"], "agrees": agrees}
        if "reported_value" in cmp_:
            row["reported_value_equals_image_value"] = cmp_["reported_value"] == stored
        comparisons.append(row)
    effect_grade = _weakest([e["grade"] for e in effects]) if effects else "hypothesis"
    return {
        "question": {k: q[k] for k in ("formset_guid", "formset_title", "menu_module", "form_id", "form_title",
                                        "question_id", "prompt", "kind", "options")},
        "other_menu_locations": [{"form_id": o["form_id"], "question_id": o["question_id"]} for o in qs[1:]],
        "storage": {"varstore_name": key[0], "varstore_guid": q["varstore"]["guid"],
                    "varstore_size": q["varstore"]["size"], "offset": key[1], "width": q["width"],
                    "stored_value": stored,
                    "grade": "code_found", "method": "IFR question decode (tools/bios_profile.py)"},
        "ids_nv_ids": ids,
        "registry_edges": list(claim.get("registry_edges", [])),
        "consumers": consumers,
        "claimed_effects": effects,
        "offset_comparisons": comparisons,
        "effect_grade": effect_grade,
        "workbench": {"may_change_simulated_state": effect_grade == "measured",
                      "reason": "only a measured effect may drive simulated hardware state"},
        "unknowns": unknowns,
    }


def _weakest(grades):
    order = ["hypothesis", "source_claimed", "documented", "code_found", "measured"]
    return min(grades, key=order.index)


def parse_selector(text):
    name, _, offset = text.partition(":")
    if not name or not offset:
        raise argparse.ArgumentTypeError("selector must be VARSTORE:OFFSET")
    return name, int(offset, 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("image", type=Path)
    parser.add_argument("--claims", type=Path, help="curated claims file (research/firmware/setting-claims.json)")
    parser.add_argument("--question", type=parse_selector, action="append", metavar="VARSTORE:OFFSET",
                        help="question to trace; repeatable; default: every question in --claims")
    parser.add_argument("--all", action="store_true", help="trace every AmdSetup and Setup question")
    parser.add_argument("--objdump", help="llvm-objdump executable for an independent cross-check")
    parser.add_argument("--include-writes", action="store_true", help="also report writes to the variable")
    parser.add_argument("--output", type=Path, help="new file to create (never overwritten)")
    args = parser.parse_args(argv)
    claims = json.loads(args.claims.read_text(encoding="utf-8")) if args.claims else None
    objdump = shutil.which(args.objdump) if args.objdump else None
    if args.objdump and objdump is None:
        parser.error(f"{args.objdump} not found")
    try:
        select = "all" if args.all else args.question
        result = build(args.image.read_bytes(), args.image.name, select, claims, objdump,
                       args.include_writes)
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
