# VIRT-014 rung 1 — PSP-local AXI 0x03210000 probe

Instrument to characterize the stock Robin Boot ROM's write to PSP-local AXI
`0x03210000` (PC `0xffff0098`) and the read-modify-write at `0x03210010`, and to
log the pre-flash MMIO footprint that the pre-flash register spec
([#183](https://github.com/zachshallbetter/bc250-platform/issues/183)) is built
from. Background and graded findings: [`research/firmware/PSP-LOCAL-AXI-0x03210000.md`](../../research/firmware/PSP-LOCAL-AXI-0x03210000.md).
The `0x03210000` write itself is never read back by the ROM, so it is *not*
advanced by a read-back injection (an earlier draft of this README assumed it
was; see R1/R4 in the finding). The injection feature below is for the
handshake registers the ROM *does* poll.

## What it is

`psp-dev-mmio-probe.c` is a drop-in device for the `cachenetics/PSPEmu` fork
(pinned at `02ec67b95cec401104cec513e569e36da7bb2d48`). On init it installs a
global unassigned-MMIO handler (`PSPEmuIoMgrMmioUnassignedSet`) that:

- logs every access the device tree does not model (address, width, value);
- returns a configurable read-back value, so a read of an unmodeled register
  no longer forces the default `0` the base emulator returns.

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

Until both are supplied on an authorized basis, the **PSPEmu fork probe**
(`psp-dev-mmio-probe.c`) is a prepared, unrun instrument and its run recipe below
is a recipe, not an observation. The lightweight standalone harnesses
(`emulate_reset.py`, `emulate_bringup.py`) were run against a user-supplied
`rom250.bin` in a prior session; their results are recorded under "Executed
result" and in the register spec, and each refuses to run on an input whose
length or digest does not match.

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

Inject read-back values for the **handshake registers the ROM polls** (the SMN
gates and fabric/command registers in the #183 spec), to find which modeled
value lets the ROM advance to the next access:

```
# return a specific value on read-back of a polled SMN gate:
PSP_PROBE_INJECT='0x0145e000=0x1' PSPEmu ...
# or a blanket non-zero default to test "any non-zero unblocks a wait-for-set poll":
PSP_PROBE_DEFAULT=0xffffffff PSPEmu ...
```

- `PSP_PROBE_DEFAULT` — hex value returned for any unassigned read with no
  targeted match (default `0`).
- `PSP_PROBE_INJECT` — comma-separated `0xADDR=0xVAL` pairs for targeted
  read-backs.

Each injected value is a **scaffold assumption**, not a measurement: it advances
the PC but is not evidence of the hardware's real behavior. Record every
injection with each checkpoint (see the register spec).

## What to look for

1. The full `[probe]` list of unassigned accesses between reset and the first
   SPI read — this is the BC-250 mask-ROM MMIO footprint that the #183 spec
   records per register (PC, space, width, sequence, polling condition).
2. For each polled register, the modeled read-back that moves the `--trace` PC
   forward, and whether the poll is wait-for-set or wait-for-clear (the polarity
   matters: a single blanket default cannot satisfy both — see the self-clearing
   command register below).
3. The `0x03210000`/`+0x10` writes, for completeness: they appear in the log but
   the ROM never reads them back, so no injection advances or blocks on them.
   Their silicon effect is out of scope here and is tracked in
   [#184](https://github.com/zachshallbetter/bc250-platform/issues/184).

## Executed result (2026-11-24, `emulate_reset.py`)

- **Input:** `rom250.bin`, SHA-256 `3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf` (user-supplied; board revision not yet recorded). Kept out of Git.
- **Reproduce:** `pip install --break-system-packages unicorn capstone`; `python3 -I emulate_reset.py <rom250.bin>`. The harness rejects an input whose length or digest does not match (exit 2) and reports budget exhaustion as a distinct non-success outcome from reaching a checkpoint.
- **Observed:**
  - `0x03210000 ← 0x0007ef00` (= initial SP `0x0007effc` − `0xfc`); then `0x03210010` read `0` → write `0x10` (bit 4). Matches static disasm at PC `0xffff0098`/`0xffff009c`.
  - The write is dropped by the model (unassigned MMIO) and the emulated run still advances; the **early-init stall is the `0x03200420` counter poll** (`cmp #0x4b0; bls`), not the `0x03210000` write. Modeling `0x03200420` as a free-running counter clears it. (This is a statement about the emulated run; the register's silicon effect is open, #184.)
  - ROM then advances to PC `0xffff6540` and faults on the **next** unmapped access: read of `0x0145d014` (SMN-aperture space) at PC `0xffff025c` — the next modeling target toward the IPL load.

## Executed result (2026-11-25, both harnesses, #176)

Re-run locally twice per harness against the same digest-verified `rom250.bin` (board and silicon revision still unrecorded), Unicorn 2.1.3 / Capstone 5.0.7. Both pairs were byte-identical. `emulate_reset.py` stops at the SMN read of `0x0145d014` (PC `0xffff025c`). `emulate_bringup.py` without injections exhausts its 2,000,000-instruction budget in the SMN `0x0145e000` bit-0 wait at `0xffff0708`. It now logs each SMN read's value and consumption (`--json PATH` writes the record). Outputs: [`runs/2026-11-25-virt-176/`](runs/2026-11-25-virt-176/). Classification and limits: [ROBIN-BRINGUP-REGISTERS.md](../../research/virt/ROBIN-BRINGUP-REGISTERS.md#local-run-with-smn-consumption-logging-2026-11-25-176).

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

## Bring-up progress (early init → fabric enumeration)

`emulate_bringup.py` extends the harness with an SMN model (`0x01000000–0x02ffffff`)
and continues past early init (`python3 -I emulate_bringup.py <rom250.bin> [0xADDR=0xVAL,...]`;
it validates length and digest first). Observed handshake chain from reset (each
entry is a register whose real semantics must be modeled from evidence, not
bit-forced):

1. `0x03200420` free-running counter poll (`> 0x4b0`) — cleared by a counter model.
2. SMN reads stashed into a boot-info struct: `0x0145d014`, `0x0145a32c`,
   `0x0145e000`, `0x0145a300`, `0x01025034`, `0x0145d3b8`, `0x0145d3c0` (chip/
   config/fuse-class; values saved, not yet compared).
3. `0x03200054` bit 0 — handshake gate; if set, the ROM skips the wait at
   `0xffff0708` (poll of SMN `0x0145e000` bit 0).
4. `0xffff0fc4` fabric enumeration loop: steps through per-die/aperture entries
   at a 4 KiB stride, reading the word at entry offset `+0x34` and checking bit 1.

**Method note.** Forcing status bits advances the PC but produces an unfaithful
run. Faithful continuation grounds each handshake register in evidence:
- the DSLogic SPI captures (`amdk.7z`) for the external read-order the ROM must
  reproduce once it reaches flash;
- the symbol-rich `IPL_C05.bin.i64` for the off-chip BL's own register/struct
  names (e.g. `pStackVa`, `SVC_MAP_USER_STACK`);
- the `cachenetics/recon` atlas for BC-250 SMN/INTC labels.

Next target: model the fabric enumeration so the ROM leaves `0xffff0fc4`, reaches
the SPI flash controller, and issues its first read against `bc250_clean.bin`
(the EFS/`$PSP` probe) — the IPL hand-off. Rung 2 (IPL verify) remains a trust
boundary: emulated for study only, never a hardware verification defeat.

## Flash path and SPI convergence

The Robin mask ROM reaches SPI flash over **SMN**, not a direct window. In the
`cachenetics/PSPEmu` Zen2 profile the flash device is registered at SMN
`0x44000000` (`SmnAddrFlashStart`), 16 MB banked (`psp-dev-flash.c`), with SPI
control at SMN `0x02dc4000` and bank control at `0x02dc405c`. The ROM reaches it
by programming an SMN aperture (config block `0x03220000`) to target
`0x44000000` and reading through a PSP-local `0x01xxxxxx` window.

**Convergence point.** The emulator's *first flash read* is the hand-off to the
project's SPI reference (#182/PSP-SPI-VALIDATION — the other agent's DSView
exporter and PSPEmu comparator, not owned here). That comparator accepts the
fork's `--spi-flash-trace` CSV directly and can compare the ordered flash byte
offsets across differing packet boundaries (`--ignore-packet-boundaries`), since
PSPEmu groups adjacent reads into packets. The board reference: the two private
board sessions agree through their first **12,000** standard reads, including the
first loader-slot overlap at read **#10,648**; their absolute **reset alignment
is unverified** (the captures lack a verified reset edge). So the check is: run
on-chip mode with `rom250.bin` + `bc250_clean.bin`, diff the emitted flash
transactions against the reference, and report the last match and first
divergence — while treating reset alignment as a known comparison limit.

## Fabric handshake chain (modeled assumptions — grade: hypothesis)

Driving the mask ROM from reset to the flash path crosses a chain of fabric/SMU
handshakes. Each is **modeled as "ready," not measured.** Confirming what a given
register really does needs evidence these modeled values cannot supply — a
vendor/internal register definition, a cross-reference in related AMD PSP
firmware, or a Robin hardware observation (the external SPI captures observe only
the off-chip bus, not these on-die registers; JTAG is one possible hardware
method and its availability on this part is unverified):

| Register | Modeled as | ROM site | Role (hypothesis) |
|---|---|---|---|
| `0x03200420` | free-running counter > 0x4b0 | `0xffff012c` poll | clock/settle timer |
| `0x03200054` bit 0 | set | `0xffff06ec` gate | early handshake gate |
| SMN `0x01025034` bits 1,8 | set | `0xffff0fc4` loop | per-die fabric "ready" (tables `0xffff7218`/`0xffff7760`) |

With these modeled, the ROM advances reset → `0x03210000`/`+0x10` → early init →
fabric enumeration, currently reaching a further poll at `0xffff1a6c`. The next
fabric registers must be modeled the same way until the ROM issues its first SMN
flash read; that read is where the SPI reference takes over. **These modeled
values advance the PC but are not evidence of the hardware's real behavior** and
are kept explicitly separate from the supplied-image measurements of `0x03210000` above.

## What the auto-advance experiment shows (a scaffold limit, not a hardware dependency)

Auto-advancing the mask ROM past the fabric chain (poll-breaker: promote any
heavily-read status address to all-ones) reaches a structural wall at
`0xffff4f38` that the **status-bit-forcing scaffold cannot cross**:

| PC | Access | Effect |
|---|---|---|
| `0xffff4f34` | 32-bit write of `1` to `base + 0x400` | starts the command (kick) |
| `0xffff4f38`–`0xffff4f40` | 32-bit read of `base + 0x400`, test bit 0, branch back while set | waits for bit 0 to **clear** (self-clearing command register) |

The base register value is not modeled; it points into the `0x01046000`/`0x01a00000` window.

This is a **self-clearing command register** — write 1 to start, poll until done.
Its polarity is the opposite of the earlier PLL/fabric "wait-for-bit-set" polls
(`0x01025034` bit 8, etc.), so **no blanket injected value satisfies both**:
wait-for-set needs all-ones, wait-for-clear needs zero. Just past it the ROM
drives `0x01046000`/`0x01a00000`-window blocks (observed ~10M accesses in the
`0x01a00000` window) that **provisionally resemble PHY/DRAM bring-up** — this
label is **unconfirmed** and is held open pending (a) the SMN aperture
translation for the `0x01xxxxxx` window and (b) the identity of the targeted
block; see the register spec. It also programs SMN aperture-config as byte writes
at `0x03220000+` (values `0x90,0x91,0x92,0x93…`).

**What this establishes — and what it does not.** The failed auto-advance
demonstrates a limit of *this scaffold*: status-bit forcing cannot cross a
sequence that mixes wait-for-set and wait-for-clear polls and self-clearing
command registers. It does **not** establish that further progress requires
hardware. The next step is an **offline** one — the source-qualified pre-flash
register spec and the small, faithful device models it prioritizes
([#183](https://github.com/zachshallbetter/bc250-platform/issues/183)), modeling
each register's real sequence (the self-clearing command register, the
memory-controller windows, SMN aperture translation) instead of forcing bits.
That is the same early-ROM bring-up the cachenetics fork **skips** by running
tOS-mode with an injected Boot ROM Service Page. Two routes to the first Robin
flash trace, both offline, with very different cost:

1. **Off-chip / tOS mode (fork's supported path):** the fork loads boot stages
   from the flash directory in `bc250_clean.bin` directly, emitting the flash
   read sequence via `--spi-flash-trace` — no mask-ROM fabric emulation needed.
   Requires the Robin tOS/BRSP/handoff inputs the recon `bc250-r14` profile
   references (not among the uploaded artifacts; see PSP-HANDOFF-PREFLIGHT).
2. **On-chip mask-ROM to flash (faithful):** build the Robin device models in the
   #183 spec to cross the fabric and memory-controller sequence above. Larger;
   its only end-to-end validator is still the SPI read-order comparison (#182).

The silicon effect of `0x03210000` (#184) is independent of both routes, and the
supplied-image measurements of `0x03210000` above do not depend on either.
