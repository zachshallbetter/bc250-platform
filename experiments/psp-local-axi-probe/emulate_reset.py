#!/usr/bin/env python3
# Minimal Unicorn harness for the Robin on-chip mask ROM (VIRT-014 rung 1).
#
# Reproduces the reset path up to and past the 0x03210000 / 0x03210010 writes,
# models the early-init MMIO the ROM polls, and reports the next unmapped access.
# Reproducer for research/firmware/PSP-LOCAL-AXI-0x03210000.md on the supplied
# image only; its run output is not committed.
#
# Contains no firmware. Supply the mask ROM out-of-band (kept out of Git per
# LICENSING.md):
#     pip install --break-system-packages unicorn capstone
#     python3 -I emulate_reset.py /path/to/rom250.bin
# Expected rom250.bin: 65536 bytes, SHA-256
#     3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf
#
# The harness refuses to run on an input whose length or digest does not match
# (so a stand-in binary cannot be mistaken for the pinned supplied image), and it reports
# budget exhaustion as a distinct, non-success outcome from reaching a
# checkpoint. Exit codes:
#     0  checkpoint reached (first out-of-model access found) — the rung-1 result
#     1  instruction budget exhausted with no checkpoint, or an unexpected error
#     2  input rejected (wrong length or digest), nothing executed
#
# SPDX-License-Identifier: GPL-3.0-or-later

import sys, hashlib
from unicorn import *
from unicorn.arm_const import UC_ARM_REG_PC

ROMBASE = 0xffff0000
ROM_LEN = 0x10000          # 65536 bytes = the 0xffff0000-0xffffffff window
BUDGET = 50000
EXPECT_SHA = "3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf"


def load_verified_rom(path):
    """Read the ROM and reject it unless length and digest both match.

    Returns the bytes, or raises SystemExit(2) so a mismatched stand-in is
    never emulated and never reported as a reached checkpoint.
    """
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


def main(path):
    rom = load_verified_rom(path)

    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(0x00000000, 0x00100000)      # SRAM window (initial SP = 0x0007effc)
    uc.mem_map(ROMBASE, ROM_LEN)            # mask ROM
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

    budget_exhausted = False
    err = None
    try:
        uc.emu_start(ROMBASE, 0, count=BUDGET)
        budget_exhausted = True             # returned normally => ran the whole budget
    except UcError as e:
        err = e                             # expected: stop forced by the unmapped hook

    print("early MMIO (first 10):")
    for t, a, s, v in log[:10]:
        tag = {0x03210000: " <- +0x00 (SP-0xFC)", 0x03210010: " <- +0x10 (RMW bit4)",
               0x03200420: " <- polled counter"}.get(a, "")
        print(f"   {t} {a:#010x} x{s} = {v:#010x}{tag}")

    # A reached checkpoint and an exhausted budget are different outcomes and are
    # reported (and exit-coded) separately. Running out the budget is NOT success.
    if faults:
        pc, addr, size = faults[0]
        space = ("SMN aperture" if 0x01000000 <= addr < 0x03000000 else
                 "PSP-local MMIO" if 0x03000000 <= addr < 0x04000000 else "other")
        print(f"CHECKPOINT reached: next unmapped access PC={pc:#010x} "
              f"addr={addr:#010x} ({space}) size={size}")
        return 0
    if budget_exhausted:
        print(f"NO CHECKPOINT: instruction budget ({BUDGET}) exhausted with no "
              f"out-of-model access. A stock Robin ROM reaches an unmodeled device "
              f"well before this; a clean run to budget indicates the input is not "
              f"executing the expected reset path (exit 1).")
        return 1
    print(f"NO CHECKPOINT: stopped on an unexpected emulator error ({err}) with no "
          f"recorded out-of-model access (exit 1).")
    return 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: emulate_reset.py <rom250.bin>")
    sys.exit(main(sys.argv[1]))
