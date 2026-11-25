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
# Exit codes: 0 reached an out-of-model access, 1 budget exhausted / no access,
# 2 input rejected (wrong length or digest, or a malformed injection), nothing
# executed. capstone is optional; it only lists instructions at the checkpoint.
#
# SPDX-License-Identifier: GPL-3.0-or-later

import sys, hashlib
from unicorn import *
from unicorn.arm_const import UC_ARM_REG_PC

ROMBASE = 0xffff0000
ROM_LEN = 0x10000
BUDGET = 2_000_000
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


def main(path, inj_arg):
    INJ = parse_injections(inj_arg)         # scaffold probes: addr=value read-backs
    rom = load_verified_rom(path)

    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(0x00000000, 0x00100000)
    uc.mem_map(ROMBASE, ROM_LEN)
    uc.mem_write(ROMBASE, rom)

    counter = {"v": 0}
    smn_reads, mmio_reads, injected_reads = {}, {}, set()

    def smn_rd(uc, off, size, u):
        a = 0x01000000 + off
        smn_reads[a] = smn_reads.get(a, 0) + 1
        if a in INJ:
            injected_reads.add(a)
        return INJ.get(a, 0)
    def smn_wr(uc, off, size, val, u): pass

    def mmio_rd(uc, off, size, u):
        a = 0x03000000 + off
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
    def mmio_wr(uc, off, size, val, u): pass

    uc.mmio_map(0x01000000, 0x02000000, smn_rd, None, smn_wr, None)   # SMN apertures
    uc.mmio_map(0x03000000, 0x01000000, mmio_rd, None, mmio_wr, None)  # PSP MMIO

    pchits = {}; last = [0]
    def code(uc, addr, size, u):
        last[0] = addr; pchits[addr] = pchits.get(addr, 0) + 1
    uc.hook_add(UC_HOOK_CODE, code)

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

    if other:
        pc, addr, size, acc = other[0]
        sp = ("SMN" if 0x01000000 <= addr < 0x03000000 else
              "PSPMMIO" if 0x03000000 <= addr < 0x04000000 else "FLASH?/other")
        print(f"CHECKPOINT (first out-of-model access): PC={pc:#010x} "
              f"addr={addr:#010x} size={size} space={sp}")
        off = pc - ROMBASE
        try:
            from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_LITTLE_ENDIAN
        except ImportError:
            print("  (install capstone to list the instructions around the checkpoint)")
            return 0
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN)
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
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: emulate_bringup.py <rom250.bin> [0xADDR=0xVAL,...]")
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else ""))
