"""Read-only recovery of the Super I/O initialization a BC-250 BIOS image applies.

Pulls the NCT6686D-related modules (PEIMs and DXE/SMM drivers) out of an image
with tools/bios_profile.py, then statically disassembles their x86 code with a
standard-library decoder in this file (instruction lengths for IA-32 and x64
plus constant tracking for the few instructions that build port numbers and
values). It records:

- Super I/O configuration writes through an index/data port pair (0x2E/0x2F or
  0x4E/0x4F): key sequences, logical-device selects and register writes;
- writes to the hardware-monitor / embedded-controller window the BIOS maps
  (page/index/data at the LDN 0x0B base), directly or through helper functions;
- AMI-style Super I/O init tables ({u16 port, u8 and-mask, u8 or-mask}) that
  code walks, and fan-curve channel tables that select presets from the Setup
  variable;
- stores to PCI ECAM addresses (the FCH LPC bridge decode registers);
- per channel and selectable curve, the writes the curve-writer function would
  make, found by tracking it again with that channel's number and curve address
  as inputs (abstract interpretation of the code, not execution).

Output: JSON (schemas/sio-init.schema.json). Each record carries an evidence
grade: ``code_found`` when every value was read from an instruction immediate
or from a table the code was seen to walk, ``inferred`` when a field's meaning
or value depends on an interpretation (initialized data that may change at
runtime, a helper's argument order, a table layout read from the code).

It never executes or emulates firmware, writes an image, or touches hardware
(no port I/O, SMBus, LPC or Super I/O access). A recovered write shows what the
code would program; it does not show that a board honors it, that the values
are safe operating limits, or what the Super I/O's own program (in its separate
SPI flash) does with them.
"""
import argparse
import itertools
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bios_profile as bp  # noqa: E402

SCHEMA_VERSION = "0.2"
EXTRACTOR = {"tool": "tools/sio_init.py", "version": "0.2",
             "disassembler": "stdlib x86 length decoder and constant tracker in tools/sio_init.py"}
TARGET_MODULES = ("NCT6686DPeiInit", "FanTuningPei", "FanTuningDxe", "SioDxeInit", "GenericSio",
                  "SioDynamicSetup", "SmmGenericSio")
CONFIG_PAIRS = ((0x2E, 0x2F), (0x4E, 0x4F))
ENTER_KEYS = (0x87, 0x01, 0x55, 0xA0, 0xAA)  # 0x87 0x87 is the Nuvoton key; others for other vendors
EXIT_KEY = 0xAA
ECAM_BASE, ECAM_SIZE = 0xE0000000, 0x10000000  # PCIe ECAM window the P3.00 code addresses
HWM_LDN = 0x0B  # NCT6683/6686 hardware monitor / EC logical device (Linux nct6683 driver)
EC_FRAME = 0xFF  # value written to the EC page register to close an access (Linux nct6683 driver)
MACHINES = {0x14C: 32, 0x8664: 64}
# Read from the P3.00 FanTuningPei code: selector byte 1..4 picks preset 0..3 of a table, any
# other value uses the custom curve stored after the selector; mode byte 0 or 2 picks the first
# preset table, 1 the second, anything else leaves the channel unprogrammed.
FAN_SELECTOR_PRESET = {1: 0, 2: 1, 3: 2, 4: 3}
FAN_MODE_TABLE = {0: 0, 2: 0, 1: 1}

R = {n: i for i, n in enumerate(("ax", "cx", "dx", "bx", "sp", "bp", "si", "di"))}
VOLATILE = {32: (0, 1, 2), 64: (0, 1, 2, 8, 9, 10, 11)}
ARG_REGS64 = (1, 2, 8, 9)


class Sym(tuple):
    """A value known only symbolically: ('arg', k) or ('mem', va)."""

    def __new__(cls, kind, ref, addend=0):
        return tuple.__new__(cls, (kind, ref, addend))

    def plus(self, k):
        return Sym(self[0], self[1], self[2] + k)

    def text(self):
        base = f"arg{self[1]}" if self[0] == "arg" else f"mem[{self[1]:#x}]"
        return base + (f"{self[2]:+#x}" if self[2] else "")


