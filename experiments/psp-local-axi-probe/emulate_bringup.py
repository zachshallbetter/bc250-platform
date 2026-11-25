#!/usr/bin/env python3
# Bring-up continuation harness for the Robin on-chip mask ROM (VIRT-014, #183).
#
# Extends emulate_reset.py with an SMN model and drives the mask ROM past early
# init to characterize the pre-flash handshake chain (SMN config/fuse reads, the
# 0x03200054 gate, the fabric-enumeration loop). Every modeled response here is
# a SCAFFOLD ASSUMPTION, not a measurement; see
# research/virt/ROBIN-BRINGUP-REGISTERS.md for the graded register list.
#
# Contains no firmware. Supply the mask ROM out-of-band (kept out of Git per
# LICENSING.md):
#     pip install --break-system-packages unicorn capstone
#     python3 -I emulate_bringup.py /path/to/rom250.bin [0xADDR=0xVAL,...]
# Expected rom250.bin: 65536 bytes, SHA-256
#     3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf
#
# The ROM path is a required argument (validated for length and digest before
# execution); the optional second argument is a comma-separated list of
# addr=value read-back injections used to probe the next handshake register.
# An injection takes precedence over every built-in model, including the
# 0x03200420 counter and the 0x0300000c nonzero status, and injected addresses
# the ROM never read are listed at the end so a mistyped probe is visible.
#
# SMN consumption logging (#176/#183): every SMN read's value is logged with
# the PC that issued it, and each read is followed to where it is stored,
# reloaded, compared and branched on. Two classifiers from
# research/virt/bringup_analysis.py run over the same stream: the value-match
# SmnConsumptionClassifier and the register-level RegisterTaintTracker. Logging
# never changes a read value. `--json PATH` (anywhere on the command line)
# writes the run record: SMN reads run-length encoded as (pc, addr, value,
# count), both classifications, and the stop. The record holds addresses,
# values and PCs only; no firmware bytes or disassembly.
# Exit codes: 0 reached an out-of-model access, 1 budget exhausted / no access,
# 2 input rejected (wrong length or digest, or a malformed injection), nothing
# executed. capstone is required: the consumption logger decodes every instruction.
#
# SPDX-License-Identifier: GPL-3.0-or-later

import sys, hashlib, json
from pathlib import Path
from unicorn import *
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_CPSR
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN
from capstone.arm import ARM_OP_REG, ARM_OP_MEM, ARM_CC_AL, ARM_CC_INVALID

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/virt"))
import bringup_analysis as ba        # noqa: E402

ROMBASE = 0xffff0000
ROM_LEN = 0x10000
BUDGET = 2_000_000
SRAM_LEN = 0x00100000
_REGNO = {**{f"r{i}": i for i in range(13)}, "sb": 9, "sl": 10, "fp": 11,
          "ip": 12, "sp": 13, "lr": 14, "pc": 15}
EXPECT_SHA = "3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf"


def load_verified_rom(path):
    rom = open(path, "rb").read()
    sha = hashlib.sha256(rom).hexdigest()
    print(f"rom: {path} ({len(rom)} bytes) sha256={sha}")
    if len(rom) != ROM_LEN:
        print(f"[rejected] expected {ROM_LEN} bytes, got {len(rom)}; nothing executed", file=sys.stderr)
        raise SystemExit(2)
    if sha != EXPECT_SHA:
        print(f"[rejected] sha256 != {EXPECT_SHA}; nothing executed", file=sys.stderr)
        raise SystemExit(2)
    print("input accepted: length and SHA-256 match the supplied image pinned above "
          "(uploader provenance; this does not establish that it is the Robin mask ROM)")
    return rom


def parse_injections(arg):
    if not arg:
        return {}
    injections = {}
    for part in arg.split(","):
        try:
            k, v = part.split("=")
            addr, value = int(k, 16), int(v, 16)
        except ValueError:
            print(f"[rejected] bad injection {part!r}: expected 0xADDR=0xVAL; nothing executed", file=sys.stderr)
            raise SystemExit(2)
        if not (0x01000000 <= addr < 0x04000000):
            print(f"[rejected] injection {addr:#x} is outside the modeled SMN/PSP MMIO windows and would "
                  "never be read; nothing executed", file=sys.stderr)
            raise SystemExit(2)
        injections[addr] = value
    return injections


