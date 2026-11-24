# Virtual Robin fidelity gates and go/no-go milestones (VIRT-010)

**Status:** a planning record built from merged artifacts at `b8a70bb`. Machine-readable gates: [`fidelity-gates.json`](fidelity-gates.json), validated by [`schemas/fidelity-gates.schema.json`](../../schemas/fidelity-gates.schema.json). Tests: [`tests/test_fidelity_gates.py`](../../tests/test_fidelity_gates.py). Ticket: [VIRT-010](https://github.com/zachshallbetter/bc250-platform/issues/107).

**No 1:1, cycle-accurate or hardware-fidelity claim is made.** The schema forbids one. A gate that needs a physical observation can be met only with calibration samples and separate held-out validation from a matching commissioned board. Source-only and synthetic evidence never promote such a gate. No board has been commissioned.

## Levels

| Level | Status | Meaning |
|---|---|---|
| L1 Configuration equivalence | **reached**, scoped to the BIOS P3.00 image | The virtual model holds the same configuration data as the image: setup menus and NVRAM defaults, PSP/BIOS directories and APCB memory configuration |
| L2 Interface equivalence | **partial** | Interfaces are contracted and a test PCI function is traced deterministically, but Robin's own registers and identity are not source-backed |
| L3 Behavioral equivalence | **not yet validated** (the target) | Only two isolated firmware modules execute; the boot chain, the driver and GPU execution do not |
| L4 Cycle and electrical | **out of scope** | Not a goal of the virtual model |

## Gates and evidence

Every gate lists the evidence it needs. A met or partial gate links merged artifacts, each pinned by path and SHA-256.

| Gate | Needs | Status | Evidence / blocker |
|---|---|---|---|
| G1.1 Setup menus, defaults and NVRAM decoded consistently | derived analysis | met | [BIOS-P3.00](../firmware/BIOS-P3.00.md), [stock profile](../../apps/bc250-cloud/python/profiles/stock-p3.00.json) |
| G1.2 PSP/BIOS directories inventoried and cross-checked | derived analysis | met | [PSP-DIRECTORY-P3.00](../firmware/PSP-DIRECTORY-P3.00.md) |
| G1.3 APCB memory configuration decoded | derived analysis | met | [memory-config.json](../firmware/memory-config.json) |
| G1.4 Settings traced to consuming code (context, not required) | derived analysis | partial | [SETTING-DEPENDENCIES](../firmware/SETTING-DEPENDENCIES.md) |
| G1.5 Image shown to be installed on a board (out of L1 scope) | physical observation | blocked on board | read-only dump or reported BIOS version (PLAT-001) |
| G2.1 Versioned interface contract | derived analysis | met | [robin-device-contract.json](robin-device-contract.json) |
| G2.2 Guest-driven PCI function with deterministic negatives | synthetic run | met | [edu spike trace](pci-spike/edu-spike-trace.json); test device, not Robin |
| G2.3 Deterministic, replayable bus traces | synthetic run | met | [edu replay](trace-replay/edu-replay.json) plus the negative records |
| G2.4 Peripheral/ACPI/power/SIO boundaries | derived analysis | partial | [peripheral-map.json](peripheral-map.json) |
| G2.5 Robin BARs and registers source-backed | specification or physical observation | not met | `gpu.bars` is unknown |
| G2.6 Robin PCI identity and IP discovery table | physical observation | blocked on board | community reports only |
| G3.1 Authentic firmware modules execute and match a static reference | emulated execution | partial | [VIRT-011](../firmware/VIRT-011-NCT6686D-EXEC.md), [VIRT-012](../firmware/VIRT-012-FANTUNING-EXEC.md), [CAP-019](../firmware/NCT6686D-BIOS-INIT.md) |
| G3.2 Authentic boot chain runs | emulated execution | not met | [boot-feasibility](boot-feasibility.json): PSP/SMU/ABL unsupported, host AGESA blocked |
| G3.3 amdgpu binds and initializes | emulated execution | not met | needs verified identity, discovery table and GPU firmware behavior |
| G3.4 gfx1013 instructions execute with checked results | emulated execution | not met | [gfx1013 feasibility](gfx1013-feasibility.json): decode only |
| G3.5 GPU output correct against a reference | physical observation | blocked on board | reference outputs |
| G3.6 Calibration and held-out validation | calibration and held-out samples | blocked on board | commissioned, fingerprinted BC-250 |
| G4.1 and G4.2 Cycle timing, electrical | physical observation | out of scope | none |

G3.2 and G3.4 link their feasibility reports as the negative finding behind the status, not as evidence of being met.

To mark G3.6 met, link artifacts of kinds `calibration_samples` and `held_out_validation` with separate paths and SHA-256 digests and the same commissioned board's `board_fingerprint`. Evidence review still checks the underlying samples and verifies that the held-out data was reserved for validation.

How a board run and a virtual run of the same scenario are compared is defined by [VIRT-013's paired comparison contract](parity/PAIRED-COMPARISON.md): a stock reference profile, per-observation `exact`, `allowed_difference` and `not_compared` rules, and `match`, `mismatch`, `incomplete` and `inadmissible` verdicts. Its comparator promotes no gate; a board-capture match is an input to this review, not a substitute for it.

## Reporting categories (kept separate)

| Category | Status | Evidence |
|---|---|---|
| Basic QEMU Linux boot | met | [VIRT-001 manifest](qemu-baseline/generic-qemu-manifest.json) |
| Synthetic PCI emulation | met | VIRT-003 trace, VIRT-005 replay |
| Authentic firmware execution | partial | two PEIMs in isolation; the boot chain does not run |
| Working GPU commands | not met | nothing executed |
| Independent physical validation | not met | no board commissioned |

## Negative experiments

The four VIRT-005 negative records are recorded as negative experiments, with their diagnostic codes:
- missing device: `DEVICE_MISSING`, `DEVICE_NOT_ENUMERATED`;
- unsupported register: `NOT_ALLOWLISTED`;
- invalid transition: `INVALID_TRANSITION`;
- malformed fixture: `MALFORMED_REQUEST`.

Each record still validates against the bus-trace schema, so recording a negative result does not weaken trace integrity. A test enforces this.

**Workbench surfacing.** The contract is that a view lists each negative experiment with its record, codes and schema-valid status, without changing any trace hash or simulated state. `GET /v1/fidelity` and the workbench's **Fidelity gates** panel now do this. They show levels, gates with evidence links, report categories and milestones from a bundled copy of this record (`apps/bc250-cloud/python/data/virt/`). Each negative record is bundled too and checked against its pinned SHA-256 at start-up. The record now says `workbench_surfacing: implemented`.

## Go/no-go milestones

| Milestone | Decision | Justified by |
|---|---|---|
| M1 Broad generic QEMU platform with allowlisted test devices | go | existing source evidence |
| M2 Isolated authentic PEIM execution against modeled peripherals | go | existing source evidence (runnable_isolated modules only) |
| M3 Authentic boot chain beyond isolated PEIMs | blocked | physical board (boot trace) plus a lawful execution path per stage |
| M4 Robin GPU PCI function with source-backed BARs/registers | blocked | physical board or a pinned register specification |
| M5 amdgpu probe | no-go | physical board (needs M4, discovery table, GPU firmware behavior) |
| M6 Functional gfx1013 interpreter | blocked | specification: a pinned RDNA1 semantics reference (VIRT-006 stage B) |
| M7 Super I/O EC program execution | blocked | ROM: the `SIO1_R` image (FW-001) |
| M8 Real-frame / compute-output correctness | no-go | physical board |
| M9 Cycle-accurate or electrical model | no-go | out of scope |

## How the tests keep this honest

- **Linked evidence.** A met or partial gate without linked evidence is rejected, and so is a link to an unknown artifact.
- **Pinned hashes.** Every artifact must exist at its pinned SHA-256. If a cited file changes, the test fails until the gates citing it are reviewed and re-pinned.
- **Physical gates.** A gate needing physical evidence cannot be met from source, synthetic or emulated evidence. Negative records alone cannot meet a gate.
- **Level consistency.** A level is "reached" only if every in-scope gate is met, so L2 or L3 cannot be marked reached today. An out-of-scope level has only out-of-scope gates.
- **Overclaims.** Claims of 1:1, cycle-accurate or hardware fidelity fail the schema. A "go" milestone must rest on existing evidence.

## Limits

- This is a summary of merged artifacts. It adds no new measurement.
- Every physical gate stays blocked until a board is commissioned (PLAT-001).
