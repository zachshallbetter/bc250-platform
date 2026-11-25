# VIRT-014 rung 1 — PSP-local AXI 0x03210000 probe

Instrument to characterize the stock Robin Boot ROM's write to PSP-local AXI
`0x03210000` (PC `0xffff0098`) and the read-modify-write at `0x03210010`, and
to find the read-back value that lets the mask ROM advance to its first SPI
read. Background and graded findings: [`research/firmware/PSP-LOCAL-AXI-0x03210000.md`](../../research/firmware/PSP-LOCAL-AXI-0x03210000.md).

## What it is

`psp-dev-mmio-probe.c` is a drop-in device for the `cachenetics/PSPEmu` fork
(pinned at `02ec67b95cec401104cec513e569e36da7bb2d48`). On init it installs a
global unassigned-MMIO handler (`PSPEmuIoMgrMmioUnassignedSet`) that:

- logs every access the device tree does not model (address, width, value);
- returns a configurable read-back value, so a read of an unmodeled register
  no longer forces the default `0` that stalls the ROM.

It defeats no signature verification, modifies no firmware, and ships no
firmware. The fork already injects crafted read values for on-chip-BL
handshakes (`0x03006038`, `0x0301003c`); this generalizes that to the
unassigned space so the Boot ROM's pre-SPI accesses become observable.

## Inputs this experiment needs (not in this repo)

- An **authenticated Robin on-chip mask ROM** binary. No such image with a
  verified digest and silicon revision is publicly available (see
  [PSP-HANDOFF-PREFLIGHT.md](../../research/virt/PSP-HANDOFF-PREFLIGHT.md)); do
  not source it from an unverified attachment. Record board + silicon revision
  + SHA-256 when supplied.
- A Robin SPI flash image for the `--flash-rom` path. Treat BIOS images as
  protected per [LICENSING.md](../../docs/LICENSING.md); keep them out of Git.

Until both are supplied on an authorized basis, this is a prepared, unrun
instrument. Everything below is the recipe, not an observation.

## Wiring (3 edits in a working copy of the fork)

1. Copy `psp-dev-mmio-probe.c` into the fork root.
2. `include/psp-devs.h`: add `extern const PSPDEVREG g_DevRegMmioProbe;`
3. Add `psp-dev-mmio-probe.c` to `CMakeLists.txt` and register
   `g_DevRegMmioProbe` in the device array the profile instantiates (alongside
   `g_DevRegMmioUnk`). The probe must be present so the unassigned hook is set;
   explicitly-registered regions (e.g. the fuse/doorbell/INTC addresses) keep
   priority — only genuinely unassigned accesses reach the probe.

## Run recipe

On-chip mode with the probe logging everything, default read-back `0`:

```
PSPEmu --emulation-mode on-chip-bl \
       --psp-profile <robin-or-zen2-profile> \
       --boot-rom <authenticated-mask-rom.bin> \
       --flash-rom <robin-flash.bin> \
       --trace psp-trace.log           # PC per instruction, to pair with [probe] lines
```

Then sweep the read-back hypothesis. Example candidates for `+0x00`/`+0x10`:

```
# echo the SP-derived word back on read-back of +0x00, zero elsewhere:
PSP_PROBE_INJECT='0x03210000=<value-written>,0x03210010=0x0' PSPEmu ...
# or a blanket non-zero default to test "any non-zero unblocks it":
PSP_PROBE_DEFAULT=0xffffffff PSPEmu ...
```

- `PSP_PROBE_DEFAULT` — hex value returned for any unassigned read with no
  targeted match (default `0`).
- `PSP_PROBE_INJECT` — comma-separated `0xADDR=0xVAL` pairs for targeted
  read-backs.

## What to look for (the resolving datum)

1. The full `[probe]` list of unassigned accesses between reset and the first
   SPI read — this is the real BC-250 mask-ROM MMIO footprint, which no public
   source has.
2. Whether the `0x03210000` write is immediately followed by a read-back of
   `0x03210000` or `0x03210010`. If so, the value that, when injected, moves the
   `--trace` PC off `0xffff0098` toward the EFS probe address is the answer.
3. The structure of that value. If it must echo the SP-derived written word (or
   an address-shaped word), that supports the "early SRAM/stack/window setup"
   hypothesis (F6 in the finding). If any non-zero suffices, it is more likely a
   ready/enable bit than a window base. A null effect (ROM advances with `0`)
   would mean the stall is elsewhere and the write is inert — also a valid,
   reportable result.

## Executed result (2026-11-24, `emulate_reset.py`)

- **Input:** `rom250.bin`, SHA-256 `3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf` (user-supplied; board revision not yet recorded). Kept out of Git.
- **Reproduce:** `pip install --break-system-packages unicorn capstone`; `python3 -I emulate_reset.py <rom250.bin>`.
- **Observed:**
  - `0x03210000 ← 0x0007ef00` (= initial SP `0x0007effc` − `0xfc`); then `0x03210010` read `0` → write `0x10` (bit 4). Matches static disasm at PC `0xffff0098`/`0xffff009c`.
  - The write is dropped harmlessly by default MMIO; the **early-init stall is the `0x03200420` counter poll** (`cmp #0x4b0; bls`), not the `0x03210000` write. Modeling `0x03200420` as a free-running counter clears it.
  - ROM then advances to PC `0xffff6540` and faults on the **next** unmapped access: read of `0x0145d014` (SMN-aperture space) at PC `0xffff025c` — the next modeling target toward the IPL load.

## Next rung (toward boot)

Model the SMN read at `0x0145d014` and subsequent SMN/fuse reads, then the SPI
flash controller, so the ROM reaches the EFS/`$PSP` probe and loads the IPL from
`bc250_clean.bin` (16 MiB flash). Rung 2 (bootloader verify) is then a trust
boundary — study-only, never a hardware verification defeat. Native SPI read
order can be cross-checked against the DSLogic captures (external SPI bus only;
they do not observe the on-die `0x0321xxxx` register).

The targeted-injection device (`psp-dev-mmio-probe.c`) remains the drop-in for
the full `cachenetics/PSPEmu` fork when a complete run is wanted there; this
standalone harness is the lighter path used for the result above.