class SmnConsumptionLog:
    """Turns retired instructions into classifier events. Observes only."""

    def __init__(self):
        self.value_clf = ba.SmnConsumptionClassifier()
        self.taint = ba.RegisterTaintTracker()
        self.smn_runs = []                  # [pc, addr, value, count]
        self._cs = {}
        for thumb, mode in ((False, CS_MODE_ARM), (True, CS_MODE_THUMB)):
            cs = Cs(CS_ARCH_ARM, mode | CS_MODE_LITTLE_ENDIAN)
            cs.detail = True
            self._cs[thumb] = cs
        self._decoded = {}
        self.cur = None
        self.undecoded = 0

    # -- access callbacks (in execution order, attributed to the current PC) --
    def smn_read(self, addr, size, value):
        pc = self.cur["pc"]
        self.value_clf.smn_read(pc, addr, value)
        run = self.smn_runs[-1] if self.smn_runs else None
        if run and run[0] == pc and run[1] == addr and run[2] == value:
            run[3] += 1
        else:
            self.smn_runs.append([pc, addr, value, 1])
        self.cur["reads"].append(("smn", addr))

    def mem_read(self, addr, kind):
        if kind == "mem":
            self.value_clf.mem_read(self.cur["pc"], addr)
        self.cur["reads"].append((kind, addr))

    def mem_write(self, addr, value, kind):
        if kind == "mem":
            self.value_clf.mem_write(self.cur["pc"], addr, value)
        self.cur["writes"].append((kind, addr))

    # -- instruction stream --
    def begin(self, uc, pc, size):
        self.retire()
        thumb = bool(uc.reg_read(UC_ARM_REG_CPSR) & 0x20)
        code = bytes(uc.mem_read(pc, size))
        key = (pc, thumb, code)
        insn = self._decoded.get(key)
        if insn is None:
            insn = next(self._cs[thumb].disasm(code, pc), None)
            self._decoded[key] = insn
        self.cur = {"pc": pc, "insn": insn, "reads": [], "writes": []}

    def retire(self):
        cur, self.cur = self.cur, None
        if cur is None:
            return
        insn = cur["insn"]
        if insn is None:
            self.undecoded += 1
            return
        pc, m = cur["pc"], insn.mnemonic.split(".")[0]
        ops = insn.operands
        regs = [_REGNO[n] for n in (insn.reg_name(o.reg) for o in ops if o.type == ARM_OP_REG)
                if n in _REGNO]             # GPRs only (apsr, cpsr, coprocessor regs skipped)
        mem = next((o for o in ops if o.type == ARM_OP_MEM), None)
        base = _REGNO.get(insn.reg_name(mem.mem.base)) if mem is not None and mem.mem.base else None
        if m.startswith(("ldr", "ldm", "pop")):
            if not cur["reads"]:
                return                      # condition failed: nothing loaded
            if m.startswith("pop"):
                dst = sorted(regs)
            elif m.startswith("ldm"):
                dst = sorted(regs[1:])
            else:
                dst = regs[:2 if m.startswith("ldrd") else 1]
            self.taint.load(pc, list(zip(dst, sorted(cur["reads"], key=lambda r: r[1]))))
        elif m.startswith(("str", "stm", "push")):
            if not cur["writes"]:
                return
            if m.startswith("push"):
                src, stack = sorted(regs), True
            elif m.startswith("stm"):
                src, stack = sorted(regs[1:]), regs[0] == 13
            else:
                src = regs[:2 if m.startswith("strd") else 1]
                stack = base == 13
            self.taint.store(pc, list(zip(src, sorted(cur["writes"], key=lambda w: w[1]))), stack)
        else:
            rr, rw = insn.regs_access()
            names_r = [insn.reg_name(r) for r in rr]
            names_w = [insn.reg_name(r) for r in rw]
            cond = insn.cc not in (ARM_CC_AL, ARM_CC_INVALID)
            self.taint.alu(
                pc,
                [_REGNO[n] for n in names_r if n in _REGNO and n != "pc"],
                [_REGNO[n] for n in names_w if n in _REGNO and n not in ("pc", "sp")],
                reads_flags=cond or "cpsr" in names_r,
                writes_flags=insn.update_flags or "cpsr" in names_w,
                conditional=cond,
                is_branch="pc" in names_w or m in ("b", "bx", "cbz", "cbnz"),
            )


def _hex(v):
    return f"{v:#010x}"


