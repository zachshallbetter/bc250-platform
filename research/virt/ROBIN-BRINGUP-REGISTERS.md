# Robin pre-flash bring-up register specification

**Ticket:** [#183](https://github.com/zachshallbetter/bc250-platform/issues/183) (VIRT-014 follow-up) · parent [#170](https://github.com/zachshallbetter/bc250-platform/issues/170) · reset-to-loader [#176](https://github.com/zachshallbetter/bc250-platform/issues/176) · silicon semantics [#184](https://github.com/zachshallbetter/bc250-platform/issues/184)
**Data:** [`robin-bringup-registers.json`](robin-bringup-registers.json), validated by [`schemas/robin-bringup-registers.schema.json`](../../schemas/robin-bringup-registers.schema.json) and [`tests/test_robin_bringup_registers.py`](../../tests/test_robin_bringup_registers.py) (offline; reads no firmware).

## Status and provenance (read first)

This is a **source-qualified specification**, not a measurement pass. Every program counter and register address below is **transcribed from [PR #181](https://github.com/zachshallbetter/bc250-platform/pull/181)'s recorded Unicorn-harness runs** of a user-supplied `rom250.bin` (SHA-256 `3d77554f…431d3bf`) performed in a prior session, and from pinned public sources. **The ROM binary is not in this workspace; nothing here was re-disassembled or re-executed in the session that wrote this file.** Reproduction requires the authenticated mask ROM and flash image on an authorized basis (kept out of Git per [LICENSING.md](../../docs/LICENSING.md)).

Grades follow the project vocabulary ([PSP-BOOT-CHAIN.md](../firmware/PSP-BOOT-CHAIN.md)): `code_found`, `documented`, `source_claimed`, `hypothesis`. **"Unknown" is a valid entry** and is recorded explicitly (as `null` fields and `unresolved` text) rather than omitted. No emulator result earns an `authentic_gate`; that requires a physical instruction-level trace ([EVIDENCE-CONTRACT.md](../../docs/EVIDENCE-CONTRACT.md)), which is a separate supervised workstream — **this spec proposes no hardware action.**

## Goal, stated backward from flash discovery

The milestone (#176) is the mask ROM's **first on-chip flash read** — the EFS/`$PSP` probe that hands off to the SPI read-order comparison (#182). Working backward from that read:

1. The ROM locates the firmware by reading the **EFS** (flash `0x820000`, probe address `0xff820000`) and then the **`$PSP` directory** (flash `0x8e0000`); layout from [CAP-021](../firmware/psp-boot-chain.json). The BIOS directory is at `0xab0000`.
2. It reaches flash **over SMN, not a direct window.** In the `cachenetics/PSPEmu` Zen2 profile the flash device sits at SMN `0x44000000` (16 MiB banked), SPI control at SMN `0x02dc4000`, bank control at `0x02dc405c` (`psp-dev-flash.c`). *These are the fork's addresses; their correspondence to Robin silicon is unconfirmed (`code_found` about the fork).*
3. To route a read there, the ROM programs an **SMN aperture** via the config block at `0x03220000` (named SMN-aperture-config by `eigenform-axi`, `documented`).
4. Reaching the aperture-config step requires crossing the **fabric, PLL and memory-controller bring-up** below — the registers the ROM polls on the way. Each is the prerequisite for the next; the first flash read is the last link.

So the prerequisite chain is: reset → early-init counter/status → SMN config/fuse reads → handshake gate → fabric enumeration → PLL-lock → **self-clearing command register (the current wall)** → memory-controller/PHY window → SMN aperture-config → **first flash read**.

## Register table (prerequisites for the first flash read)

All registers are PSP-side (ARM core). Address spaces: `psp_local_mmio` = `0x03xxxxxx`, `smn` = `0x01xxxxxx–0x02xxxxxx`, `mask_rom` = `0xffffxxxx`, flash via SMN = `0x44000000`. Full records (width, modeled response, evidence basis) are in the JSON; this table is the summary.

| PC | Space | Effective addr | Seq / poll | Grade | Prereq? | Open |
|---|---|---|---|---|---|---|
| `0xffff0098` | psp_local_mmio | `0x03210000` | store `SP−0xFC`; never read back | code_found (write) | no | **silicon effect #184** |
| `0xffff00a0` | psp_local_mmio | `0x03210010` | RMW set bit 4 (cleared on fault path) | code_found (write) | no | bit role = hypothesis (#184) |
| `0xffff012c` | psp_local_mmio | `0x03200420` | poll until `> 0x4b0` | code_found | yes | counter rate/width unknown |
| *(not recorded)* | psp_local_mmio | `0x0300000c` | read; loops back if zero | hypothesis | yes | exact poll site unknown |
| `0xffff025c` | smn | `0x0145d014` | read once → written unchanged to PSP-local `0x03200050` (`0xffff0264`) | hypothesis | yes | value and `0x03200050` role unknown |
| *(not recorded)* | smn | `0x0145a32c`,`0x0145e000`,`0x0145a300`,`0x01025034`,`0x0145d3b8`,`0x0145d3c0` | reads; some polled | hypothesis | yes | per-address roles unpinned |
| `0xffff06ec` | psp_local_mmio | `0x03200054` | gate on bit 0 (skips `0xffff0708`) | hypothesis | yes | real gate state unknown |
| `0xffff0708` | smn | `0x0145e000` | wait-for-set bit 0 (gated path; polled gate under both classifiers; modeled by `SettlingReadyRegister`) | hypothesis | yes | settling behavior unknown; no-injection run stalls here |
| `0xffff0fc4` | smn | `0x01025034` (+tables `0xffff7218`/`0xffff7760`) | enum loop; bits 1,8; per-entry bit 1 | hypothesis | yes | table contents unmodeled |
| *(not recorded)* | smn | `0x0145b26c`,`0x0145ba14`,`0x0145f964` | PLL-lock polls, bit 8 | hypothesis | yes | lock timing unknown |
| `0xffff6700` | unknown | `r5+0x38` | loop, wait-for-set bit 0 | hypothesis | yes | **r5 base unidentified** |
| `0xffff1a6c` | unknown | *(not recorded)* | further poll | hypothesis | yes | target/condition unrecorded |
| `0xffff4f38` | smn | `r4+0x400` (`0x01046000`/`0x01a00000` window) | **write 1, wait bit 0 to CLEAR** | code_found | yes | **self-clearing; r4 base unknown** |
| *(not recorded)* | smn | `0x01046000`/`0x01a00000` windows | dense driving (~10M accesses) | hypothesis | yes | **provisional PHY/DRAM; identity + translation open** |
| *(not recorded)* | psp_local_mmio | `0x03220000` | byte writes `0x90,0x91,…` | documented | yes | aperture translation unmodeled |
| *(n/a)* | flash_via_smn | `0x44000000` | first flash read (EFS/`$PSP`) | code_found (fork) | yes | **not reached from on-chip path** |

### The structural wall (`0xffff4f38`)

| PC | Access | Effect |
|---|---|---|
| `0xffff4f34` | 32-bit write of `1` to `base + 0x400` | starts the command (kick) |
| `0xffff4f38`–`0xffff4f40` | 32-bit read of `base + 0x400`, test bit 0, branch back while set | waits for bit 0 to **clear** (self-clearing command register) |

The base register value is not modeled; it points into the `0x01046000`/`0x01a00000` window.

This register's polarity is **wait-for-clear**, the opposite of the earlier PLL/fabric **wait-for-set** polls (`0x01025034` bit 8, the `0x0145…` lock reads). A single blanket injected value cannot satisfy both (wait-for-set needs all-ones, wait-for-clear needs zero). This is the measured reason **bit-forcing cannot drive the bring-up** and a faithful busy-then-clear model is required.

## Scaffold assumptions (travel with every checkpoint)

The lightweight harness models what the real devices would otherwise supply. Each is a **scaffold assumption, not a measurement**, and must be cited with any checkpoint derived under it:

- SRAM mapped flat `0x0–0x100000`, mask ROM at `0xffff0000` (`hypothesis`).
- `0x03200420` → free-running counter, `+0x40` per read (`hypothesis`).
- `0x0300000c` → returns `1` (`hypothesis`).
- SMN reads → `0` unless injected (`hypothesis`); the ROM stores several, so a wrong value can mis-steer later logic undetected.
- Any unmodeled access stops the run (this defines the "first unsupported response" at each rung) (`code_found`).
- The strict `cachenetics/PSPEmu` observer stops at the first unassigned local write after **27** instructions — a stricter baseline than the Unicorn harness (`code_found`).

## Checkpoints reached (with budgets)

| Checkpoint | Harness | Reached | Budget | First unsupported response |
|---|---|---|---|---|
| strict-reset | PSPEmu strict observer | first unassigned write | (stops there) | unassigned local write (27 insns) |
| early-init | `emulate_reset.py` | PC `0xffff6540` | 50,000 | SMN read `0x0145d014` @ `0xffff025c` |
| fabric | `emulate_bringup.py` | PC `0xffff1a6c` | 2,000,000 | next unmodeled fabric/command register |
| forced-advance wall | `emulate_bringup.py` + blanket poll-breaker | PC `0xffff4f38` | 2,000,000 | self-clearing register (wait-for-clear) that blanket injection cannot pass |
| no-injection bring-up (2026-11-25) | `emulate_bringup.py`, no injections | PC `0xffff0708` | 2,000,000 | none: budget exhausted in the SMN `0x0145e000` bit-0 wait |

## Prioritized implementation + test plan

Smallest device behavior first, to reach the first SMN flash read (the #176/#182 hand-off):

| P | Model | Unblocks | Grade | Status |
|---|---|---|---|---|
| P1 | `0x03200420` counter + `0x0300000c` nonzero | early init → first SMN read | code_found (counter) | **model implemented + tested** |
| P2 | SMN config/fuse block (`0x0145…`, `0x01025034`) as value-returning stubs, grounded in recon atlas labels; mark stored vs polled | fabric inputs | hypothesis | specified |
| P3 | `0x03200054` bit-0 gate + paired SMN `0x0145e000` wait; test both paths, don't force the gate | pre-fabric handshake | hypothesis | **wait-for-set model implemented + tested** (`SettlingReadyRegister`); discriminator run pending (see Next experiment) |
| P4 | Fabric enum tables (`0xffff7218`/`0xffff7760`) + per-die layout; PLL-lock polls (`0x0145b26c`/`0x0145ba14`/`0x0145f964` bit 8); `0xffff6700` `[r5+0x38]` loop | fabric/PLL bring-up | hypothesis | specified |
| P5 | Self-clearing command register `[r4+0x400]` (busy-then-clear); identify `r4` | the wall at `0xffff4f38` | code_found | **model implemented + tested** (`r4` base pending) |
| P6 | Identify + model `0x01046000`/`0x01a00000` memory-controller/PHY window; establish identity + aperture translation **before** labeling it PHY/DRAM | pre-aperture bring-up | hypothesis | blocked on identity |
| P7 | `0x03220000` SMN-aperture translation + flash device (`0x44000000` / SPI `0x02dc4000` / bank `0x02dc405c`) | first flash read → #176/#182 | documented + code_found | specified |

**Device models (implemented now).** The poll-polarity contracts are implemented dependency-free in [`robin_bringup_devices.py`](robin_bringup_devices.py) and unit-tested in [`tests/test_robin_bringup_devices.py`](../../tests/test_robin_bringup_devices.py) (20 cases), one per polarity the ROM uses:
- `FreeRunningCounter` — wait-for-value (`0x03200420 > 0x4b0`), with the stuck-counter stall;
- `SelfClearingCommandRegister` — wait-for-clear (`0xffff4f38` kick + busy-then-clear), with never-completing and re-arm;
- `SettlingReadyRegister` — wait-for-set (`0x0145e000` bit 0 at `0xffff0708`), self-settle, trigger-gated (`arm()` on the paired `0x03200050` program) and never-settles (the observed stall);

plus `poll_until` and an executable assertion that no blanket constant satisfies both a wait-for-set and a wait-for-clear poll. Each model's *poll polarity* is `code_found`; a model's *timing/trigger* (when the bit sets) is `hypothesis`, labelled on the model. These validate the state machines **in isolation**; confirming they advance the real ROM is ROM-gated.

**Per-register advance tests (pending).** Tests that assert the ROM advances from one recorded PC to the next under a modeled response need the authenticated ROM, so they are gated on authorized input availability. The other offline check that runs now is the schema/provenance test above.

## Costs, reported separately

Two routes reach a first Robin flash trace; they differ by an order of magnitude and are **not interchangeable** as evidence.

- **Route 1 — off-chip / tOS mode (cheap).** The fork loads boot stages straight from the flash directory and emits `--spi-flash-trace`, **skipping** the early-ROM bring-up above. Cost: wiring the fork's off-chip invocation + one comparator run. **Blocked on inputs:** the Robin tOS body plus BRSP/handoff files behind the recon `bc250-r14` profile, which were not uploaded (see [PSP-HANDOFF-PREFLIGHT.md](PSP-HANDOFF-PREFLIGHT.md)).
- **Route 2 — faithful on-chip model (large).** Build the P2–P7 device models above. Cost: a sub-project; P6 (memory-controller/PHY identity) is the dominant unknown. Its only end-to-end validator is still the SPI read-order comparison.

**What a matching flash trace would and would not prove.** It would validate the **access sequence** only. It would **not** validate the `0x03210000` silicon effect (#184) or the fabric/PLL handshakes (all `hypothesis`). And because PSPEmu groups adjacent reads into synthetic packets, length mismatches against the board reference may be packet boundaries, not divergences — compare normalized byte-address order (`--ignore-packet-boundaries`), and treat the board captures' unverified reset alignment as a known comparison limit (reference landmark: 12,000 agreeing reads, first loader-slot overlap at read 10,648).

## Evidence check and blockers (2026-11-25 pass, toward #176)

Working this spec toward the reset-to-loader milestone surfaced two hard limits that bound what can advance offline right now:

- **The SMN config/fuse block cannot be grounded from public sources.** The `cachenetics/recon` named-SMN atlas (`data/atlas/bc250/smn-registers.json` @ `803cde4`, 48 entries) names **none** of the ROM's pre-flash SMN addresses (`0x0145xxxx`), and recon documents **no SMN aperture / PSP-local-to-SMN translation**. So the first behaviour the ROM faults on past the current scaffold (the SMN reads at `0xffff025c` onward) is **blocked on evidence** — faithful return values need the ROM's own consumption trace or a vendor/internal register map. This is the precise missing definition for P2.
- **Execution was blocked without the ROM** in that pass. The ROM was re-supplied locally the same day; see the local run below. A `--spi-flash-trace` export still needs the PSPEmu fork path.

**First-implementable determination (step 3).** Of the behaviours ahead of the scaffold, the SMN block (P2) is first in execution order but has no public evidence; the first with **`code_found`** evidence is the **self-clearing command register** (P5, `0xffff4f38`) — its busy-then-clear contract is fixed by the recorded `str`/`ldr`/`tst #1`/`bne` sequence. Reaching the first flash read still requires the SMN values (P2, ROM trace) and the memory-controller window identity (P6), so modeling P5 alone does not clear the wall; it is the one register whose faithful model is fully specified now.

**The next experiment is pre-built.** The ROM-gated question "is each SMN read a *stored identity* or a *polled gate*?" is answered by [`bringup_analysis.py`](bringup_analysis.py) (`SmnConsumptionClassifier`, tested in [`tests/test_bringup_analysis.py`](../../tests/test_bringup_analysis.py)): feed it every SMN read, memory write and memory read from a stock-ROM run and it classifies each address (stored-identity / polled-gate / stored-unread / read-once), handling zero-value ambiguity and overwrites. So when the ROM is supplied, the experiment reduces to running the reset with the P1/P5 device models wired in and piping the event stream through this classifier — no new analysis code needed.

**#184 stays tracked alongside.** None of the above changes the `0x03210000` silicon effect, which remains open in #184.

## Local run with SMN consumption logging (2026-11-25, #176)

**Input.** `rom250.bin`, 65,536 bytes, SHA-256 `3d77554f…431d3bf` (matches), from the git-ignored `firmware-dumps/` folder. Acquisition: private researcher correspondence ([PSP-ROM-INTAKE.md](PSP-ROM-INTAKE.md), #175). Board revision, silicon revision and capture scope: **not recorded** by the sender. **Host:** macOS arm64, Python 3.13.18, Unicorn 2.1.3 (the `requirements-dev.txt` pin), Capstone 5.0.7. **Outputs:** [`runs/2026-11-25-virt-176/`](../../experiments/psp-local-axi-probe/runs/2026-11-25-virt-176/) (PCs, addresses and values only; no firmware bytes or disassembly).

**Reproducibility.** Each harness ran twice with the fixed budgets (50,000 and 2,000,000). Both pairs produced byte-identical stdout, and the two bring-up JSON records are identical.

| Harness | Exit | Reached | First unsupported access |
|---|---|---|---|
| `emulate_reset.py` | 0 | SMN read at PC `0xffff025c` | SMN read `0x0145d014` (as specified) |
| `emulate_bringup.py`, no injections | 1 | PC `0xffff0708` (666,517 iterations) | none; budget exhausted in the `0x0145e000` bit-0 wait |

**SMN consumption.** `emulate_bringup.py` now logs every SMN read with its PC and value, and follows each read through registers, RAM stores, reloads, compares and conditional branches (`RegisterTaintTracker` in [`bringup_analysis.py`](bringup_analysis.py)). The value-match `SmnConsumptionClassifier` runs on the same stream. No read value is forced. Every SMN read returns the scaffold's `0`, so value matching cannot link any store (`ambiguous_zero`). The register dataflow still classifies all three reached addresses:

| SMN addr | Read PC(s) | Reads | Value | Dataflow role | Evidence |
|---|---|---|---|---|---|
| `0x0145d014` | `0xffff025c` | 1 | `0` | forwarded to I/O | written unchanged to PSP-local `0x03200050` at `0xffff0264`; no RAM store, compare or branch |
| `0x0145a32c` | `0xffff02a8` | 1 | `0` | read-modify-write | five stores back to `0x0145a32c` (`0xffff02b8`–`0xffff02e4`); no compare or branch |
| `0x0145e000` | `0xffff0708` | 666,517 | `0` | **polled gate** | compared at `0xffff070c`, branch back at `0xffff0710` while bit 0 is clear |

So in the no-injection path **none of the reached SMN reads is a stored identity**. `0x0145d014` was described above as "stored into a boot-info struct". The dataflow shows that it is forwarded to a PSP-local register instead. `0x0145e000` is a wait-for-set gate. The ROM reaches it because `0x03200054` bit 0 reads `0` in the scaffold. `0x0145a300`, `0x01025034`, `0x0145d3b8` and `0x0145d3c0` are not reached without forcing a value, so they stay unclassified.

**Limits.** Everything here is emulated, under the scaffold assumptions above, and holds the grade `hypothesis`. The dataflow over-approximates: ALU results inherit the union of their source taints, and conditional instructions merge taint. A matching board trace is still required for any `authentic_gate`. The next step needs evidence for one of two values: the real state of `0x03200054` bit 0, or the settling behavior of `0x0145e000` bit 0. Neither is injected here. #184 (`0x03210000`) is unaffected.

## Next experiment (toward #176): discriminate the `0x0145e000` stall

The 2026-11-25 run stalls in the `0x0145e000` bit-0 wait at `0xffff0708`. The ROM reaches that wait only because, in the scaffold, `0x03200054` bit 0 reads `0` at the `0xffff06ec` gate. Two hypotheses fit, and a single pair of injection runs discriminates them. The harness already takes `0xADDR=0xVAL` read-back injections, so **no new harness code is needed** — but each run needs the ROM, so it is done locally (the ROM is not in this session) and the outputs recorded under `experiments/psp-local-axi-probe/runs/<date>-virt-176-gate/`.

| Run | Injection | Hypothesis tested |
|---|---|---|
| A | `emulate_bringup.py <rom> 0x03200054=0x1` | `0x03200054` bit 0 is really set → the ROM takes the `0xffff06ec` skip and never reaches `0xffff0708` |
| B | `emulate_bringup.py <rom> 0x0145e000=0x1` | `0x0145e000` bit 0 settles to set → the ROM passes the `0xffff0708` wait |

Discriminator = the next PC / first-unsupported access each run reaches:
- **Only A advances** → the real path is the skip; model `0x03200054` bit 0 as set and treat `0x0145e000` as a path the scaffold wrongly enters.
- **Only B advances** → the ROM is meant to wait here; keep `SettlingReadyRegister` for `0x0145e000`, and test the trigger-gated variant (`arm()` on the `0x03200050` program the ROM does just before) against a self-settle variant.
- **Both advance to the same PC** → the gate and the wait are one handshake; record the shared next target.
- **Neither advances** → a further dependency; record the new stall and its PC.

Each injected value is a **scaffold assumption**, not evidence of the hardware; a matching board SPI trace is still required for any `authentic_gate`. Whichever branch wins, the result selects the P4 target (fabric enumeration at `0xffff0fc4`) or surfaces the next unmodeled register before it.

## Open questions

- Exact PCs for the `0x0300000c` poll and for each SMN config/fuse read are not recorded (needs re-disassembly with the ROM).
- The `r4` base (`0xffff4f38`) and `r5` base (`0xffff6700`) are unidentified.
- The `0x01046000`/`0x01a00000` window's identity is unconfirmed (provisional PHY/DRAM).
- The `0x03220000` → `0x44000000` aperture translation is not modeled.
- The fork flash addresses are the fork's; Robin correspondence is unconfirmed.

## Reproduce

Requires the authenticated mask ROM + flash on an authorized basis; neither is in this repo.

```sh
python3 -I experiments/psp-local-axi-probe/emulate_reset.py <rom250.bin>
python3 -I experiments/psp-local-axi-probe/emulate_bringup.py <rom250.bin> [0xADDR=0xVAL,...]
```

Offline (no firmware): `python -m unittest tests.test_robin_bringup_registers`.
