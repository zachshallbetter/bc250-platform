#!/usr/bin/env python3
# Minimal Unicorn harness for the Robin on-chip mask ROM (VIRT-014 rung 1).
#
# Reproduces the reset path up to and past the 0x03210000 / 0x03210010 writes,
# models the early-init MMIO the ROM polls, and reports the next unmapped access.
# Executed evidence for research/firmware/PSP-LOCAL-AXI-0x03210000.md.
#
# Contains no firmware. Supply the mask ROM out-of-band (kept out of Git per
# LICENSING.md):
#     pip install --break-system-packages unicorn capstone
#     python3 -I emulate_reset.py /path/to/rom250.bin
# Expected rom250.bin SHA-256: 3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf
#
# SPDX-License-Identifier: GPL-3.0-or-later

import sys, hashlib
from unicorn import *
from unicorn.arm_const import UC_ARM_REG_PC

ROMBASE = 0xffff0000
EXPECT_SHA = "3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf"

def main(path):
    rom = open(path, "rb").read()
    sha = hashlib.sha256(rom).hexdigest()
    print(f"rom: {path} ({len(rom)} bytes) sha256={sha}"
          f"{'  [matches expected]' if sha == EXPECT_SHA else '  [UNEXPECTED hash]'}")

    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(0x00000000, 0x00100000)      # SRAM window (initial SP = 0x0007effc)
    uc.mem_map(ROMBASE, 0x10000)            # mask ROM
    uc.mem_write(ROMBASE, rom)

    counter = {"v": 0}
    log = []
    def rd(uc, off, size, user):
        a = 0x03000000 + off
        if a == 0x03200420:                 # free-running counter the ROM polls (> 0x4b0)
            counter["v"] += 0x40; v = counter["v"]
        elif a == 0x0300000c:               # must be nonzero or the ROM loops back
            v = 1
        else:
            v = 0
        log.append(("R", a, size, v)); return v
    def wr(uc, off, size, val, user):
        log.append(("W", 0x03000000 + off, size, val))
    uc.mmio_map(0x03000000, 0x01000000, rd, None, wr, None)

    faults = []
    def unmapped(uc, access, addr, size, value, user):
        faults.append((uc.reg_read(UC_ARM_REG_PC), addr, size)); return False
    uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED
                | UC_HOOK_MEM_FETCH_UNMAPPED, unmapped)

    try:
        uc.emu_start(ROMBASE, 0, count=50000)
        print("stopped: count/clean exit")
    except UcError as e:
        print(f"stopped: {e}")

    print("early MMIO (first 10):")
    for t, a, s, v in log[:10]:
        tag = {0x03210000: " <- +0x00 (SP-0xFC)", 0x03210010: " <- +0x10 (RMW bit4)",
               0x03200420: " <- polled counter"}.get(a, "")
        print(f"   {t} {a:#010x} x{s} = {v:#010x}{tag}")
    for pc, addr, size in faults[:1]:
        space = ("SMN aperture" if 0x01000000 <= addr < 0x03000000 else
                 "PSP-local MMIO" if 0x03000000 <= addr < 0x04000000 else "other")
        print(f"next unmapped access: PC={pc:#010x} addr={addr:#010x} ({space}) size={size}")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: emulate_reset.py <rom250.bin>")
    main(sys.argv[1])