def _json_safe(classified):
    """Hex-format addresses and PCs in a classifier result for the JSON record."""
    def conv(key, val):
        if isinstance(val, list):
            return [[_hex(x) for x in e] if isinstance(e, tuple) else _hex(e) for e in val]
        if key.endswith("_pc") and isinstance(val, int):
            return _hex(val)
        return val
    return {_hex(a): {k: conv(k, v) for k, v in rec.items()} for a, rec in sorted(classified.items())}


def main(path, inj_arg, json_path=None):
    INJ = parse_injections(inj_arg)         # scaffold probes: addr=value read-backs
    rom = load_verified_rom(path)
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN)
    slog = SmnConsumptionLog()

    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(0x00000000, SRAM_LEN)
    uc.mem_map(ROMBASE, ROM_LEN)
    uc.mem_write(ROMBASE, rom)

    counter = {"v": 0}
    smn_reads, mmio_reads, injected_reads = {}, {}, set()

    def smn_rd(uc, off, size, u):
        a = 0x01000000 + off
        smn_reads[a] = smn_reads.get(a, 0) + 1
        if a in INJ:
            injected_reads.add(a)
        v = INJ.get(a, 0)
        slog.smn_read(a, size, v)           # log only; the value is not changed
        return v
    def smn_wr(uc, off, size, val, u):
        slog.mem_write(0x01000000 + off, val, "smn")

    def mmio_rd(uc, off, size, u):
        a = 0x03000000 + off
        slog.mem_read(a, "other")
        if a in INJ:                        # an injection overrides the built-in models below
            injected_reads.add(a)
            mmio_reads[a] = mmio_reads.get(a, 0) + 1
            return INJ[a]
        if a == 0x03200420:                 # scaffold: free-running counter the ROM polls
            counter["v"] += 0x40; return counter["v"]
        if a == 0x0300000c:                 # scaffold: must be nonzero
            return 1
        mmio_reads[a] = mmio_reads.get(a, 0) + 1
        return 0
    def mmio_wr(uc, off, size, val, u):
        slog.mem_write(0x03000000 + off, val, "other")

    uc.mmio_map(0x01000000, 0x02000000, smn_rd, None, smn_wr, None)   # SMN apertures
    uc.mmio_map(0x03000000, 0x01000000, mmio_rd, None, mmio_wr, None)  # PSP MMIO

    pchits = {}; last = [0]
    def code(uc, addr, size, u):
        last[0] = addr; pchits[addr] = pchits.get(addr, 0) + 1
        slog.begin(uc, addr, size)
    uc.hook_add(UC_HOOK_CODE, code)

    def ram_rd(uc, access, addr, size, value, kind):
        slog.mem_read(addr, kind)
    def ram_wr(uc, access, addr, size, value, u):
        slog.mem_write(addr, value, "mem")
    uc.hook_add(UC_HOOK_MEM_READ, ram_rd, "mem", 0, SRAM_LEN - 1)
    uc.hook_add(UC_HOOK_MEM_READ, ram_rd, "rom", ROMBASE, ROMBASE + ROM_LEN - 1)
    uc.hook_add(UC_HOOK_MEM_WRITE, ram_wr, None, 0, SRAM_LEN - 1)

    other = []
    def unmapped(uc, access, addr, size, value, u):
        other.append((uc.reg_read(UC_ARM_REG_PC), addr, size, access)); return False
    uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED
                | UC_HOOK_MEM_FETCH_UNMAPPED, unmapped)

    budget_exhausted = False
    try:
        uc.emu_start(ROMBASE, 0, count=BUDGET)
        budget_exhausted = True
    except UcError as e:
        print(f"emulator stop: {e}")

    print("last PC", hex(last[0]))
    loops = sorted(((c, a) for a, c in pchits.items() if c > 1000), reverse=True)[:5]
    print("tight loops (PC x>1000):", [(hex(a), c) for c, a in loops])
    print("distinct SMN reads:", len(smn_reads), " distinct extra-MMIO reads:", len(mmio_reads))
    print("SMN read addrs:", [hex(a) for a in sorted(smn_reads)][:20])
    if INJ:
        print("injections read:", [hex(a) for a in sorted(injected_reads)])
        unread = sorted(set(INJ) - injected_reads)
        if unread:
            print("WARNING injections never read by the ROM:", [hex(a) for a in unread])

    if not budget_exhausted:
        slog.cur = None                     # the stopping instruction did not retire
    slog.retire()
    print(f"SMN read log ({len(slog.smn_runs)} runs; pc addr value x count; values are "
          f"the scaffold's, never forced by logging):")
    for pc, a, v, n in slog.smn_runs[:40]:
        print(f"   {pc:#010x} {a:#010x} = {v:#010x} x{n}")
    vals = slog.value_clf.classify()
    flow = slog.taint.classify()
    print("SMN consumption (value-match classifier | register dataflow):")
    for a in sorted(set(vals) | set(flow)):
        f = flow.get(a, {})
        print(f"   {a:#010x}: value={vals[a]['role']}"
              f"{' (ambiguous_zero)' if vals[a]['ambiguous_zero'] else ''}"
              f" | dataflow={f.get('role')} reads={f.get('reads')}"
              f" read_pcs={[hex(x) for x in f.get('read_pcs', [])]}"
              f" ram_stores={[(hex(p), hex(d)) for p, d in f.get('store_sites', [])]}"
              f" io_writes={[(hex(p), hex(d)) for p, d in f.get('io_write_sites', [])]}"
              f" consumed={[hex(x) for x in f.get('consume_pcs', [])]}"
              f" compared={[hex(x) for x in f.get('compare_pcs', [])]}"
              f" branched={[hex(x) for x in f.get('branch_pcs', [])]}")
    if slog.undecoded:
        print(f"note: {slog.undecoded} retired instructions could not be decoded "
              f"(their dataflow effect is unknown)")

    stop = None
    if other:
        pc, addr, size, acc = other[0]
        sp = ("SMN" if 0x01000000 <= addr < 0x03000000 else
              "PSPMMIO" if 0x03000000 <= addr < 0x04000000 else "FLASH?/other")
        stop = {"kind": "out_of_model_access", "pc": f"{pc:#010x}",
                "addr": f"{addr:#010x}", "size": size, "space": sp}
    else:
        stop = {"kind": "budget_exhausted" if budget_exhausted else "no_access",
                "last_pc": f"{last[0]:#010x}"}
    if json_path:
        record = {
            "rom_sha256": EXPECT_SHA,
            "budget": BUDGET,
            "injections": {f"{a:#010x}": f"{v:#010x}" for a, v in sorted(INJ.items())},
            "scaffold_assumptions": [
                "SRAM flat 0x0-0x100000, mask ROM at 0xffff0000 (hypothesis)",
                "0x03200420 free-running counter, +0x40 per read (hypothesis)",
                "0x0300000c returns 1 (hypothesis)",
                "SMN reads return 0 unless injected (hypothesis)",
                "other PSP-local MMIO reads return 0 unless injected (hypothesis)",
                "unmapped access stops the run (code_found)",
            ],
            "stop": stop,
            "tight_loops": [[f"{a:#010x}", c] for c, a in loops],
            "smn_reads_rle": [[f"{pc:#010x}", f"{a:#010x}", f"{v:#010x}", n]
                              for pc, a, v, n in slog.smn_runs],
            "classification_value_match": _json_safe(vals),
            "classification_register_dataflow": _json_safe(flow),
            "undecoded_instructions": slog.undecoded,
        }
        Path(json_path).write_text(json.dumps(record, indent=2) + "\n")

    if other:
        print(f"CHECKPOINT (first out-of-model access): PC={pc:#010x} "
              f"addr={addr:#010x} size={size} space={sp}")
        off = pc - ROMBASE
        if 0 <= off < len(rom):
            for ins in md.disasm(rom[max(0, off - 0x10):off + 0x8], ROMBASE + max(0, off - 0x10)):
                print(("  >> " if ins.address == pc else "     ")
                      + f"{ins.address:#010x}: {ins.mnemonic} {ins.op_str}")
        return 0

    print(f"NO CHECKPOINT: budget ({BUDGET}) exhausted with no out-of-model access"
          if budget_exhausted else
          "NO CHECKPOINT: stopped with no recorded out-of-model access")
    return 1


if __name__ == "__main__":
    args, json_path = sys.argv[1:], None
    if "--json" in args:
        i = args.index("--json")
        if i + 1 >= len(args):
            sys.exit("usage: emulate_bringup.py <rom250.bin> [0xADDR=0xVAL,...] [--json PATH]")
        json_path = args[i + 1]
        del args[i:i + 2]
    if len(args) not in (1, 2):
        sys.exit("usage: emulate_bringup.py <rom250.bin> [0xADDR=0xVAL,...] [--json PATH]")
    sys.exit(main(args[0], args[1] if len(args) == 2 else "", json_path))
