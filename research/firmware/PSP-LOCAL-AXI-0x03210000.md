# PSP-local AXI 0x03210000: boot-ROM write — source-qualified finding

**Status:** PARTIALLY RESOLVED. The write's *content* and its place in the boot sequence are **measured** from the Robin mask ROM (Resolution section). The register's *effect on silicon* — what hardware does with the published pointer and the `+0x10` enable bit — is **OPEN**: it cannot be settled by ROM disassembly or functional emulation (the ROM never reads `0x03210000` back, so emulation returns no constraint on it), and needs a silicon/JTAG observation. F1–F6 are retained below as public-source context. Ticket: [VIRT-014](https://github.com/zachshallbetter/bc250-platform/issues/170). Companion probe + reproducer: [`experiments/psp-local-axi-probe/`](../../experiments/psp-local-axi-probe/).

**Artifacts (user-supplied; kept out of Git per LICENSING.md).** On-chip mask ROM `rom250.bin`, 65536 bytes (= the `0xffff0000–0xffffffff` window), SHA-256 `3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf`. Off-chip IPLs `ipl_250.bin` (`0fc6e10d…`) and `IPL_C05.bin` (`9e814ba8…`). Full 16 MiB flash `bc250_clean.bin` (inside `bc250_clean.7z`). Provenance is the uploader's; board revision and acquisition path are **not yet recorded** and must be filled in before any claim is graded above `measured_on_supplied_image`.

**Question.** Identify the block that owns PSP-local AXI `0x03210000` on the Robin APU and the effect of the stock Boot ROM's 32-bit write to `+0x00` (observed at PC `0xffff0098`, value derived from the initial stack pointer; a read-modify-write at `+0x10` seen in static analysis).

**Verdict.** What the ROM *does* is now measured: at PC `0xffff0098` it stores `(initial_SP − 0xFC)` to `0x03210000`, then sets bit 4 of `0x03210010` via RMW. The register is written **once and never read back by the ROM** → hardware-consumed. What that means **on silicon is still open** — the leading reading (hardware latches an SRAM-block base; `+0x10` bit 4 enables it) is a hypothesis, not a measurement, because nothing in ROM or IPL reads the value back to constrain it. The block is also still unnamed by any vendor source. Two things are nonetheless settled: the public map's applicability to Robin is refuted by an affirmative counterexample (F4), and the PSPEmu "stall at the `0x03210000` write" was a **misattribution** — the write is dropped harmlessly; the real early-init stall is a counter poll on `0x03200420` (see Resolution).

## Resolution (measured — static disasm + Unicorn emulation of `rom250.bin`)

All addresses are PSP-local; base `0xffff0000` for the mask ROM.

**R1 — the exact write (`measured`, disasm + emulated).** The reset handler at `0xffff0020` clears GPRs, invalidates TLB (`mcr p15,0,r0,c8,c7,0`) and branch predictor (`c7,c5,6`), runs an SRAM zero loop, then:

```
0xffff008c  ldr sp, [=0x0007effc]     ; initial SP = top of SRAM
0xffff0090  ldr r0, [=0x03210000]
0xffff0094  sub r1, sp, #0xfc         ; r1 = SP - 0xFC = 0x0007ef00
0xffff0098  str r1, [r0]              ; 0x03210000 <- 0x0007ef00   *** the write ***
0xffff009c  ldr r0, [=0x03210010]
0xffff00a0  ldr r1, [r0]
0xffff00a4  orr r1, r1, #0x10         ; set bit 4
0xffff00a8  str r1, [r0]              ; 0x03210010 <- (prev | 0x10)  *** the RMW ***
```

Emulation (Unicorn, SRAM `0..0x100000`, ROM at `0xffff0000`) reproduces exactly: `W 0x03210000 = 0x0007ef00`, then `R 0x03210010 = 0` / `W 0x03210010 = 0x10`.

**R2 — what the value is (`measured`).** `initial_SP = 0x0007effc` (literal @ `0xffff0184`), so the written value is `0x0007ef00` — a pointer to a **0xFC-byte (252-byte) region at the very top of PSP SRAM**, just under the stack top. The ROM next installs *lower* per-mode stacks (IRQ `0x78400`, Undef `0x78200`, Abort `0x78300`), leaving that top block reserved.

**R3 — it is hardware-consumed, not software-consumed (`measured`).** `0x03210000` appears at exactly one site in the whole mask ROM (the write) and at **zero** sites in either IPL (`ipl_250.bin`, `IPL_C05.bin`) by literal. `0x03210010` appears twice in the ROM: the early RMW, and again in a panic/`wfi` dead-end routine near `0xffffc05c`. So nothing in ROM or IPL reads `0x03210000` back → the published pointer is latched/used by hardware (or by a later agent through silicon), and `0x03210010` bit 4 is a control/enable the ROM also touches on its fault path.

**R4 — the PSPEmu stall was downstream of the write (`measured`).** With unmodeled MMIO returning 0 by default, the write to `0x03210000` is dropped and the `0x03210010` RMW (read 0 → write `0x10`) is harmless. The actual early-init hang is the poll at `0xffff012c–0x0134` (`ldr r2,[0x03200420]; cmp r2,#0x4b0; bls`), which spins forever while an unmodeled counter reads 0. Modeling `0x03200420` as a free-running counter lets the ROM pass early init and reach PC `0xffff6540`; it then faults on the **next** unmapped access — a read of `0x0145d014` (an **SMN-aperture** register, `0x01000000–0x02ffffff`) at `0xffff025c`. That SMN read is the next rung-1→2 modeling target, not `0x03210000`.

**R5 — cross-stage use of the block (`source_claimed`, project address map).** The project's Robin PSP address map (`research/robin-psp-address-map`, `e40e7aa`) records a **Trusted OS store at `0x03210018`**. Combined with R1, the `0x0321_0000` block is touched across boot stages: mask ROM writes `+0x00` (SP−0xFC pointer) and `+0x10` (bit 4), and the tOS writes `+0x18`. This is consistent with a persistent boot-context/control block shared ROM→tOS, and strengthens (does not prove) the "boot-scratch/handoff" reading. Offsets `+0x60/+0x64` remain unobserved.

**R6 — related advisory (`documented`, context only).** CVE-2026-74127 (GHSA-7g3h-59cw-27vf) lists Zen 1 and Zen+ as affected and Zen 2 as patched, with **no Robin-specific finding**. Robin is Zen 2-class, so it falls on the patched side; this is recorded as security-boundary context, not evidence about `0x03210000`.

**Off-chip mode cannot produce the reset-time comparison (`measured`, project).** Tested on both flash images: PSPEmu off-chip mode copies the 43,008-byte loader slot directly into emulated SRAM and reports **zero modeled flash reads** (comparator: `no_reads`). So the board's reset-time loader read can only be reproduced by an **on-chip** run that reaches the modeled flash device — which requires crossing the fabric/PHY/DRAM bring-up with real device models (see the experiment README).

**Interpretation of the block (`hypothesis`, strongly supported).** `0x03210000` is a hardware-owned boot register that latches the **base of a boot-ROM-reserved SRAM block** (0xFC bytes at the top of the boot stack), with `0x03210010` bit 4 as its paired control/enable. This satisfies H1 (stack-related memory-control/SRAM register) and H2 (`+0x00` base, `+0x10` enable, same block) directly. The precise role of the 0xFC block — fault/crash-context area (the ROM's panic path also writes `0x03210010`), secure scratch, or x86/SMU-handoff pointer — is not yet proven; the resolver is to find the hardware/stage that *reads* `0x0007ef00`. SMU `+0x60/+0x64`: still unaddressed by this path and in a different (SMN) space; unconfirmed.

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
`pspemu-fork` `psp-dev-mmio-unknown.c` hand-registers only `0x03006038`, `0x0301003c`, `0x030101c0`, `0x03200044`; `psp-dev-fuse.c` adds `0x03010104` and `0x3200050`; `psp-dev-status.c` adds `0x32000e8`. Nothing in `0x0321xxxx` is registered. Per `psp-iom.h` (`PSPEmuIoMgrMmioUnassignedSet` doc), unassigned reads return all-zero and writes are ignored-and-logged by default. Therefore the stock write to `0x03210000` is silently dropped, and any later **read-back** of `0x03210000`/`+0x10` returns `0` — the probable cause of the stall before the SPI reads (a wrong read-back value steering the ROM into a wait/halt), not the write itself.

### F3 — The fork already models on-chip-BL handshakes the same way (`code_found`)
`psp-dev-mmio-unknown.c` returns crafted values so the ROM proceeds: `0x03006038` bit 0 is forced to 1 because "the on chip bootloader waits for bit 0 to go 1"; `0x030101c0` returns a value that disables signature verification in Zen2 off-chip bootloaders; `0x0301003c` gates debug output. This is the exact instrument needed for `0x03210000`: log the access and inject a return value, then observe whether the ROM advances.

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
| Owning block name | **Still unnamed**, function characterized | R2–R3: HW-owned boot register latching an SRAM-block base |
| Chip + silicon revision the source covers | **Robin mask ROM** `rom250.bin` (sha256 `3d77554f…`); board revision not yet recorded | R1 |
| Meaning + reset state of `+0x00` | Meaning: **receives `SP−0xFC` SRAM pointer** (`0x0007ef00`). Reset state **unknown** (ROM writes before any read) | R1, R2 |
| Effect of stock write | **Measured**: `0x03210000 ← 0x0007ef00` | R1 (disasm + emulated) |
| `+0x10` function + relation to `+0x00`/SRAM | **Measured**: RMW sets bit 4; same block, written immediately after `+0x00`; consistent with enable/control for the `+0x00` base | R1, R3 |
| SMU `+0x60/+0x64` same physical block? | **Unaddressed by this path; likely different (SMN) space** | not touched in reset path; `0x0321xxxx` is PSP-local MMIO (F4) |

## Boot ladder to a full cold boot (honest feasibility)

| Rung | State / blocker | What would unblock it |
|---|---|---|
| 0 (current) | Mask ROM runs ~27 insns, writes `0x03210000`, stalls before SPI | — |
| 1 | `0x03210000`/`+0x10` semantics unknown; read-back returns 0 and steers ROM to halt (F2) | Native read-back trace **or** empirical probe (companion experiment). Needs an authenticated mask-ROM binary + flash image — neither in this repo; provenance of any mask ROM is unverified (`project-boot-evidence`) |
| 2 | Bootloader (`0x01`) header undecodable (size `0xd1fea445`); verifying key unknown (no `0x00` in P3.00) | Trust anchor / key, or a deliberate study-only stub. **Trust boundary — not an authentic boot if verification is stubbed** |
| 3 | Secure OS (tOS) | Public cachenetics path starts *here*, via injected BRSP — it bypasses rungs 0–2 and is not a cold boot |
| 4 | SMU load — which of `0x08`/`0x12` runs is unknown (CAP-020) | Running SMU version/slot from a capture |
| 5 | ABLs → DRAM training → APOB | Native UMC/PHY register trace + a DRAM-training model; none public |
| 6 | x86 reset release expects PSP-placed, initialized DRAM at `0x9e02000` + AMD devices → BIOS PEI/DXE → Linux | SMU/PSP-mailbox/data-fabric/APOB device models + a QEMU machine (VIRT-002/003) |

**Two-path reality.** The authentic mask-ROM-up path is blocked immediately at rung 1 and again at rung 2. The cachenetics tOS-down path runs but injects the BRSP and (optionally) stubs verification, so it is a bounded study, not an authentic cold boot. A genuine full boot is a **physical-board** result (PLAT-001/FW-001), kept in a separate workstream, not an emulator result reachable from the public corpus.

## Next observation that resolves rung 1

Run the stock mask ROM with the unassigned-MMIO probe (companion experiment) to (1) log every stray access with width/value and (2) sweep the injected read-back value at `0x03210000`/`+0x10`. The resolving datum: the return value, if any, that makes the ROM advance from PC `0xffff0098` to its first SPI read at the EFS probe address. That value's structure (e.g. an address-shaped word echoing the SP-derived write) would confirm or refute F6. This requires inputs this repo does not hold; the probe is written so it is ready the moment they are supplied on an authorized basis.

## Reproduce

1. Fetch `eigenform/amdpsp-re` @ `220dab0` and confirm `docs/PSP_AXI.md` lists `0x03210000` unnamed and names no chip; confirm issue #1 is closed with no answer.
2. Clone `cachenetics/PSPEmu` @ `02ec67b`; grep the tree for `0321` (no hits) and read the registered addresses in `psp-dev-mmio-unknown.c`, `psp-dev-fuse.c`, `psp-dev-status.c`, `psp-dev-doorbell.c`; read `BC250-EXTENSIONS.md` for the INTC relocation.
3. Clone `cachenetics/recon` @ `803cde4`; grep for `0321` (no hits); read `profiles/bc250-r14.json` and `docs/spec.md` line for `0x03200000`.

## Limits

- No claim here rests on Robin silicon or on executing an authenticated mask ROM. The fork findings are `code_found` about the *emulator*, not measurements of hardware.
- The cachenetics address labels are that project's reversing of BC-250 boards; they are `documented`/`source_claimed`, not reproduced here.
- F6 is a hypothesis. It is falsifiable by the rung-1 observation and must not be promoted without it.
