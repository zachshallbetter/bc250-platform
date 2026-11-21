# BC-250 digital twin — feasibility and engineering plan

![Digital twin architecture](assets/digital-twin.svg)

> **Status: research / early importer only.** This is not a functioning BC-250 machine emulator and must not be used to certify electrical safety, firmware recovery, silicon capability or GPU driver correctness.

## Why simulate?

Most engineering work should not require manipulating the actual board. A digital twin could validate agent permissions, experiment manifests, service state transitions, OS integration, fault injection, rollback logic and synthetic driver interfaces before any approved hardware run.

## Model fidelity contract

| Layer | Starting fidelity | What it can demonstrate | What it cannot demonstrate |
|:--|:--|:--|:--|
| Data/reference model | Real component placements, partial metadata | Geometry and provenance handling | Net continuity absent from uploaded export |
| Control states | Synthetic deterministic finite-state machines | Software correctness under designed failures | Actual voltage/timing/power sequence |
| Platform interface | Synthetic ACPI/SMU/PCI fixtures, eventual QEMU | OS/client contract and timeout handling | Real PSP, SMU or AMDGPU semantics |
| GPU/VCN model | Future selected trace/command models | Limited algorithmic behavior | Hardware decode or shader execution correctness |
| Hardware-calibrated twin | Future trace comparison | Fit to measured behavior | Unobserved behavior and universality |

## Proposed modules

```text
source registry + user-provided GenCAD
          |
          v
read-only importer ---> geometry / placements ---> provenance registry
          |                     |
          +--> explicit unknown nets / incomplete export
                                |
experiment manifest --> controller policy --> simulation backend
                                       |          |
                                       |          +--> synthetic board power/fan/flash
                                       |          +--> ACPI / SMU / PCI fixture responses
                                       |          +--> faults, logs, simulated rollback
                                       +--> approved physical runner (future)
                                                  |
                                      normalized evidence comparator
```

These are design targets, **not** implemented components. A power-good failure or fan tach dropout can be modeled without asserting that those exact events are wired as assumed on the reference board.

## First iteration: Hardware Reference Model v0.1

1. Preserve original source hash and import status. Check truncation and missing sections before parsing component relationships.
2. Parse `$HEADER`, `$BOARD`, `$SHAPES`, `$COMPONENTS` and `$DEVICES` with structured errors and fixture coverage. Do not infer missing pins or nets.
3. When a complete, authorized source is available, add `$SIGNALS`/`NODE` parsing with orphan/duplicate validation; never infer power supply safety from a net name.
4. Produce a reviewable board topology view with selected connectors and evidence status.
5. Specify a deterministic power/reset/fan/flash state machine using *original synthetic fixtures*; label physical timings as unknown.
6. Build a comparison API that grades trace matches and discrepancies, even before real hardware is available.

### Existing code

- [Read-only GenCAD importer](../tools/gencad.py)
- [Synthetic fixture](../fixtures/minimal.gcad)
- [Importer unit tests](../tests/test_gencad.py)
- [Hardware source manifest](../research/board/sources.json)

The importer currently reports section inventory, source hash, geometry/shape/component counts and incomplete-file errors. It **does not yet** implement a complete connectivity graph or QEMU virtual device.

### Validation gates

| Gate | Success condition |
|:--|:--|
| Ingestion | Exact SHA-256, file size, section presence and parse anomalies recorded |
| Completeness | Missing `$SIGNALS` and EOF truncation reported as blockers |
| Synthetic correctness | Known fixture parses and malformed fixture is rejected |
| Electrical evidence | Only net relationships from a verified complete file plus board revision checks |
| Runtime safety | Model tests cannot trigger real MMIO, SMBus, flashing or power adjustments |
| Hardware calibration | Read-only physical traces distinguish reproduction from model claims |

## Inputs still missing

- Complete net-bearing GenCAD file with assessed redistribution rights
- Detailed power sequencing and actual fan/power-good voltage levels
- Controlled captures from exact reference firmware and PCB revision
- Meaningful verified SMU/VCN command responses and AMDGPU fault traces
- Independent recovery mechanism prior to unattended risky experiments

This plan deliberately does **not** introduce SIM issues or GitHub project boards yet. It establishes evidence and design boundaries for the next refinement discussion.