# ------------------------------------------------------------------ executable images
def load_image(payload, kind):
    """Map a PE32/PE32+ or TE payload: sections, image base, entry and machine."""
    if kind == "te" or payload[:2] == b"VZ":
        _, mach, ns, _, stripped, entry, _, base = struct.unpack_from("<HHBBHIIQ", payload, 0)
        delta = stripped - 40
        sections = []
        for i in range(ns):
            o = 40 + 40 * i
            vsize, va, rsize, raw = struct.unpack_from("<IIII", payload, o + 8)
            sections.append({"name": payload[o:o + 8].rstrip(b"\0").decode("ascii", "replace"),
                             "va": va, "size": max(vsize, rsize), "raw": raw - delta,
                             "exec": bool(struct.unpack_from("<I", payload, o + 36)[0] & 0x20000000)})
        return {"format": "te", "bits": MACHINES.get(mach), "base": base, "entry": entry,
                "sections": sections, "data": payload}
    if payload[:2] != b"MZ":
        raise bp.ImageError("not a PE or TE image")
    pe = struct.unpack_from("<I", payload, 0x3C)[0]
    if payload[pe:pe + 4] != b"PE\0\0":
        raise bp.ImageError("bad PE signature")
    mach, ns = struct.unpack_from("<HH", payload, pe + 4)
    opt_size = struct.unpack_from("<H", payload, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", payload, opt)[0]
    entry = struct.unpack_from("<I", payload, opt + 16)[0]
    base = struct.unpack_from("<Q" if magic == 0x20B else "<I", payload, opt + (24 if magic == 0x20B else 28))[0]
    sections = []
    for i in range(ns):
        o = opt + opt_size + 40 * i
        vsize, va, rsize, raw = struct.unpack_from("<IIII", payload, o + 8)
        sections.append({"name": payload[o:o + 8].rstrip(b"\0").decode("ascii", "replace"),
                         "va": va, "size": max(vsize, rsize), "raw": raw,
                         "exec": bool(struct.unpack_from("<I", payload, o + 36)[0] & 0x20000000)})
    return {"format": "pe", "bits": MACHINES.get(mach), "base": base, "entry": entry,
            "sections": sections, "data": payload}


def file_offset(img, va):
    """Payload file offset of a virtual address (absolute), or None."""
    rva = va - img["base"]
    for s in img["sections"]:
        if s["va"] <= rva < s["va"] + s["size"]:
            off = s["raw"] + rva - s["va"]
            return off if 0 <= off < len(img["data"]) else None
    return None


def read(img, va, n):
    off = file_offset(img, va)
    if off is None or off + n > len(img["data"]):
        return None
    return img["data"][off:off + n]


# ------------------------------------------------------------------ instruction lengths
# One-byte opcode map: 'm' = ModRM, 'b' = imm8, 'w' = imm16, 'z' = imm16/32, 'v' = imm16/32/64.
_ONE = {}
for _base in range(0x00, 0x40, 8):
    for _k, _f in enumerate(("m", "m", "m", "m", "b", "z", "", "")):
        _ONE[_base + _k] = _f
_ONE.update({o: "" for o in range(0x40, 0x62)})
_ONE.update({0x62: "m", 0x63: "m", 0x68: "z", 0x69: "mz", 0x6A: "b", 0x6B: "mb"})
_ONE.update({o: "" for o in range(0x6C, 0x70)})
_ONE.update({o: "b" for o in range(0x70, 0x80)})
_ONE.update({0x80: "mb", 0x81: "mz", 0x82: "mb", 0x83: "mb"})
_ONE.update({o: "m" for o in range(0x84, 0x90)})
_ONE.update({o: "" for o in range(0x90, 0xA0)})
_ONE.update({0x9A: "zw", 0xA0: "a", 0xA1: "a", 0xA2: "a", 0xA3: "a", 0xA8: "b", 0xA9: "z"})
_ONE.update({o: "" for o in (0xA4, 0xA5, 0xA6, 0xA7, 0xAA, 0xAB, 0xAC, 0xAD, 0xAE, 0xAF)})
_ONE.update({o: "b" for o in range(0xB0, 0xB8)})
_ONE.update({o: "v" for o in range(0xB8, 0xC0)})
_ONE.update({0xC0: "mb", 0xC1: "mb", 0xC2: "w", 0xC3: "", 0xC4: "m", 0xC5: "m", 0xC6: "mb",
             0xC7: "mz", 0xC8: "wb", 0xC9: "", 0xCA: "w", 0xCB: "", 0xCC: "", 0xCD: "b",
             0xCE: "", 0xCF: "", 0xD0: "m", 0xD1: "m", 0xD2: "m", 0xD3: "m", 0xD4: "b",
             0xD5: "b", 0xD6: "", 0xD7: ""})
_ONE.update({o: "m" for o in range(0xD8, 0xE0)})
_ONE.update({o: "b" for o in range(0xE0, 0xE8)})
_ONE.update({0xE8: "z", 0xE9: "z", 0xEA: "zw", 0xEB: "b", 0xEC: "", 0xED: "", 0xEE: "", 0xEF: "",
             0xF1: "", 0xF4: "", 0xF5: "", 0xF6: "m", 0xF7: "m", 0xF8: "", 0xF9: "", 0xFA: "",
             0xFB: "", 0xFC: "", 0xFD: "", 0xFE: "m", 0xFF: "m"})
_TWO_NONE = {0x05, 0x06, 0x07, 0x08, 0x09, 0x0B, 0x0E, 0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x37,
             0x77, 0xA0, 0xA1, 0xA2, 0xA8, 0xA9, 0xAA} | set(range(0xC8, 0xD0))
_TWO_IMM8 = {0x70, 0x71, 0x72, 0x73, 0xA4, 0xAC, 0xBA, 0xC2, 0xC4, 0xC5, 0xC6}
PREFIXES = {0x66, 0x67, 0xF0, 0xF2, 0xF3, 0x2E, 0x36, 0x3E, 0x26, 0x64, 0x65}


class Insn:
    __slots__ = ("va", "length", "op", "two", "modrm", "imm", "disp", "rex", "opsize", "sib",
                 "rel_target", "raw")


def _modrm_len(code, p, addr16):
    modrm = code[p]
    mod, rm = modrm >> 6, modrm & 7
    if mod == 3:
        return 1, None, 0
    if addr16:
        if mod == 0 and rm == 6:
            return 3, None, struct.unpack_from("<h", code, p + 1)[0]
        n = {0: 0, 1: 1, 2: 2}[mod]
        disp = 0 if n == 0 else (struct.unpack_from("<b" if n == 1 else "<h", code, p + 1)[0])
        return 1 + n, None, disp
    length, sib = 1, None
    if rm == 4:
        sib = code[p + 1]
        length = 2
        if mod == 0 and (sib & 7) == 5:
            return length + 4, sib, struct.unpack_from("<i", code, p + length)[0]
    if mod == 0 and rm == 5:
        return length + 4, sib, struct.unpack_from("<i", code, p + length)[0]
    if mod == 1:
        return length + 1, sib, struct.unpack_from("<b", code, p + length)[0]
    if mod == 2:
        return length + 4, sib, struct.unpack_from("<i", code, p + length)[0]
    return length, sib, 0


def decode(code, pos, va, bits):
    """Decode one instruction's length and operands; None if it cannot be decoded."""
    p, opsize, addr16, rex = pos, False, False, 0
    try:
        while code[p] in PREFIXES:
            opsize |= code[p] == 0x66
            addr16 |= code[p] == 0x67 and bits == 32
            p += 1
        if bits == 64 and 0x40 <= code[p] <= 0x4F:
            rex = code[p]
            p += 1
        op, two, flags = code[p], False, None
        p += 1
        if op == 0x0F:
            two, op = True, code[p]
            p += 1
            if op == 0x38:
                flags, p = "m", p + 1
            elif op == 0x3A:
                flags, p = "mb", p + 1
            elif 0x80 <= op <= 0x8F:
                flags = "z"
            elif op in _TWO_NONE:
                flags = ""
            elif op in _TWO_IMM8:
                flags = "mb"
            else:
                flags = "m"
        elif op in (0xC4, 0xC5) and (bits == 64 or code[p] >= 0xC0):
            vex_len = 3 if op == 0xC5 else 4  # VEX prefix bytes plus the opcode byte
            mmmmm = code[p] & 0x1F if op == 0xC4 else 1
            vex_op = code[p + vex_len - 2]
            p += vex_len - 1
            flags = "mb" if mmmmm == 3 else ("" if mmmmm == 1 and vex_op == 0x77 else "m")
            two, op = True, vex_op
        else:
            flags = _ONE.get(op)
            if flags is None:
                return None
        insn = Insn()
        insn.va, insn.op, insn.two, insn.rex, insn.opsize = va, op, two, rex, opsize
        insn.modrm = insn.sib = insn.imm = insn.rel_target = None
        insn.disp = 0
        if "m" in flags:
            insn.modrm = code[p]
            n, insn.sib, insn.disp = _modrm_len(code, p, addr16)
            p += n
            if not two and op in (0xF6, 0xF7) and (insn.modrm >> 3) & 7 in (0, 1):
                flags += "b" if op == 0xF6 else "z"
        for f in flags.replace("m", ""):
            if f == "b":
                size = 1
            elif f == "w":
                size = 2
            elif f == "z":
                size = 2 if opsize else 4
            elif f == "v":
                size = 8 if rex & 8 else (2 if opsize else 4)
            else:  # 'a': memory offset
                size = 8 if bits == 64 else (2 if addr16 else 4)
            fmt = {1: "<b", 2: "<h", 4: "<i", 8: "<q"}[size]
            value = struct.unpack_from(fmt, code, p)[0]
            insn.imm = value if insn.imm is None else insn.imm
            p += size
        insn.length = p - pos
        insn.raw = code[pos:p]
        if not two and op in (0xE8, 0xE9, 0xEB) or not two and 0x70 <= op <= 0x7F or two and 0x80 <= op <= 0x8F:
            insn.rel_target = va + insn.length + insn.imm
        return insn
    except (IndexError, struct.error):
        return None


def sweep(code, va0, bits):
    """Linear sweep; undecodable bytes are skipped one at a time and counted."""
    out, pos, errors = [], 0, 0
    while pos < len(code):
        insn = decode(code, pos, va0 + pos, bits)
        if insn is None:
            pos, errors = pos + 1, errors + 1
            continue
        out.append(insn)
        pos += insn.length
    return out, errors


# ------------------------------------------------------------------ constant tracking
def _reg(insn, field):
    """Register number from a ModRM field ('reg' or 'rm') including REX extension."""
    if field == "reg":
        return ((insn.modrm >> 3) & 7) | (8 if insn.rex & 4 else 0)
    return (insn.modrm & 7) | (8 if insn.rex & 1 else 0)


def _mask(width):
    return (1 << width) - 1


class State:
    def __init__(self, bits, entry=False):
        self.bits = bits
        self.regs = {}            # reg -> (value int|Sym, known_width)
        self.stack = []           # pushed values, top last
        self.depth = 0 if entry else None   # bytes pushed since function entry
        self.frame = None         # depth at which ebp/rbp was set to esp
        self.memory = None        # context runs: callable(addr, size) -> int | None
        self.clobbers = {}        # leaf callee va -> registers it may change
        if entry and bits == 64:
            for k, r in enumerate(ARG_REGS64):
                self.regs[r] = (Sym("arg", k), 64)

    def get(self, r, width):
        v = self.regs.get(r)
        if v is None or v[1] < width:
            return None
        val = v[0]
        if isinstance(val, Sym):
            return val
        return val & _mask(width)

    def set(self, r, val, width, full=False):
        if val is None:
            self.regs.pop(r, None)
            return
        if isinstance(val, Sym):
            self.regs[r] = (val, 64 if full else width)
            return
        if full or width >= 32:
            self.regs[r] = (val & _mask(64 if width == 64 else 32), 64)
            return
        old = self.regs.get(r)
        if old and not isinstance(old[0], Sym) and old[1] >= width:
            self.regs[r] = ((old[0] & ~_mask(width)) | (val & _mask(width)), old[1])
        else:
            self.regs[r] = (val & _mask(width), width)

    def clobber(self, regs):
        for r in regs:
            self.regs.pop(r, None)

    def copy(self):
        other = State(self.bits)
        other.regs, other.stack = dict(self.regs), list(self.stack)
        other.depth, other.frame, other.memory = self.depth, self.frame, self.memory
        other.clobbers = self.clobbers
        return other

    def unknown(self):
        """An empty state that keeps this run's memory view and callee clobber sets."""
        other = State(self.bits)
        other.memory, other.clobbers = self.memory, self.clobbers
        return other

    def push(self, val):
        self.stack.append(val)
        if self.depth is not None:
            self.depth += self.bits // 8

    def pop(self):
        if self.depth is not None:
            self.depth -= self.bits // 8
        return self.stack.pop() if self.stack else None


def meet(a, b):
    """State at a join: keep only what every incoming path agrees on."""
    if a is None:
        return b.copy()
    out = a.unknown()
    out.regs = {k: v for k, v in a.regs.items() if b.regs.get(k) == v}
    if a.depth is not None and a.depth == b.depth and len(a.stack) == len(b.stack):
        out.depth = a.depth
        out.stack = [x if x == y else None for x, y in zip(a.stack, b.stack)]
        out.frame = a.frame if a.frame == b.frame else None
    return out


def _arg_reg(state, r):
    """An x64 register argument; helpers here take byte-wide values, so a known low byte counts."""
    for width in (64, 32, 16, 8):
        v = state.get(r, width)
        if v is not None:
            return v
    return None


def _stack_arg(state, base, disp):
    """Argument index for [esp+disp]/[ebp+disp] in a 32-bit cdecl frame, else None."""
    if state.bits != 32 or state.depth is None:
        return None
    if base == R["sp"]:
        off = disp - state.depth - 4
    elif base == R["bp"] and state.frame is not None:
        off = disp - state.frame - 4
    else:
        return None
    return off // 4 if off >= 0 and off % 4 == 0 else None


def _mem_source(state, insn, img, size=1):
    """Value of a memory operand: a stack argument, initialized data, or (in a
    context run) the bytes the run's memory view supplies for a known address."""
    mod, rm = insn.modrm >> 6, insn.modrm & 7
    if state.bits == 64 and mod == 0 and rm == 5:
        return Sym("mem", insn.va + insn.length + insn.disp)
    if state.bits == 32 and mod == 0 and rm == 5:
        return Sym("mem", insn.disp & 0xFFFFFFFF)
    base = _reg(insn, "rm") if rm != 4 else ((insn.sib & 7) | (8 if insn.rex & 1 else 0))
    if rm == 4 and ((insn.sib >> 3) & 7) != 4:
        return None  # indexed
    arg = _stack_arg(state, base, insn.disp)
    if arg is not None:
        return Sym("arg", arg)
    if state.memory is not None and base != R["sp"]:
        addr = state.get(base, 64)
        if isinstance(addr, int):
            return state.memory((addr + insn.disp) & _mask(64), size)
    if state.bits == 64 and base == R["sp"] and state.depth is not None:
        off = insn.disp - state.depth - 8
        if off >= 0x20 and off % 8 == 0:
            return Sym("arg", off // 8)
    return None


def _alu(op_kind, a, b, width):
    if isinstance(a, Sym):
        if op_kind == "add" and isinstance(b, int):
            return a.plus(b)
        if op_kind == "sub" and isinstance(b, int):
            return a.plus(-b)
        return None
    if a is None or b is None or isinstance(b, Sym):
        return None
    m = _mask(width)
    return {"add": (a + b) & m, "sub": (a - b) & m, "or": (a | b) & m, "and": (a & b) & m,
            "xor": (a ^ b) & m}.get(op_kind)


GROUP1 = {0: "add", 1: "or", 4: "and", 5: "sub", 6: "xor"}
ACC_OPS = {0x04: "add", 0x0C: "or", 0x24: "and", 0x2C: "sub", 0x34: "xor"}
REG_ALU = {o + d: k for o, k in ((0x00, "add"), (0x08, "or"), (0x20, "and"), (0x28, "sub"), (0x30, "xor"))
           for d in range(4)}
NOP_OPS = set(range(0x38, 0x3E)) | {0x84, 0x85, 0xA8, 0xA9, 0x90, 0xCC, 0xFA, 0xFB, 0xFC, 0xFD, 0xF8, 0xF9}


def step(state, insn, img, events):
    """Advance the tracked state over one instruction; append port and call events."""
    op, w32 = insn.op, 16 if insn.opsize else 32
    wfull = 64 if insn.rex & 8 else w32
    if insn.two:
        if op in (0xB6, 0xB7) and insn.modrm is not None:
            src_w = 8 if op == 0xB6 else 16
            dst = _reg(insn, "reg")
            if insn.modrm >> 6 == 3:
                src = _reg(insn, "rm")
                if src_w == 8 and state.bits == 32 and src >= 4:
                    state.set(dst, None, 32)
                else:
                    v = state.get(src, src_w)
                    state.set(dst, v, 32, full=True)
            else:
                state.set(dst, _mem_source(state, insn, img, src_w // 8), 32, full=True)
            return
        if 0x80 <= op <= 0x8F:
            return
        if op in (0xA2, 0x31, 0x32):  # cpuid, rdtsc, rdmsr
            state.clobber((0, 1, 2, 3))
            return
        if op == 0x30:  # wrmsr
            return
        _clobber_dest(state, insn)
        return
    if 0xB0 <= op <= 0xB7:
        r = (op & 7) | (8 if insn.rex & 1 else 0)
        if state.bits == 32 and r >= 4 or (state.bits == 64 and not insn.rex and 4 <= r <= 7):
            state.set(r - 4 if r < 8 else r, None, 32)  # ah..bh: forget the whole register
        else:
            state.set(r, insn.imm & 0xFF, 8)
        return
    if 0xB8 <= op <= 0xBF:
        r = (op & 7) | (8 if insn.rex & 1 else 0)
        width = 64 if insn.rex & 8 else w32
        state.set(r, insn.imm, width, full=width != 16)
        return
    if op in (0x6A, 0x68):
        state.push(insn.imm & _mask(state.bits))
        return
    if 0x50 <= op <= 0x57:
        r = (op & 7) | (8 if insn.rex & 1 else 0)
        state.push(state.get(r, state.bits))
        return
    if 0x58 <= op <= 0x5F:
        r = (op & 7) | (8 if insn.rex & 1 else 0)
        v = state.pop()
        if r == R["sp"]:
            state.depth = None
        state.set(r, v, state.bits, full=True)
        return
    if op == 0xFF and (insn.modrm >> 3) & 7 == 6:  # push r/m
        src = _mem_source(state, insn, img) if insn.modrm >> 6 != 3 else state.get(_reg(insn, "rm"), state.bits)
        state.push(src)
        return
    if op == 0x8F:  # pop r/m
        state.pop()
        return
    if op in (0x88, 0x89, 0x8A, 0x8B):
        width = 8 if op in (0x88, 0x8A) else wfull
        if insn.modrm >> 6 != 3:
            if op in (0x8A, 0x8B):
                state.set(_reg(insn, "reg"), _mem_source(state, insn, img, width // 8), width, full=width >= 32)
            elif insn.modrm >> 6 == 0 and insn.modrm & 7 == 5 and state.bits == 32:
                events.append({"kind": "store", "va": insn.va, "addr": insn.disp & 0xFFFFFFFF,
                               "value": state.get(_reg(insn, "reg"), width), "width": width})
            return  # stores do not change registers
        src, dst = (_reg(insn, "reg"), _reg(insn, "rm")) if op in (0x88, 0x89) else (_reg(insn, "rm"), _reg(insn, "reg"))
        if width == 8 and (state.bits == 32 or not insn.rex) and (src >= 4 and src < 8 or dst >= 4 and dst < 8):
            state.set(dst if dst < 4 or dst >= 8 else dst - 4, None, 32)
            return
        if dst == R["sp"] and width >= 32:
            state.depth = None
            return
        if src == R["sp"] and dst == R["bp"] and width >= 32:
            state.frame = state.depth
        state.set(dst, state.get(src, width), width, full=width >= 32)
        return
    if op in (0x30, 0x31, 0x32, 0x33) and insn.modrm >> 6 == 3 and _reg(insn, "reg") == _reg(insn, "rm"):
        width = 8 if op in (0x30, 0x32) else wfull
        state.set(_reg(insn, "reg"), 0, width, full=width >= 32)
        return
    if op in REG_ALU and insn.modrm >> 6 == 3:
        width = 8 if op & 1 == 0 else wfull
        a, b = (_reg(insn, "rm"), _reg(insn, "reg")) if op & 2 == 0 else (_reg(insn, "reg"), _reg(insn, "rm"))
        if width == 8 and (state.bits == 32 or not insn.rex) and (4 <= a < 8 or 4 <= b < 8):
            state.set(a - 4 if 4 <= a < 8 else a, None, 32)
            return
        state.set(a, _alu(REG_ALU[op], state.get(a, width), state.get(b, width), width), width,
                  full=width >= 32)
        return
    if op in ACC_OPS:
        state.set(0, _alu(ACC_OPS[op], state.get(0, 8), insn.imm & 0xFF, 8), 8)
        return
    if op in (0x80, 0x81, 0x83) and insn.modrm >> 6 == 3:
        kind = GROUP1.get((insn.modrm >> 3) & 7)
        r = _reg(insn, "rm")
        width = 8 if op == 0x80 else wfull
        if (insn.modrm >> 3) & 7 == 7:
            return  # cmp
        if r == R["sp"] and width >= 32:
            if state.depth is not None and kind in ("add", "sub"):
                delta = insn.imm if kind == "add" else -insn.imm
                state.depth -= delta
                for _ in range(max(0, delta // (state.bits // 8))):
                    if state.stack:
                        state.stack.pop()
                if delta < 0:
                    state.stack.extend([None] * (-delta // (state.bits // 8)))
            else:
                state.depth = None
            return
        if width == 8 and state.bits == 32 and r >= 4:
            state.set(r - 4, None, 32)
            return
        imm = insn.imm & _mask(width)
        state.set(r, _alu(kind, state.get(r, width), imm, width) if kind else None, width, full=width >= 32)
        return
    if op == 0x8D and insn.modrm >> 6 != 3:  # lea
        dst, rm = _reg(insn, "reg"), insn.modrm & 7
        val = None
        if rm != 4 and not (insn.modrm >> 6 == 0 and rm == 5):
            base = state.get(_reg(insn, "rm"), 32)
            val = _alu("add", base, insn.disp, 64) if base is not None else None
            known = state.regs.get(_reg(insn, "rm"))
            if val is None and known and isinstance(known[0], int) and known[1] < 32:
                # Only the low bits of the base are known: so are the result's.
                state.set(dst, (known[0] + insn.disp) & _mask(known[1]), known[1])
                return
        elif rm == 4:
            sib = insn.sib
            idx = ((sib >> 3) & 7) | (8 if insn.rex & 2 else 0)
            base_r = (sib & 7) | (8 if insn.rex & 1 else 0)
            no_base = insn.modrm >> 6 == 0 and sib & 7 == 5
            base = 0 if no_base else state.get(base_r, 32)
            index = 0 if idx == 4 else state.get(idx, 32)
            if isinstance(base, int) and isinstance(index, int):
                val = (base + (index << (sib >> 6)) + insn.disp) & _mask(32 if not insn.rex & 8 else 64)
        state.set(dst, val, wfull, full=True)
        return
    if state.bits == 32 and 0x40 <= op <= 0x4F:
        r = op & 7
        state.set(r, _alu("add" if op < 0x48 else "sub", state.get(r, w32), 1, w32), w32, full=True)
        return
    if op in (0xFE, 0xFF) and insn.modrm >> 6 == 3 and (insn.modrm >> 3) & 7 in (0, 1):
        r, width = _reg(insn, "rm"), 8 if op == 0xFE else wfull
        kind = "add" if (insn.modrm >> 3) & 7 == 0 else "sub"
        state.set(r, _alu(kind, state.get(r, width), 1, width), width, full=width >= 32)
        return
    if op in (0xEE, 0xEF, 0xE6, 0xE7):
        port = state.get(2, 16) if op in (0xEE, 0xEF) else insn.imm & 0xFF
        width = 8 if op in (0xEE, 0xE6) else (16 if insn.opsize else 32)
        events.append({"kind": "out", "va": insn.va, "port": port, "value": state.get(0, width), "width": width})
        return
    if op in (0xEC, 0xED, 0xE4, 0xE5):
        port = state.get(2, 16) if op in (0xEC, 0xED) else insn.imm & 0xFF
        events.append({"kind": "in", "va": insn.va, "port": port})
        state.set(0, None, 32)
        return
    if op == 0xE8:
        args = [state.stack[-1 - k] if k < len(state.stack) else None for k in range(6)] \
            if state.bits == 32 else [_arg_reg(state, r) for r in ARG_REGS64]
        events.append({"kind": "call", "va": insn.va, "target": insn.rel_target, "args": args})
        state.clobber(state.clobbers.get(insn.rel_target, VOLATILE[state.bits]))
        return
    if op == 0xFF and (insn.modrm >> 3) & 7 in (2, 3):
        state.clobber(VOLATILE[state.bits])
        return
    if op in NOP_OPS or 0x70 <= op <= 0x7F or op in (0xE9, 0xEB, 0xC3, 0xC2, 0xC9):
        if op == 0xC9:
            state.depth = state.frame
            state.frame = None
        return
    if op in (0xC6, 0xC7) and insn.modrm >> 6 != 3:
        return  # store immediate
    if op in (0xA2, 0xA3):  # mov [moffs], al/eax
        width = 8 if op == 0xA2 else wfull
        events.append({"kind": "store", "va": insn.va, "addr": insn.imm & _mask(state.bits),
                       "value": state.get(0, width), "width": width})
        return
    if op == 0x98:
        state.clobber((0,))
        return
    if op == 0x99:  # cdq/cqo
        width = 64 if insn.rex & 8 else 32
        eax = state.get(0, width)
        state.set(2, None if not isinstance(eax, int) else (_mask(width) if eax >> (width - 1) else 0),
                  width, full=True)
        return
    if _arith(state, insn, w32, wfull):
        return
    _clobber_dest(state, insn)


def _signed_of(v, width):
    return v - (1 << width) if v >> (width - 1) else v


def _arith(state, insn, w32, wfull):
    """Multiply, divide, shift, not and neg on register operands with known values."""
    op = insn.op
    if insn.two or insn.modrm is None or insn.modrm >> 6 != 3:
        return False
    sub, rm = (insn.modrm >> 3) & 7, _reg(insn, "rm")
    if op in (0x69, 0x6B):
        src = state.get(rm, wfull)
        val = (src * insn.imm) & _mask(wfull) if isinstance(src, int) else None
        state.set(_reg(insn, "reg"), val, wfull, full=wfull >= 32)
        return True
    if op in (0xF6, 0xF7) and sub >= 2:
        width = 8 if op == 0xF6 else wfull
        if width == 8 and state.bits == 32 and rm >= 4:
            return False
        src = state.get(rm, width)
        if sub in (2, 3):
            val = None if not isinstance(src, int) else ((~src if sub == 2 else -src) & _mask(width))
            state.set(rm, val, width, full=width >= 32)
            return True
        acc = state.get(0, width)
        if width == 8:
            if sub in (4, 5) and isinstance(acc, int) and isinstance(src, int):
                prod = acc * src if sub == 4 else _signed_of(acc, 8) * _signed_of(src, 8)
                state.set(0, prod & 0xFFFF, 16)
            else:
                state.set(0, None, 32)
            return True
        hi = state.get(2, width)
        if sub in (4, 5):
            if isinstance(acc, int) and isinstance(src, int):
                prod = acc * src if sub == 4 else _signed_of(acc, width) * _signed_of(src, width)
                prod &= _mask(2 * width)
                state.set(0, prod & _mask(width), width, full=True)
                state.set(2, prod >> width, width, full=True)
            else:
                state.clobber((0, 2))
            return True
        if isinstance(acc, int) and isinstance(hi, int) and isinstance(src, int) and src:
            num = (hi << width) | acc
            if sub == 6:
                q, r = divmod(num, src)
            else:
                n, d = _signed_of(num, 2 * width), _signed_of(src, width)
                q = abs(n) // abs(d) * (1 if (n < 0) == (d < 0) else -1)
                r = n - q * d
            if -(1 << (width - 1)) <= q < (1 << width):
                state.set(0, q & _mask(width), width, full=True)
                state.set(2, r & _mask(width), width, full=True)
                return True
        state.clobber((0, 2))
        return True
    if op in (0xC0, 0xC1, 0xD0, 0xD1, 0xD2, 0xD3) and sub in (4, 5, 7):
        width = 8 if op in (0xC0, 0xD0, 0xD2) else wfull
        if width == 8 and state.bits == 32 and rm >= 4:
            return False
        count = insn.imm if op in (0xC0, 0xC1) else (1 if op in (0xD0, 0xD1) else state.get(1, 8))
        val = state.get(rm, width)
        if isinstance(val, int) and isinstance(count, int):
            count &= 0x3F if width == 64 else 0x1F
            if sub == 4:
                val = (val << count) & _mask(width)
            elif sub == 5:
                val >>= count
            else:
                val = (_signed_of(val, width) >> count) & _mask(width)
        else:
            val = None
        state.set(rm, val, width, full=width >= 32)
        return True
    return False


def _clobber_dest(state, insn):
    """Forget what an unmodeled instruction may write; the whole state if unsure."""
    op = insn.op
    if insn.modrm is None:
        state.regs.clear()
        state.stack, state.depth = [], None
        return
    mem_dest = insn.modrm >> 6 != 3
    # ModRM.reg is an opcode extension for these, so it names no register.
    extension = not insn.two and op in (0x80, 0x81, 0x83, 0x8F, 0xC0, 0xC1, 0xC6, 0xC7, 0xD0, 0xD1,
                                        0xD2, 0xD3, 0xF6, 0xF7, 0xFE, 0xFF)
    # ALU/mov forms whose register operand is only a source when the destination is memory.
    store = not insn.two and op in (0x00, 0x01, 0x08, 0x09, 0x10, 0x11, 0x18, 0x19, 0x20, 0x21,
                                    0x28, 0x29, 0x30, 0x31, 0x88, 0x89)
    if not extension and not (store and mem_dest):
        state.clobber((_reg(insn, "reg"),))
    if not mem_dest:
        r = _reg(insn, "rm")
        state.clobber((r, r - 4) if state.bits == 32 and 4 <= r < 8 else (r,))
    if not insn.two and op in (0xF6, 0xF7) and (insn.modrm >> 3) & 7 >= 4:
        state.clobber((0, 2))  # mul/imul/div/idiv


STOPS = (0xC3, 0xC2, 0xCC, 0xE9, 0xEB)


def code_insns(img):
    """Linear sweep of every executable section."""
    insns, errors = [], 0
    for s in img["sections"]:
        if not s["exec"]:
            continue
        code = img["data"][s["raw"]:s["raw"] + s["size"]]
        part, err = sweep(code, img["base"] + s["va"], img["bits"])
        insns += part
        errors += err
    return insns, errors


def function_starts(img, insns):
    starts = {i.rel_target for i in insns if not i.two and i.op == 0xE8}
    starts.add(img["base"] + img["entry"])
    return starts


def run(img, insns, entry):
    """Track one function's instructions from an entry state.

    State flows along fall-through and into forward branch targets, where it is
    merged with what the other incoming paths agree on. Targets of backward
    branches (loop heads) start from nothing, so loop-carried values are never
    assumed. Returns the function's port, store and call events in address order.
    """
    events = []
    if not insns:
        return events
    lo, hi = insns[0].va, insns[-1].va
    loop_heads = {i.rel_target for i in insns
                  if i.rel_target is not None and lo <= i.rel_target <= hi and i.rel_target <= i.va}
    pending, state, live, cond = {}, entry.copy(), True, None
    skipped, dead = set(), False  # targets of decided not-taken branches; inside such code
    for insn in insns:
        if insn.va in loop_heads:
            state, live, dead = entry.unknown(), True, False
        elif insn.va in pending:
            state = meet(state, pending.pop(insn.va)) if live else pending.pop(insn.va)
            live, dead = True, False
        elif not live:
            if dead or insn.va in skipped:
                dead, cond = True, None
                continue  # unreachable on this run's decided path
            state, live = entry.unknown(), True
        prev, cond = cond, _compare(state, insn)
        step(state, insn, img, events)
        target = insn.rel_target
        is_call = not insn.two and insn.op == 0xE8
        taken = _branch_taken(insn, prev)
        if target is not None and not is_call and lo <= target <= hi and target > insn.va:
            if taken is False:
                skipped.add(target)
            else:
                pending[target] = meet(pending.get(target), state)
        if taken is True:
            skipped.add(insn.va + insn.length)
        if not insn.two and insn.op in STOPS or taken is True:
            live = False
    return events


def _compare(state, insn):
    """(kind, a, b, width) for a cmp/test whose operands are known, else None."""
    if insn.two or insn.modrm is None and insn.op not in (0x3C, 0x3D, 0xA8, 0xA9):
        return None
    op = insn.op
    wfull = 64 if insn.rex & 8 else (16 if insn.opsize else 32)
    if op in (0x3C, 0xA8):
        return ("cmp" if op == 0x3C else "test", state.get(0, 8), insn.imm & 0xFF, 8)
    if op in (0x3D, 0xA9):
        return ("cmp" if op == 0x3D else "test", state.get(0, wfull), insn.imm & _mask(wfull), wfull)
    if insn.modrm >> 6 != 3:
        return None
    rm, reg = _reg(insn, "rm"), _reg(insn, "reg")
    if op in (0x80, 0x83, 0x81) and (insn.modrm >> 3) & 7 == 7:
        width = 8 if op == 0x80 else wfull
        return ("cmp", state.get(rm, width), insn.imm & _mask(width), width)
    if op == 0xF6 and (insn.modrm >> 3) & 7 == 0:
        return ("test", state.get(rm, 8), insn.imm & 0xFF, 8)
    if op in (0x38, 0x39, 0x3A, 0x3B, 0x84, 0x85):
        width = 8 if op in (0x38, 0x3A, 0x84) else wfull
        a, b = (rm, reg) if op in (0x38, 0x39, 0x84, 0x85) else (reg, rm)
        return ("test" if op in (0x84, 0x85) else "cmp", state.get(a, width), state.get(b, width), width)
    return None


def _branch_taken(insn, cond):
    """True/False when a conditional jump right after a known cmp/test is decided, else None."""
    if cond is None or not isinstance(cond[1], int) or not isinstance(cond[2], int):
        return None
    cc = insn.op - 0x70 if not insn.two and 0x70 <= insn.op <= 0x7F else \
        (insn.op - 0x80 if insn.two and 0x80 <= insn.op <= 0x8F else None)
    if cc is None:
        return None
    kind, a, b, width = cond
    res = (a & b) if kind == "test" else (a - b) & _mask(width)
    sa, sb = _signed_of(a, width), _signed_of(b, width)
    zf, sf = res == 0, bool(res >> (width - 1))
    cf = False if kind == "test" else a < b
    of = False if kind == "test" else not (-(1 << (width - 1)) <= sa - sb < (1 << (width - 1)))
    lt = sf != of
    table = {0: of, 1: not of, 2: cf, 3: not cf, 4: zf, 5: not zf, 6: cf or zf, 7: not (cf or zf),
             8: sf, 9: not sf, 0xC: lt, 0xD: not lt, 0xE: zf or lt, 0xF: not (zf or lt)}
    return table.get(cc)


def split_functions(img, insns):
    """Instruction slices keyed by start: call targets, the entry point, and code that
    follows a function's last `ret`/`jmp` (reached only indirectly, if at all).

    A function ends at a `ret`, `jmp` or `int3` that no forward branch inside it
    jumps past; `int3` padding between functions is dropped.
    """
    starts = function_starts(img, insns)
    out, cur, reach = {}, None, -1
    for insn in insns:
        if insn.va in starts or cur is None:
            if not insn.two and insn.op == 0xCC and insn.va not in starts:
                continue
            cur, reach = insn.va, -1
        out.setdefault(cur, []).append(insn)
        if insn.rel_target is not None and not (not insn.two and insn.op == 0xE8) and insn.rel_target > insn.va:
            reach = max(reach, insn.rel_target)
        if not insn.two and insn.op in STOPS and reach <= insn.va:
            cur = None
    return out


def leaf_writes(img, body):
    """Registers a call-free function may change, or None if it calls anything.

    Each instruction is stepped from a state whose registers hold placeholders;
    a register counts as written if the step changes it. A register that is
    only popped back after being pushed counts as preserved.
    """
    written, pushed, popped = set(), set(), set()
    for insn in body:
        if not insn.two and insn.op in (0xE8, 0x9A) or not insn.two and insn.op == 0xFF \
                and insn.modrm is not None and (insn.modrm >> 3) & 7 in (2, 3):
            return None
        st = State(img["bits"])
        st.regs = {r: (Sym("in", r), 64) for r in range(16)}
        st.stack, st.depth = [Sym("stack", k) for k in range(8)], 0
        step(st, insn, img, [])
        changed = {r for r in range(16) if st.regs.get(r) != (Sym("in", r), 64)} - {R["sp"]}
        if not insn.two and 0x50 <= insn.op <= 0x57:
            pushed.add((insn.op & 7) | (8 if insn.rex & 1 else 0))
        elif not insn.two and 0x58 <= insn.op <= 0x5F:
            popped |= changed
            continue
        written |= changed
    saved = pushed & popped
    return (written - saved) | (popped - pushed)


def trace(img):
    """Sweep executable sections; return instructions, events per function and errors."""
    insns, errors = code_insns(img)
    bodies = split_functions(img, insns)
    starts = function_starts(img, insns)
    clobbers = {}
    for fva, body in bodies.items():
        w = leaf_writes(img, body)
        if w is not None:
            clobbers[fva] = tuple(sorted(w | {0}))
    functions = {}
    for fva, body in bodies.items():
        entry = State(img["bits"], entry=fva in starts)
        entry.clobbers = clobbers
        functions[fva] = run(img, body, entry)
    img["clobbers"] = clobbers
    return insns, functions, errors


def context_run(img, body, regs, memory):
    """Re-run one function with chosen register inputs and a memory view."""
    entry = State(img["bits"], entry=True)
    entry.memory = memory
    entry.clobbers = img.get("clobbers", {})
    for r, v in regs.items():
        entry.set(r, v, 64, full=True)
    return run(img, body, entry)


# ------------------------------------------------------------------ protocol interpretation
def interpret(events, hwm_base, summaries):
    """Turn one function's port and call events into Super I/O / EC operations."""
    ops = []
    sio = {"index": None, "ldn": None, "pair": None}
    ec = {"page": None, "index": None}
    for ev in events:
        if ev["kind"] == "call":
            summary = summaries.get(ev["target"])
            if summary:
                for op in summary:
                    ops.append(_bind(op, ev))
            continue
        if ev["kind"] == "store":
            if ECAM_BASE <= ev["addr"] < ECAM_BASE + ECAM_SIZE:
                ops.append({"op": "mmio_write", "va": ev["va"], "address": ev["addr"],
                            "value": ev["value"], "width": ev["width"]})
            continue
        port = ev["port"]
        if not isinstance(port, int):
            continue
        if ev["kind"] == "in":
            if hwm_base is not None and port == hwm_base + 2:
                ops.append({"op": "ec_read", "va": ev["va"], "page": ec["page"], "index": ec["index"]})
            continue
        val = ev["value"]
        pair = next((p for p in CONFIG_PAIRS if port in p), None)
        if pair and port == pair[0]:
            sio["pair"] = pair
            if val in ENTER_KEYS and sio["index"] is None or val == EXIT_KEY:
                ops.append({"op": "sio_key", "va": ev["va"], "port": port, "value": val})
                if val == EXIT_KEY:
                    sio["index"] = None
                continue
            sio["index"] = val
            continue
        if pair and port == pair[1]:
            reg = sio["index"]
            if reg == 0x07:
                sio["ldn"] = val
                ops.append({"op": "sio_ldn", "va": ev["va"], "port": port, "value": val})
            else:
                ops.append({"op": "sio_write", "va": ev["va"], "port": port, "ldn": sio["ldn"],
                            "register": reg, "value": val})
            continue
        if hwm_base is not None and hwm_base <= port <= hwm_base + 3:
            off = port - hwm_base
            if off == 0:
                if val == EC_FRAME:
                    ec["page"] = ec["index"] = None
                    continue
                ec["page"] = val
            elif off == 1:
                ec["index"] = val
            elif off == 2:
                ops.append({"op": "ec_write", "va": ev["va"], "page": ec["page"], "index": ec["index"],
                            "value": val})
            continue
        ops.append({"op": "port_write", "va": ev["va"], "port": port, "value": val})
    return ops


def _subst(v, args):
    if isinstance(v, Sym) and v[0] == "arg":
        a = args[v[1]] if v[1] < len(args) else None
        if isinstance(a, int):
            return a + v[2]
        if isinstance(a, Sym) and not v[2]:
            return a
        return a.plus(v[2]) if isinstance(a, Sym) else None
    return v


def _bind(op, call):
    """Instantiate a helper operation at a call site. The operands reach 8-bit port
    writes inside the helper, so a bound integer is reduced to its low byte."""
    def sub(v):
        v = _subst(v, call["args"])
        return v & 0xFF if isinstance(v, int) else v
    bound = {k: (sub(v) if k in ("page", "index", "value", "register", "ldn") else v)
             for k, v in op.items()}
    bound["via_call"] = call["va"]
    bound["helper_va"] = op.get("helper_va", op["va"])
    bound["va"] = call["va"]
    return bound


def summarize(functions, hwm_base):
    """EC/SIO operations of helper functions whose operands are their arguments."""
    summaries = {}
    for _ in range(4):
        changed = False
        for fva, events in functions.items():
            ops = interpret(events, hwm_base, summaries)
            sym = [o for o in ops if o["op"] in ("ec_write", "ec_read", "sio_write")
                   and any(isinstance(o.get(k), Sym) and o[k][0] == "arg" for k in ("page", "index", "value"))]
            if sym and summaries.get(fva) != sym:
                summaries[fva] = [dict(o, helper_va=o.get("helper_va", o["va"])) for o in sym]
                changed = True
        if not changed:
            break
    return summaries


# ------------------------------------------------------------------ table decoders
def find_init_tables(img, insns):
    """AMI Super I/O init tables: runs of {u16 port, u8 and, u8 or} walked by code."""
    found, data, refs = [], img["data"], {}
    for i in insns:
        if i.imm is not None and i.imm > 0:
            refs.setdefault(i.imm & 0xFFFFFFFF, []).append(i.va)
        if i.modrm is not None and img["bits"] == 64 and (i.modrm >> 6) == 0 and (i.modrm & 7) == 5:
            refs.setdefault(i.va + i.length + i.disp, []).append(i.va)  # RIP-relative
        if i.disp and img["bits"] == 32:
            refs.setdefault(i.disp & 0xFFFFFFFF, []).append(i.va)
    for s in img["sections"]:
        if s["exec"]:
            continue
        start, end = s["raw"], min(s["raw"] + s["size"], len(data))
        pos = start
        while pos + 8 <= end:
            run = []
            q = pos
            while q + 4 <= end:
                port, andm, orm = struct.unpack_from("<HBB", data, q)
                pair = next((p for p in CONFIG_PAIRS if port in p), None)
                if not pair or (run and pair != run[0][3]):
                    break
                run.append((port, andm, orm, pair))
                q += 4
            keyed = len(run) >= 4 and run[0][0] == run[0][3][0] and run[0][2] == 0x87 and run[1][2] == 0x87
            if keyed:
                va = img["base"] + s["va"] + (pos - s["raw"])
                hits = sorted({r for k in range(4) for r in refs.get(va + k, [])})
                if hits:
                    found.append({"va": va, "file_offset": pos, "entries": run, "code_refs": hits})
                    pos = q
                    continue
            pos += 2
    return found


def table_ops(table):
    """Replay an init table through the index/data protocol."""
    ops, index, ldn = [], None, None
    for k, (port, andm, orm, pair) in enumerate(table["entries"]):
        va = table["va"] + 4 * k
        mask = {"and": andm, "or": orm} if andm else None
        if port == pair[0]:
            if orm in ENTER_KEYS and index is None or orm == EXIT_KEY:
                ops.append({"op": "sio_key", "va": va, "port": port, "value": orm, "entry": k})
                if orm == EXIT_KEY:
                    index = None
                continue
            index = orm
            continue
        if index == 0x07 and not andm:
            ldn = orm
            ops.append({"op": "sio_ldn", "va": va, "port": port, "value": orm, "entry": k})
            continue
        ops.append({"op": "sio_write", "va": va, "port": port, "ldn": ldn, "register": index,
                    "value": None if andm else orm, "mask": mask, "entry": k})
    return ops


def find_fan_tables(img, insns, setup_size):
    """Fan channel tables: {u8[3], PTR preset_a, PTR preset_b, u16 sel_off, u16 mode_off, u8 fan, ..}.

    IA-32: a call pushes an element count (imm8) and the table address; the
    stride is an `add reg, imm8` in the called loop. x64: the code stores an
    imm8 count and a RIP-relative table address into globals next to each
    other; the stride is an `add reg, imm8` the module uses. The field layout
    was read from the P3.00 FanTuningPei/FanTuningDxe code and is checked here
    (pointers land in the image, offsets fit the Setup variable), so records
    built from it are graded `inferred`.
    """
    candidates = []  # (count, table va, code ref, stride candidates)
    by_va = {i.va: n for n, i in enumerate(insns)}
    adds = lambda seq: [k.imm for k in seq if not k.two and k.op == 0x83 and k.modrm >> 6 == 3
                        and (k.modrm >> 3) & 7 == 0 and 16 <= k.imm <= 64]
    for n, i in enumerate(insns[:-3]):
        if img["bits"] == 32 and i.op == 0x6A and not i.two and 0 < i.imm <= 16:
            j = next((k for k in insns[n + 1:n + 4] if k.op == 0x68 and not k.two), None)
            call = next((k for k in insns[n + 2:n + 6] if k.op == 0xE8 and not k.two), None)
            if j and call and call.rel_target in by_va:
                callee = by_va[call.rel_target]
                candidates.append((i.imm, j.imm & 0xFFFFFFFF, j.va, adds(insns[callee:callee + 120])))
        if img["bits"] == 64 and i.op == 0xC6 and not i.two and i.modrm == 0x05 and 0 < (i.imm & 0xFF) <= 16:
            count_va = i.va + i.length + i.disp
            store = next((k for k in insns[n + 1:n + 4] if k.op == 0x89 and not k.two and k.rex & 8
                          and k.modrm >> 6 == 0 and k.modrm & 7 == 5
                          and k.va + k.length + k.disp == count_va + 1), None)
            lea = None if store is None else next(
                (k for k in reversed(insns[max(0, n - 10):n]) if k.op == 0x8D and not k.two
                 and k.modrm >> 6 == 0 and k.modrm & 7 == 5 and _reg(k, "reg") == _reg(store, "reg")), None)
            if lea:
                candidates.append((i.imm & 0xFF, lea.va + lea.length + lea.disp, lea.va, sorted(set(adds(insns)))))
    ptr = img["bits"] // 8
    fmt = "<II" if ptr == 4 else "<QQ"
    out = []
    for count, table, ref, strides in candidates:
        for stride in strides:
            if stride < 8 + 2 * ptr:
                continue
            entries = []
            for e in range(count):
                raw = read(img, table + stride * e, stride)
                if raw is None:
                    break
                pa, pb = (v + (img["base"] if ptr == 8 else 0) for v in struct.unpack_from(fmt, raw, 3))
                sel, mode = struct.unpack_from("<HH", raw, 3 + 2 * ptr)
                fan = raw[7 + 2 * ptr]
                if read(img, pa, 44) is None or read(img, pb, 44) is None or not (sel < setup_size and mode < setup_size and fan < 8):
                    break
                entries.append({"fan": fan, "preset_tables": [pa, pb], "selector_offset": sel,
                                "mode_offset": mode, "va": table + stride * e})
            if len(entries) == count:
                out.append({"va": table, "stride": stride, "count": count, "entries": entries, "code_ref": ref})
                break
    return out


def decode_presets(img, va):
    """Four 11-byte curve presets: 5 temperature points and 4 duty-cycle points (bytes)."""
    presets = []
    for k in range(4):
        raw = read(img, va + 11 * k, 11)
        presets.append({"va": va + 11 * k, "temperature_points": list(raw[0:5]),
                        "duty_points_percent": list(raw[5:9]), "trailing_bytes": list(raw[9:11])})
    return presets


# ------------------------------------------------------------------ curve writer replay
CUSTOM_VA = 0x7FFF0000  # where a context run places the custom curve built from Setup bytes
REG_NAMES = {32: ("eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi"),
             64: ("rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi",
                  "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15")}


def memory_view(img, extra=None):
    """Initialized data of the module, plus an optional (address, bytes) region."""
    def mem(addr, size):
        if extra and extra[0] <= addr and addr + size <= extra[0] + len(extra[1]):
            return int.from_bytes(extra[1][addr - extra[0]:addr - extra[0] + size], "little")
        raw = read(img, addr, size)
        return int.from_bytes(raw, "little") if raw else None
    return mem


def curve_ops(img, body, fan_reg, curve_reg, fan, curve_va, extra=None):
    """EC accesses one channel's curve writer makes for given inputs."""
    events = context_run(img, body, {fan_reg: fan, curve_reg: curve_va}, memory_view(img, extra))
    return [o for o in interpret(events, img["hwm"], img["summaries"]) if o["op"] in ("ec_write", "ec_read")]


def find_curve_writer(img, fan_tables):
    """The function that programs one channel's curve, and which registers carry the
    channel number and the curve address.

    Candidates are functions with at least eight EC writes whose index is not
    constant. Each register pair is tried with a decoded channel and preset; a
    binding is accepted only if every temperature point of that preset appears
    among the values written, and the binding resolving most writes wins.
    """
    if not fan_tables or img["hwm"] is None:
        return None
    entry = fan_tables[0]["entries"][0]
    preset_va = entry["preset_tables"][0] + 11
    temps = set(read(img, preset_va, 5))
    bodies = split_functions(img, img["insns"])
    regs = (0, 1, 2) if img["bits"] == 32 else ARG_REGS64
    best = None
    for fva, events in img["functions"].items():
        if fva not in bodies:
            continue
        ops = interpret(events, img["hwm"], img["summaries"])
        if sum(1 for o in ops if o["op"] == "ec_write" and isinstance(o.get("page"), int)
               and not isinstance(o.get("index"), int)) < 8:
            continue
        for fan_reg, curve_reg in itertools.permutations(regs, 2):
            got = curve_ops(img, bodies[fva], fan_reg, curve_reg, entry["fan"], preset_va)
            resolved = [o for o in got if o["op"] == "ec_write"
                        and all(isinstance(o.get(k), int) for k in ("page", "index", "value"))]
            if temps <= {o["value"] for o in resolved} and (best is None or len(resolved) > best["resolved"]):
                best = {"va": fva, "fan_register": fan_reg, "curve_register": curve_reg,
                        "resolved": len(resolved), "body": bodies[fva]}
    return best


def build_curve_records(img, meta, fan_tables, writer, questions, setup_bytes):
    """One record per channel and selectable curve, listing the writes in order."""
    if writer is None:
        return []
    names = REG_NAMES[img["bits"]]
    records = []
    for t in fan_tables:
        for e in t["entries"]:
            sel_off, mode_off = e["selector_offset"], e["mode_offset"]
            sel_q = questions.get(sel_off, [])
            options = {o["value"] for q in sel_q for o in (q.get("options") or [])}
            stored_mode = setup_bytes[mode_off] if setup_bytes and mode_off < len(setup_bytes) else None
            stored_sel = setup_bytes[sel_off] if setup_bytes and sel_off < len(setup_bytes) else None
            selections = [("preset", k, j) for k in range(2) for j in range(4)]
            if setup_bytes:
                selections.append(("custom", None, None))
            for kind, k, j in selections:
                extra = None
                if kind == "preset":
                    curve_va = e["preset_tables"][k] + 11 * j
                    sel_values = [v for v, pj in FAN_SELECTOR_PRESET.items() if pj == j]
                else:
                    curve = setup_bytes[sel_off + 2:sel_off + 11] + b"\0\0\0"
                    curve_va, extra = CUSTOM_VA, (CUSTOM_VA, curve)
                    sel_values = sorted(v for v in options | {0} if v not in FAN_SELECTOR_PRESET)
                mode_values = [v for v, tk in FAN_MODE_TABLE.items() if tk == k] if k is not None \
                    else sorted(FAN_MODE_TABLE)
                table_ok = stored_mode in FAN_MODE_TABLE and (k is None or FAN_MODE_TABLE[stored_mode] == k)
                menu = bool(set(sel_values) & options) and table_ok
                stored = table_ok and stored_sel in sel_values
                writes = []
                for o in curve_ops(img, writer["body"], writer["fan_register"], writer["curve_register"],
                                   e["fan"], curve_va, extra):
                    w = {"op": o["op"], "location": _location(img, meta, o["va"]),
                         **{f: _fmt(o.get(f)) for f in ("page", "index", "value") if f in o}}
                    unresolved = [f for f in ("page", "index", "value") if f in o and not isinstance(o.get(f), int)]
                    if unresolved:
                        w["unresolved"] = unresolved
                    writes.append(w)
                setup = {"selector": sel_q, "selector_offset": sel_off, "selector_values": sel_values,
                         "mode_offset": mode_off, "mode": questions.get(mode_off, []),
                         "mode_values": mode_values, "menu_selectable": menu, "stored_selection": stored}
                if kind == "custom":
                    setup["custom_curve"] = [q for off in range(sel_off + 2, sel_off + 11)
                                             for q in questions.get(off, [])]
                records.append({
                    "module": meta["name"], "kind": "fan_curve_writes", "via": "context_trace",
                    "location": _location(img, meta, writer["va"]), "fan": e["fan"],
                    "selection": {"kind": kind, "preset_table": k, "preset": j,
                                  "curve_va": None if kind == "custom" else curve_va},
                    "writer": {"va": writer["va"], "fan_register": names[writer["fan_register"]],
                               "curve_register": names[writer["curve_register"]]},
                    "setup": setup, "writes": writes, "value_source": "context_trace",
                    "evidence_grade": "inferred",
                    "note": "Curve writer re-run statically with this channel and curve as inputs; "
                            "register binding and inputs come from the decoded channel table."})
    return records


# ------------------------------------------------------------------ setup linkage
def setup_questions(menus, varstore="Setup"):
    """Map (varstore, offset) to the Setup questions that store there."""
    index = {}
    for m in menus:
        for form in m["forms"]:
            for q in form["items"]:
                if q.get("varstore") == varstore and q.get("offset") is not None:
                    index.setdefault(q["offset"], []).append({
                        "question_id": q.get("question_id"), "prompt": q.get("prompt"),
                        "varstore": varstore, "offset": q["offset"], "width": q.get("width"),
                        "form_id": form["id"], "form_title": form.get("title"),
                        "options": [{"text": o.get("text"), "value": o.get("value")}
                                    for o in q.get("options", [])] or None,
                        "default": q.get("default_value")})
    return index


def varstore_size(menus, name="Setup"):
    for m in menus:
        for v in m["varstores"]:
            if v.get("name") == name and v.get("size"):
                return v["size"]
    return None


# ------------------------------------------------------------------ module discovery
def target_modules(image, names=TARGET_MODULES):
    """Yield (top-level FFS offset, nested file entry, compressed?) for wanted modules."""
    volumes = []
    for off in bp.find_volumes(image):
        if any(v["offset"] <= off < v["offset"] + v["size"] for v in volumes):
            continue
        volumes.append(bp.parse_volume(image, off))
    for vol in volumes:
        for top in vol["files"]:
            for f in bp.iter_files([{"files": [top]}]):
                if f.get("name") in names:
                    compressed = any(s.get("compression") == "lzma"
                                     for s in bp._walk_sections(top.get("sections", [])))
                    yield top["offset"], f, compressed


def _fmt(v):
    if isinstance(v, Sym):
        return None
    return v


def _source(v):
    if isinstance(v, int):
        return "immediate"
    if isinstance(v, Sym):
        return "initialized_data" if v[0] == "mem" else "caller_argument"
    return "runtime"


def analyze_module(name, guid, kind, payload, image, top_offset, compressed, hwm_base):
    img = load_image(payload, kind)
    if img["bits"] is None:
        raise bp.ImageError(f"{name}: unsupported machine")
    hit = -1 if compressed else image.find(payload)
    payload_at = hit if hit >= 0 and image.find(payload, hit + 1) < 0 else None
    container = compressed_container(image, top_offset, payload) if compressed else None
    insns, functions, errors = trace(img)
    tables = find_init_tables(img, insns)
    for t in tables:  # an init table run through the protocol gives the HWM base first
        hwm_base = hwm_base or _hwm_from_ops(table_ops(t))
    summaries = summarize(functions, hwm_base)
    ops = []
    for fva, events in sorted(functions.items()):
        body = interpret(events, hwm_base, summaries)
        if fva in summaries:  # argument-driven accesses are reported at the call sites
            body = [o for o in body if not any(isinstance(o.get(k), Sym) and o[k][0] == "arg"
                                               for k in ("page", "index", "value"))]
            for o in body:
                o["helper_body"] = fva
        ops += body
    for t in tables:
        for o in table_ops(t):
            o["table_va"] = t["va"]
            ops.append(o)
    hwm_base = hwm_base or _hwm_from_ops(ops)
    meta = {"name": name, "guid": guid, "payload_format": img["format"], "bits": img["bits"],
            "container_ffs_offset": top_offset, "compressed": compressed, "payload_image_offset": payload_at,
            "payload_sha256": bp.sha256(payload), "image_base": img["base"],
            "instructions": len(insns), "undecoded_bytes": errors,
            "port_events": sum(1 for ev in sum(functions.values(), []) if ev["kind"] in ("in", "out")),
            "helpers": len(summaries), "init_tables": len(tables)}
    if container:
        meta["compressed_container"] = container
    img.update(insns=insns, functions=functions, summaries=summaries, hwm=hwm_base)
    return img, meta, ops, tables, hwm_base


def compressed_container(image, top_offset, payload):
    """Where a module stored in an LZMA section sits: the section's image offset and
    the payload's offset in the decompressed stream (a reproducible two-step locator)."""
    if top_offset + 0x20 > len(image):
        return None
    attrs = image[top_offset + 0x13]
    size = int.from_bytes(image[top_offset + 0x14:top_offset + 0x17], "little")
    hdr = 24
    if attrs & 0x01:
        size, hdr = struct.unpack_from("<Q", image, top_offset + 0x18)[0], 32
    try:
        found = _find_lzma(image, top_offset + hdr, min(top_offset + size, len(image)), 0)
    except (IndexError, struct.error):
        return None
    for sec_off, data_off, data_len in found:
        key = (id(image), data_off, data_len)
        if key not in _DECOMPRESSED:
            _DECOMPRESSED.clear()
            _DECOMPRESSED[key] = bp._lzma(bytes(image[data_off:data_off + data_len]))
        dec = _DECOMPRESSED[key]
        at = dec.find(payload)
        if at >= 0 and dec.find(payload, at + 1) < 0:
            return {"section_image_offset": sec_off, "data_image_offset": data_off,
                    "compressed_size": data_len, "decompressed_size": len(dec),
                    "payload_decompressed_offset": at}
    return None


_DECOMPRESSED = {}  # one decompressed section kept while modules from it are located


def _find_lzma(buf, start, end, depth):
    """(section offset, data offset, data length) of LZMA GUID-defined sections in [start, end)."""
    out, pos = [], start
    while pos + 4 <= end and depth <= bp.MAX_SECTION_DEPTH:
        size, stype, hdr = int.from_bytes(buf[pos:pos + 3], "little"), buf[pos + 3], 4
        if size == 0xFFFFFF:
            size, hdr = struct.unpack_from("<I", buf, pos + 4)[0], 8
        if size < hdr or pos + size > end:
            break
        if stype == 0x02 and bp.guid(buf, pos + hdr) == bp.LZMA_GUID:
            data_off = pos + struct.unpack_from("<H", buf, pos + hdr + 16)[0]
            out.append((pos, data_off, pos + size - data_off))
        elif stype == 0x02:
            out += _find_lzma(buf, pos + struct.unpack_from("<H", buf, pos + hdr + 16)[0], pos + size, depth + 1)
        pos = bp.align(pos + size, 4)
    return out


def _hwm_from_ops(ops):
    regs = {}
    for o in ops:
        if o["op"] == "sio_write" and o.get("ldn") == HWM_LDN and o.get("register") in (0x60, 0x61) \
                and isinstance(o.get("value"), int):
            regs[o["register"]] = o["value"]
    return (regs[0x60] << 8 | regs[0x61]) if len(regs) == 2 else None


def _location(img, meta, va):
    off = file_offset(img, va)
    cont = meta.get("compressed_container")
    if cont and off is not None:
        return {"va": va, "payload_offset": off, "image_offset": None,
                "compressed": {"section_image_offset": cont["section_image_offset"],
                               "decompressed_offset": cont["payload_decompressed_offset"] + off}}
    return {"va": va, "payload_offset": off,
            "image_offset": meta["payload_image_offset"] + off
            if meta["payload_image_offset"] is not None and off is not None else None}


def build_records(img, meta, ops, fan_tables, questions, setup_bytes=None):
    records = []
    for o in ops:
        kind = {"sio_key": "sio_key", "sio_ldn": "sio_ldn_select", "sio_write": "sio_config_write",
                "ec_write": "ec_write", "ec_read": "ec_read", "port_write": "port_write",
                "mmio_write": "mmio_write"}[o["op"]]
        if kind == "ec_read" and o.get("value") is None and o.get("index") is None:
            continue
        fields = {k: o.get(k) for k in ("port", "ldn", "register", "page", "index", "address", "value")}
        unresolved = [k for k, v in fields.items() if k in o and not isinstance(v, int)]
        if kind == "ec_read":
            unresolved = [k for k in ("page", "index") if not isinstance(o.get(k), int)]
        via = "table" if "table_va" in o else ("helper_call" if "via_call" in o else "direct")
        mem = [k for k, v in fields.items() if isinstance(v, Sym) and v[0] == "mem"]
        grade = "code_found"
        if via == "helper_call" or mem:
            grade = "inferred"
        rec = {"module": meta["name"], "kind": kind, "via": via,
               "location": _location(img, meta, o["va"]),
               **{k: _fmt(v) for k, v in fields.items() if k in o},
               "value_source": "table" if via == "table" else _source(o.get("value")),
               "unresolved": unresolved or None,
               "symbolic": {k: v.text() for k, v in fields.items() if isinstance(v, Sym)} or None,
               "evidence_grade": grade}
        if mem:
            rec["initial_values"] = {k: _initial(img, fields[k]) for k in mem}
        if o.get("mask"):
            rec["mask"] = o["mask"]
        if kind == "mmio_write":
            rec["width"] = o["width"]
            rec["ecam"] = ecam_decode(o["address"])
        if via == "table":
            rec["table"] = {"va": o["table_va"], "entry": o["entry"]}
        if "helper_body" in o:
            rec["helper_body"] = o["helper_body"]
        if via == "helper_call":
            rec["helper_va"] = o.get("helper_va")
        records.append(rec)
    def stored(off):
        return setup_bytes[off] if setup_bytes is not None and off < len(setup_bytes) else None

    for t in fan_tables:
        for e in t["entries"]:
            presets = [decode_presets(img, p) for p in e["preset_tables"]]
            sel, mode = stored(e["selector_offset"]), stored(e["mode_offset"])
            effective = None
            if sel is not None and mode in FAN_MODE_TABLE:
                table_k = FAN_MODE_TABLE[mode]
                if sel in FAN_SELECTOR_PRESET:
                    effective = {"preset_table": table_k, "preset": FAN_SELECTOR_PRESET[sel],
                                 **{k: v for k, v in presets[table_k][FAN_SELECTOR_PRESET[sel]].items()
                                    if k in ("temperature_points", "duty_points_percent")}}
                else:
                    base = e["selector_offset"]
                    effective = {"preset_table": None, "preset": "custom",
                                 "temperature_points": list(setup_bytes[base + 2:base + 7]),
                                 "duty_points_percent": list(setup_bytes[base + 7:base + 11])}
            records.append({
                "module": meta["name"], "kind": "fan_channel_table", "via": "table",
                "location": _location(img, meta, e["va"]), "fan": e["fan"],
                "table": {"va": t["va"], "entry": t["entries"].index(e), "stride": t["stride"],
                          "count": t["count"], "code_ref": t["code_ref"]},
                "setup": {"selector": questions.get(e["selector_offset"], []),
                          "mode": questions.get(e["mode_offset"], []),
                          "selector_offset": e["selector_offset"], "mode_offset": e["mode_offset"],
                          "stored_selector": sel, "stored_mode": mode,
                          "selector_to_preset": {str(k): v for k, v in FAN_SELECTOR_PRESET.items()},
                          "mode_to_preset_table": {str(k): v for k, v in FAN_MODE_TABLE.items()},
                          "custom_curve_offsets": {"temperature_points": [e["selector_offset"] + 2 + k for k in range(5)],
                                                   "duty_points_percent": [e["selector_offset"] + 7 + k for k in range(4)]}},
                "presets": [{"preset_table_va": p, "presets": ps} for p, ps in zip(e["preset_tables"], presets)],
                "effective_with_stored_setup": effective,
                "value_source": "table", "evidence_grade": "inferred",
                "note": "Field layout read from the P3.00 FanTuningPei/FanTuningDxe code; units and effect unverified."})
    return records


def ecam_decode(addr):
    """PCIe ECAM fields of an address in the window at ECAM_BASE."""
    off = addr - ECAM_BASE
    return {"bus": off >> 20 & 0xFF, "device": off >> 15 & 0x1F, "function": off >> 12 & 0x7,
            "register": off & 0xFFF}


def _initial(img, sym):
    raw = read(img, sym[1] + sym[2], 1)
    return raw[0] if raw else None


def recover(image, file_name, label=None):
    """Recover Super I/O initialization records from a BIOS image (bytes)."""
    if len(image) == 0 or len(image) & (len(image) - 1):
        raise bp.ImageError("image size is not a power of two; refusing partial dumps")
    found = list(target_modules(image))
    order = sorted(found, key=lambda t: (t[1].get("name") != "NCT6686DPeiInit", t[1]["offset"]))
    profile = bp.profile_bytes(image, file_name)
    questions = setup_questions(profile["setup_menus"])
    setup_size = varstore_size(profile["setup_menus"]) or 0
    setup_bytes = None
    for key, var in ((profile.get("nvram") or {}).get("current") or {}).items():
        if key.split(":")[0] == "Setup" and var.get("data"):
            setup_bytes = bytes.fromhex(var["data"])
    hwm_base, modules, records = None, [], []
    for top_offset, f, compressed in order:
        payloads = [(t, p) for t, p in bp.module_payloads(f) if t in ("pe32", "te")]
        if not payloads:
            modules.append({"name": f["name"], "guid": f["guid"], "container_ffs_offset": top_offset,
                            "compressed": compressed, "status": "no_executable_section"})
            continue
        kind, payload = payloads[0]
        try:
            img, meta, ops, _, hwm_base = analyze_module(f["name"], f["guid"], kind, payload, image,
                                                         top_offset, compressed, hwm_base)
        except bp.ImageError as exc:
            modules.append({"name": f["name"], "guid": f["guid"], "container_ffs_offset": top_offset,
                            "compressed": compressed, "status": "parse_error", "error": str(exc)})
            continue
        fan = find_fan_tables(img, img["insns"], setup_size) if setup_size else []
        recs = build_records(img, meta, ops, fan, questions, setup_bytes)
        writer = find_curve_writer(img, fan)
        recs += build_curve_records(img, meta, fan, writer, questions, setup_bytes)
        if writer:
            meta["curve_writer"] = {"va": writer["va"],
                                    "fan_register": REG_NAMES[img["bits"]][writer["fan_register"]],
                                    "curve_register": REG_NAMES[img["bits"]][writer["curve_register"]]}
        meta["status"] = "analyzed"
        meta["records"] = len(recs)
        modules.append(meta)
        records += recs
    missing = [n for n in TARGET_MODULES if n not in {m["name"] for m in modules}]
    for n, rec in enumerate(records):
        rec["id"] = f"sio-{n:04d}"
    return {
        "schema_version": SCHEMA_VERSION,
        "record_kind": "bc250_sio_init",
        "extractor": dict(EXTRACTOR),
        "label": label or file_name,
        "source": {"file_name": file_name, "size": len(image), "sha256": bp.sha256(image)},
        "evidence": {"origin": "external_source", "verification": "unverified",
                     "availability": "not_assessed", "risk_level": "L0"},
        "target": {"chip": "Nuvoton NCT6686D", "designator": "UIO1",
                   "config_ports": sorted({r["port"] for r in records
                                           if r["kind"].startswith("sio_") and isinstance(r.get("port"), int)}),
                   "hwm_base": hwm_base,
                   "sio_program": "UNKNOWN: the Super I/O's own firmware in its SPI flash (SIO1_R) is not in this image"},
        "modules": modules,
        "missing_modules": missing,
        "records": records,
        "limitations": [
            "Static disassembly only; no firmware code is executed or emulated.",
            "Constant tracking merges forward paths, follows a branch only when its condition is "
            "known, and starts loop heads from nothing: values that depend on runtime state, loops "
            "or EC register contents are recorded as unresolved, not guessed.",
            "Curve replays take their inputs from the decoded channel table; they are graded "
            "inferred.",
            "Register meanings follow public sources (Linux nct6683 driver, Nuvoton datasheet) and "
            "are not confirmed for the BC-250 Super I/O program.",
            "Fan curves, thresholds and watchdog values are source-derived and unverified; they are "
            "not safe operating limits.",
            "Derived from an image file; not proof the image is installed on any board.",
        ],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image")
    ap.add_argument("--label")
    ap.add_argument("--output", help="write JSON here (default: stdout)")
    args = ap.parse_args(argv)
    src = Path(args.image)
    doc = recover(src.read_bytes(), src.name, args.label)
    text = json.dumps(doc, indent=1, sort_keys=False) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
