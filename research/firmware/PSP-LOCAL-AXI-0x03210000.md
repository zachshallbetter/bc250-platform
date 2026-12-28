# PSP-local AXI 0x03210000: boot-ROM write — source-qualified finding

**Status:** PARTIALLY RESOLVED. The write's *content* and its place in the instruction stream are **measured on the supplied mask-ROM image** (`measured_on_supplied_image`; uploader provenance, Resolution section). The register's *effect on silicon* — what hardware does with the published pointer, and the function of the `+0x10` bit-4 write — is **OPEN** and is tracked separately in [#184](https://github.com/zachshallbetter/bc250-platform/issues/184): it cannot be settled by ROM disassembly or functional emulation (the ROM never reads `0x03210000` back, so emulation returns no constraint on it). Resolving it needs evidence beyond the ROM disassembly — an applicable vendor/internal register definition, a cross-reference in related AMD PSP firmware, or a Robin hardware observation. JTAG is one possible hardware method; its availability on this part is **unverified**. F1–F6 are retained below as public-source context. Ticket: [VIRT-014](https://github.com/zachshallbetter/bc250-platform/issues/170) (parent #170; reset-to-loader #176; register spec #183; silicon semantics #184). Companion probe + reproducer: [`experiments/psp-local-axi-probe/`](../../experiments/psp-local-axi-probe/).

**Artifacts (user-supplied; kept out of Git per LICENSING.md).** On-chip mask ROM `rom250.bin`, 65536 bytes (= the `0xffff0000–0xffffffff` window), SHA-256 `3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf`. Off-chip IPLs `ipl_250.bin` (`0fc6e10d…`) and `IPL_C05.bin` (`9e814ba8…`). Full 16 MiB flash `bc250_clean.bin` (inside `bc250_clean.7z`). Provenance is the uploader's; board revision and acquisition path are **not yet recorded** and must be filled in before any claim is graded above `measured_on_supplied_image`.

**Question.** Identify the block that owns PSP-local AXI `0x03210000` on the Robin APU and the effect of the stock Boot ROM's 32-bit write to `+0x00` (observed at PC `0xffff0098`, value derived from the initial stack pointer; a read-modify-write at `+0x10` seen in static analysis).

**Verdict.** What the ROM *does* is now measured on the supplied image: at PC `0xffff0098` it stores `(initial_SP − 0xFC)` to `0x03210000`, then sets bit 4 of `0x03210010` via RMW. A corpus fact is also measured: the value is written **once and never read back** by the ROM or either IPL. That is *consistent with* the word being consumed by hardware (or by a later agent through silicon), but the corpus fact does not by itself prove hardware consumption — the silicon effect stays **open (#184)**. The leading reading (hardware latches an SRAM-block base; the `+0x10` bit is its paired control) is a **hypothesis**, not a measurement. The block is also still unnamed by any vendor source. Two things are nonetheless settled: the public map's applicability to Robin is refuted by an affirmative counterexample (F4), and the PSPEmu "stall at the `0x03210000` write" was a **misattribution** — in the emulated run the write is dropped by the model and the ROM still advances; the real early-init stall is a counter poll on `0x03200420` (see Resolution).

## Resolution (`measured_on_supplied_image` — static disasm + Unicorn emulation of the supplied `rom250.bin`)

Every grade below is capped at `measured_on_supplied_image`: the input is identified only by its length and SHA-256, its provenance is the uploader's, and the board and silicon revision are not recorded. The emulation runs are reproducible with [`emulate_reset.py`](../../experiments/psp-local-axi-probe/emulate_reset.py) on that image; their output is not committed.

All addresses are PSP-local; base `0xffff0000` for the mask ROM.

**R1 — the exact write (`measured_on_supplied_image`, disasm + emulated).** The reset handler at `0xffff0020` clears the general registers, invalidates the TLB and branch predictor through CP15, and zeroes SRAM. It then performs these accesses:

| PC | Action | Value |
|---|---|---|
| `0xffff008c` | sets the initial stack pointer from a literal | `0x0007effc` (top of SRAM) |
| `0xffff0094` | computes stack pointer − `0xFC` | `0x0007ef00` |
| `0xffff0098` | **32-bit store to `0x03210000`** (the write) | `0x0007ef00` |
| `0xffff00a0` | 32-bit read of `0x03210010` | (previous value) |
| `0xffff00a8` | **32-bit store to `0x03210010`** with bit 4 set (read-modify-write) | previous value OR `0x10` |

Emulation (Unicorn, SRAM `0..0x100000`, ROM at `0xffff0000`) reproduces exactly: `W 0x03210000 = 0x0007ef00`, then `R 0x03210010 = 0` / `W 0x03210010 = 0x10`.

**R2 — what the value is (`measured_on_supplied_image`).** `initial_SP = 0x0007effc` (literal @ `0xffff0184`), so the written value is `0x0007ef00` — a pointer to a **0xFC-byte (252-byte) region at the very top of PSP SRAM**, just under the stack top. The ROM next installs *lower* per-mode stacks (IRQ `0x78400`, Undef `0x78200`, Abort `0x78300`), leaving that top block reserved.

**R3 — the value is never read back in this corpus (`measured_on_supplied_image` corpus fact; consumption is an inference).** `0x03210000` appears at exactly one site in the whole mask ROM (the write) and at **zero** sites in either IPL (`ipl_250.bin`, `IPL_C05.bin`) by literal. `0x03210010` appears twice in the ROM: the early RMW, and again in a panic/`wfi` dead-end routine near `0xffffc05c` that **clears** the bit. Measured, then: nothing in ROM or IPL reads `0x03210000` back, and the `+0x10` bit is set on the reset path and cleared on the fault path. The further step — that the published pointer is therefore *latched/used by hardware*, and that the `+0x10` bit is an *enable/control* — is an **inference (hypothesis)**, not established by the trace; it is the open question in #184.

**R4 — the PSPEmu stall was downstream of the write (`measured_on_supplied_image`, in emulation).** With unmodeled MMIO returning 0 by default, the write to `0x03210000` is dropped by the model and the `0x03210010` RMW (read 0 → write `0x10`) does not change the emulated control flow (this is a statement about the emulated run, not about silicon). The actual early-init hang is the poll at `0xffff012c–0x0134`: it reads `0x03200420` and loops while the value is at most `0x4b0`, so it spins forever while an unmodeled counter reads 0. Modeling `0x03200420` as a free-running counter lets the ROM pass early init and reach PC `0xffff6540`; it then faults on the **next** unmapped access — a read of `0x0145d014` (an **SMN-aperture** register, `0x01000000–0x02ffffff`) at `0xffff025c`. That SMN read is the next rung-1→2 modeling target, not `0x03210000`.

**R5 — a second firmware stage writes within the same window (`source_claimed`, project address map).** The project's Robin PSP address map (`research/robin-psp-address-map`, `e40e7aa`, tracked in #184) was reported to record a **32-bit Trusted OS store at `0x03210018`**, from the readable **P3.00** tOS body reported as independently checked with Capstone/Thumb encodings. **That source is currently unavailable:** the branch was never published, and on 2026-12-28 commit `e40e7aa` was absent from both GitHub and the maintainer's main clone. The store cannot be checked from this repository until the commit is recovered or the P3.00 tOS body is examined again. If the report is right, it shows, with R1, only that the `0x0321_00xx` window is written by at least two stages: the mask ROM at `+0x00`/`+0x10`, and the P3.00 tOS at `+0x18`. Whether these offsets are fields of **one shared boot-context block**, or **distinct registers that merely share the window**, is **not established** — a shared-context reading remains a hypothesis, not a strengthened conclusion. (Recon's `bc250-r14` tOS body and its two x86 handoff files are a *separate* input whose presence and digests are unverified — see [PSP-HANDOFF-PREFLIGHT.md](../virt/PSP-HANDOFF-PREFLIGHT.md); they are not the source of this `+0x18` observation.) The SMU `+0x60/+0x64` accesses are in the **SMU-local** map, not this window; whether they share physical ownership with `0x0321_0000` is **unresolved** (#184).

**R6 — related advisory (`documented`, context only).** CVE-2026-74127 (GHSA-7g3h-59cw-27vf) lists Zen 1 and Zen+ as affected and Zen 2 as patched, with **no Robin-specific finding**. Robin is Zen 2-class, so it falls on the patched side; this is recorded as security-boundary context, not evidence about `0x03210000`.

**Off-chip mode cannot produce the reset-time comparison (`measured`, project).** Tested on both flash images: PSPEmu off-chip mode copies the 43,008-byte loader slot directly into emulated SRAM and reports **zero modeled flash reads** (comparator: `no_reads`). So the board's reset-time loader read can only be reproduced by an **on-chip** run that reaches the modeled flash device — which requires crossing the fabric and memory-controller bring-up (the later windows provisionally resemble PHY/DRAM, but that label is unconfirmed; see the experiment README and the register spec #183) with real device models.

**Interpretation of the block (`hypothesis`).** The leading hypothesis is that `0x03210000` is a hardware-owned boot register receiving the **base of a boot-ROM-reserved SRAM block** (0xFC bytes at the top of the boot stack), with the `0x03210010` bit-4 write as a **paired control of unproven function**. This is *consistent with* H1 (stack-related memory-control/SRAM register) and H2 (`+0x00` base, `+0x10` a paired control bit, same block), but neither is confirmed: the resolver is to find the hardware or stage that *reads* `0x0007ef00` or that is gated by the `+0x10` bit. Alternative readings (fault/crash-context area — the ROM's panic path also touches `0x03210010`; secure scratch; a handoff pointer) are not excluded. SMU `+0x60/+0x64` are **SMU-local**; shared physical ownership with this PSP-local window is unresolved (#184).

## Inputs and grades

Grades follow [PSP-BOOT-CHAIN.md](PSP-BOOT-CHAIN.md): `code_found` (code in a pinned tree performs/omits the step), `documented` (a pinned doc states it), `source_claimed` (a tool table or community report states it), `hypothesis` (inferred here).

| Source id | Pin | What it contributes |
|---|---|---|
| `eigenform-axi` | `eigenform/amdpsp-re` `docs/PSP_AXI.md` @ `220dab0` | The "public PSP AXI map". Lists `0x03210000` as an unnamed range start with no description; `0x03220000` SMN-aperture-config, `0x03230000` SYSHUB-aperture-config; `0x03000000–0x03ffffff` = MMIO registers; `0xffff0000–0xffffffff` = on-die mask ROM. Names no chip, revision, or source. |
| `eigenform-issue1` | `eigenform/amdpsp-re` issue #1 | Provenance request for the `0x03210000` entry. Closed "completed" 2026-11-24 with no answer and no source. |
| `pspemu-fork` | `cachenetics/PSPEmu` @ `02ec67b` | BC-250 PSP emulator fork. Device tree, BRSP generator, BC-250 extension notes. |
| `recon` | `cachenetics/recon` @ `803cde4` | BC-250 tOS/ABL static-analysis atlas and the `bc250-r14` recon profile. |
| `project-boot-evidence` | [ROBIN-BOOT-EVIDENCE.md](ROBIN-BOOT-EVIDENCE.md), [BOOT-FEASIBILITY.md](../virt/BOOT-FEASIBILITY.md) | This project's existing PSP boot-chain and feasibility records. |

## Findings

### F1 — The address is absent from every corpus (`code_found`)
`0x03210000` (and `+0x10`, `+0x60`, `+0x64`) appears in **none** of: `eigenform-axi` as a named/described entry; the `pspemu-fork` device tree; the `recon` atlas; or this project's `psp-boot-chain.json`, `robin-device-contract.json`, or `PSP-DIRECTORY-P3.00.md`. `+0x10/+0x60/+0x64` are not even listed in `eigenform-axi`.

### F2 — The fork does not model the block, so the write is unassigned (`code_found`)
`pspemu-fork` `psp-dev-mmio-unknown.c` hand-registers only `0x03006038`, `0x0301003c`, `0x030101c0`, `0x03200044`; `psp-dev-fuse.c` adds `0x03010104` and `0x3200050`; `psp-dev-status.c` adds `0x32000e8`. Nothing in `0x0321xxxx` is registered. Per `psp-iom.h` (`PSPEmuIoMgrMmioUnassignedSet` doc), unassigned reads return all-zero and writes are ignored-and-logged by default. Therefore the stock write to `0x03210000` is silently dropped, and a hypothetical read-back would return `0`. (An earlier draft proposed that a wrong read-back value steers the ROM into a wait/halt; R3/R4 supersede this — the ROM never reads `0x03210000`/`+0x10` back, and the measured early stall is the `0x03200420` counter poll, not this register.)

### F3 — The fork already models on-chip-BL handshakes the same way (`code_found`)
`psp-dev-mmio-unknown.c` returns crafted values so the ROM proceeds: `0x03006038` bit 0 is forced to 1 because "the on chip bootloader waits for bit 0 to go 1"; `0x030101c0` returns a value that disables signature verification in Zen2 off-chip bootloaders; `0x0301003c` gates debug output. This injection technique is the model for the **pre-flash handshake registers that the ROM *does* poll** (the SMN gates and fabric/command registers in the #183 spec) — log the access and return a value grounded in evidence, then observe whether the ROM advances. It is *not* applicable to `0x03210000` itself, which the ROM never reads back.

### F4 — BC-250 relocates PSP-local control blocks vs. the generic layout (`documented`, affirmative counterexample)
`pspemu-fork` `BC250-EXTENSIONS.md` records that the BC-250 tOS maps its interrupt controller at `0x032002b0`, not the standard `0x030103b0`, and the fork adds a **per-profile** INTC base for this reason. `psp-dev-doorbell.c` places the INTC region at `0x03200000 + (prio<<2)` with doorbell-enable `0x03200910` and EOI `0x032002b8`, from a BC-250 boot trace. Independently, `recon` `docs/spec.md` labels `0x03200000` as the **SMN aperture base** "every SMN-aware function" uses — a different meaning for the same base than the fork assigns.

**Consequence (`hypothesis`→ supported):** two of the pinned BC-250 reversers disagree on the semantics of `0x03200000`, and a known block (INTC) sits at a different address on BC-250 than on generic silicon. An unattributed single-label map entry (`eigenform-axi`'s `0x03210000`) therefore cannot be assumed to name BC-250's physical `0x03210000`. The "public map entry and the observed access are the same physical instance" hypothesis is not merely unconfirmed; it has a counterexample in the same address neighborhood.

### F5 — All public BC-250 PSP work starts above the mask-ROM floor (`code_found`)
`recon`'s `bc250-r14` profile is a **trusted-OS** target (`PSP_TOS_body_stripped.bin` at VA `0x0`, idle PC `0x20513e`), and `pspemu-fork`'s `psp-brsp.c` generates/injects a Boot ROM Service Page to stand in for on-chip ROM work. In `recon`'s atlas the mask ROM is consumed only as an API surface (`PspBootRomServices`: dies/socket/core enumeration, `data/atlas/bc250/psp_abl1_decoded_2026_05_24.json`). No public artifact executes the early mask-ROM path where `0x03210000` is written.

### F6 — Role of `0x03210000` (`hypothesis`, four supports, no contradiction)
Most likely an **early mask-ROM-only** register — plausibly SRAM/stack/window or fabric-aperture setup — because: (a) absent from an otherwise thorough tOS device map and SMN sweep across both cachenetics trees (F1, F5); (b) the BRSP-injection path explains why no later stage revisits it (F5); (c) it is adjacent to the aperture-config blocks `0x03220000`/`0x03230000` (`eigenform-axi`); (d) the written value derives from SP, i.e. it is software-computed by the ROM, consistent with a memory/window base rather than a hardware-latched status. Reset state and exact semantics remain unknown.

## Acceptance-test items

| Required | Status | Basis |
|---|---|---|
| Owning block name | **Still unnamed**; software *use* characterized, hardware *function* open (#184) | R2–R3 |
| Chip + silicon revision the source covers | **Robin mask ROM** `rom250.bin` (sha256 `3d77554f…`); board revision not yet recorded | R1 |
| Meaning + reset state of `+0x00` | Software meaning: **receives the `SP−0xFC` SRAM pointer** (`0x0007ef00`). Hardware meaning and reset state **unknown** (ROM writes before any read) | R1, R2 |
| Effect of stock write | **Measured on the supplied image (instruction effect)**: `0x03210000 ← 0x0007ef00`. Silicon effect open | R1 (disasm + emulated) |
| `+0x10` function + relation to `+0x00`/SRAM | **Measured on the supplied image**: the ROM sets bit 4 via RMW immediately after the `+0x00` write, and clears it on its fault path. Whether it **enables/controls** the `+0x00` base is a **hypothesis**, not established | R1, R3 |
| SMU `+0x60/+0x64` same physical block? | **SMU-local map**; shared physical ownership with PSP-local `0x0321_0000` **unresolved** (#184) | not in this window; `0x0321xxxx` is PSP-local MMIO (F4) |

## Boot ladder to a full cold boot (honest feasibility)

| Rung | State / blocker | What would unblock it |
|---|---|---|
| 0 | Mask ROM reset path writes `0x03210000`/`+0x10`; the strict PSPEmu observer stops at that first unassigned write by design (27 insns) | — |
| 1 | With `0x03200420` modeled as a counter the ROM **does not** stall at the `0x03210000` write (R4); it advances to the SMN + fabric/memory bring-up. That bring-up to the first flash read is the next emulation checkpoint (**register spec #183**). The silicon effect of `0x03210000`/`+0x10` is a **separate** open item (**#184**); the ROM never reads the value back, so the earlier "wrong read-back halts the ROM" theory is **withdrawn** | Register models for the SMN/fabric/memory sequence (#183), plus an authenticated mask-ROM + flash image on an authorized basis; neither firmware input is in this repo and ROM provenance is unverified (`project-boot-evidence`) |
| 2 | Bootloader (`0x01`) header undecodable (size `0xd1fea445`); verifying key unknown (no `0x00` in P3.00) | Trust anchor / key, or a deliberate study-only stub. **Trust boundary — not an authentic boot if verification is stubbed** |
| 3 | Secure OS (tOS) | Public cachenetics path starts *here*, via injected BRSP — it bypasses rungs 0–2 and is not a cold boot |
| 4 | SMU load — which of `0x08`/`0x12` runs is unknown (CAP-020) | Running SMU version/slot from a capture |
| 5 | ABLs → DRAM training → APOB | Native UMC/PHY register trace + a DRAM-training model; none public |
| 6 | x86 reset release expects PSP-placed, initialized DRAM at `0x9e02000` + AMD devices → BIOS PEI/DXE → Linux | SMU/PSP-mailbox/data-fabric/APOB device models + a QEMU machine (VIRT-002/003) |

**Two-path reality.** The authentic mask-ROM-up path is blocked immediately at rung 1 and again at rung 2. The cachenetics tOS-down path runs but injects the BRSP and (optionally) stubs verification, so it is a bounded study, not an authentic cold boot. A genuine full boot is a **physical-board** result (PLAT-001/FW-001), kept in a separate workstream, not an emulator result reachable from the public corpus.

## Next observations (superseding the earlier read-back sweep)

The earlier plan — sweep an injected read-back value at `0x03210000`/`+0x10` to find the word that advances the PC off `0xffff0098` — assumed the ROM stalled *at* that write. R1/R4 supersede that assumption (the ROM does not read the value back, and the stall is the `0x03200420` poll), so the read-back sweep is **withdrawn**. The companion probe is still useful for one thing: logging every unassigned access with width/value as the pre-flash register spec is built. Two separate open threads remain:

- **Emulation progress toward the first flash read (#183).** Model the SMN config/fuse reads, the `0x03200054` gate, the fabric-enumeration loop, the self-clearing command register and the memory-controller windows in order, until the ROM issues its first SMN flash read; that read is the hand-off to the SPI comparison (#176/#182). Requires the authenticated ROM + flash on an authorized basis.
- **Silicon effect of `0x03210000`/`+0x10` (#184).** Resolvable only by an applicable vendor/internal register definition, a cross-reference in related AMD PSP firmware, or a Robin hardware observation that shows what reads `0x0007ef00` or what the `+0x10` bit gates. JTAG is one possible hardware method; its availability on this part is unverified, so the smallest sufficient observation and the methods actually available are to be established in #184.

## Reproduce

1. Fetch `eigenform/amdpsp-re` @ `220dab0` and confirm `docs/PSP_AXI.md` lists `0x03210000` unnamed and names no chip; confirm issue #1 is closed with no answer.
2. Clone `cachenetics/PSPEmu` @ `02ec67b`; grep the tree for `0321` (no hits) and read the registered addresses in `psp-dev-mmio-unknown.c`, `psp-dev-fuse.c`, `psp-dev-status.c`, `psp-dev-doorbell.c`; read `BC250-EXTENSIONS.md` for the INTC relocation.
3. Clone `cachenetics/recon` @ `803cde4`; grep for `0321` (no hits); read `profiles/bc250-r14.json` and `docs/spec.md` line for `0x03200000`.

## Limits

- No claim here rests on Robin silicon or on executing an authenticated mask ROM. The fork findings are `code_found` about the *emulator*, not measurements of hardware.
- The cachenetics address labels are that project's reversing of BC-250 boards; they are `documented`/`source_claimed`, not reproduced here.
- F6 is a hypothesis. It is falsifiable by the rung-1 observation and must not be promoted without it.
