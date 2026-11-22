# BC-250 digital twin — feasibility and engineering plan

![Digital twin architecture](assets/digital-twin.svg)

> **Status: validated source-level netlist plus input-driven L0 synthetic state machine and Rust headless counterpart.** This is not a functioning BC-250 machine emulator and must not be used to certify electrical safety, firmware recovery, silicon capability or GPU driver correctness.

## Why simulate?

Most engineering work should not require manipulating the actual board. A digital twin could validate agent permissions, experiment manifests, service state transitions, OS integration, fault injection, rollback logic and synthetic driver interfaces before any approved hardware run.

## Model fidelity contract

| Layer | Starting fidelity | What it can demonstrate | What it cannot demonstrate |
|:--|:--|:--|:--|
| Data/reference model | Complete uploaded GenCAD source graph, internally validated | Source-level geometry and 1,446 nets / 9,617 node memberships | Voltage, function, power sequencing and actual PCB match unverified |
| Control states | Executable synthetic power/fan state machine with fault overrides | Missing faults and virtual timeouts produce failed assertions | Actual voltage/timing/power sequence |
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
3. Use the complete privately archived GenCAD to parse `$SIGNALS`/`NODE` records with orphan/duplicate validation; never infer power supply safety from a net name.
4. Produce a reviewable board topology view with selected connectors and evidence status.
5. Extend the implemented deterministic synthetic **power/fan** state machine to reset/flash when independently evidenced; label every physical time and voltage unknown.
6. Build a comparison API that grades trace matches and discrepancies, even before real hardware is available.

### Existing code

- [Read-only GenCAD importer](../tools/gencad.py)
- [Synthetic fixture](../fixtures/minimal.gcad)
- [Importer unit tests](../tests/test_gencad.py)
- [Hardware source manifest](../research/board/sources.json)

The importer now validates a read-only source-level component/pin/net connectivity graph, including orphan and duplicate checks, and handles the complete privately archived export. It **does not** provide electrically validated wiring, a calibrated state model, or a QEMU virtual device.

### Validation gates

| Gate | Success condition |
|:--|:--|
| Ingestion | Exact SHA-256, file size, section presence and parse anomalies recorded |
| Completeness | Missing `$SIGNALS`, malformed node references and EOF truncation reported as blockers (original partial upload remains an intentionally failing specimen) |
| Synthetic correctness | Known fixture parses and malformed fixture is rejected |
| Electrical evidence | Only net relationships from a verified complete file plus board revision checks |
| Runtime safety | Model tests cannot trigger real MMIO, SMBus, flashing or power adjustments |
| Hardware calibration | Read-only physical traces distinguish reproduction from model claims |

## First executable simulation vertical slice

A small **simulation-only L0 runner** now exists in [`tools/sim_experiment.py`](../tools/sim_experiment.py). It takes a JSON manifest, performs JSON Schema 2020-12 validation and fail-closed target/permission checks, runs an allowlisted synthetic scenario, and emits JSON evidence.

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python tools/sim_experiment.py experiments/examples/nominal-boot.json
python tools/sim_experiment.py experiments/examples/fan-tach-loss.json
python tools/sim_experiment.py experiments/examples/power-good-timeout.json
```

All three examples use virtual ticks and are **invented test scenarios**, not board-calibrated firmware or electrical behavior. The runner rejects unknown commands/fields, unknown scenarios, elevated permissions, physical target environments, untrusted approval IDs and unexpected success criteria. It never opens a hardware device, executes arbitrary manifest commands, or calls a host command. The CLI uses exclusive creation for the optional evidence output filename; that is not a tamper-proof artifact registry.

**Proof currently possible:** schema conformance, deterministic traces, synthetic error handling, proof that the runner's declared contract stays simulation-only, and result-format validation. **Not proved:** safe physical wiring, real-time deadlines, actual GPU/SMU/VCN commands, an authenticated controller, immutable logs, independent recovery, or calibrated state-machine fidelity.

The fixture source revision is **declared by the manifest**, not automatically verified against a Git commit. The result records a simulator file SHA-256 and trace digest and is explicitly labeled `MODEL_ONLY`. These limits must remain visible in dashboards, issues and future API clients.

See [experiment schema](../schemas/experiment.schema.json), [evidence schema](../schemas/evidence.schema.json), [runner tests](../tests/test_sim_experiment.py), and the [example manifests](../experiments/examples/).

## Firmware configuration input

The cloud workbench loads reviewed exports of real BIOS setup menus (see [Cloud workbench](CLOUD-WORKBENCH.md#firmware-setup-model) and [BIOS P3.00 findings](../research/firmware/BIOS-P3.00.md)). They give the twin authentic configuration data: questions, defaults, visibility rules and variable layout. They do not yet drive the synthetic boot model. CAP-018 traces which firmware code reads selected settings ([setting dependencies](../research/firmware/SETTING-DEPENDENCIES.md)); no link is measured, so none changes simulated state.

Boot progress in the cloud workbench's `simulate()` follows the [PSP boot-chain model](../research/firmware/PSP-BOOT-CHAIN.md) (CAP-021). It no longer emits the fictional `firmware_fixture_ready`, `sio_fixture_ready`, `training_fixture_completed` and `apu_ready` events. Each `boot_stage_modeled` event cites a stage, its graded entries, interfaces and incoming edges, and any unknown edges. Order among unordered stages is labelled arbitrary. No event satisfies an authentic-boot gate. Since `python-control-v0.4` (LAB-014), every event, `final_state` value and modeled assertion carries a `basis` label. Boot outcomes cite the stages that justify them, and the rest are labeled synthetic, source-claim or model-rule ([details](CLOUD-WORKBENCH.md)). `observed_assertions` is a deprecated alias of `modeled_assertions`. The SMU-load stage additionally cites the [SMU model](../research/firmware/SMU-MODEL.md) (CAP-020): its firmware entries, mailbox interfaces and kernel-mapped messages with evidence grades, and `messages_sent: 0`; this vocabulary is `python-control-v0.3`. The L0 runner and the paused Rust models keep their own events (see the next section).

## Runner and Rust model status

Decided under LAB-014 ([#121](https://github.com/zachshallbetter/bc250-platform/issues/121)). The workbench's `simulate()` in `apps/bc250-cloud/python/server.py` is the only model that follows the evidence-cited boot vocabulary.

| Model | Status | Event vocabulary |
|---|---|---|
| `tools/sim_experiment.py` (L0 experiment runner) | Active, kept as a **separate legacy power/fan fixture**. It still validates manifests and backs the evidence-envelope tests and CI smoke runs | Seven fixed power, fan, safety and `boot ready` events. It emits no boot-stage events. Its `ready` marks the end of this state machine, not firmware execution. Every report carries a limitation line that says so |
| `crates/bc250-sim` with `bc250ctl` | **Paused**: neither the Dockerfile nor CI builds it | The same seven events as the runner. `tests/test_rust_parity.py` compares the two only where cargo is installed |
| `apps/bc250-cloud/src/model.rs` (Rust port of the workbench) | **Paused**: not built or deployed | Still emits the retired workbench events (`firmware_fixture_ready`, `sio_fixture_ready`, `training_fixture_completed`, `apu_ready`) and has no boot-chain citations. Do not revive it without porting those citations |

Why a legacy fixture instead of parity:
- The runner's scenarios (nominal boot, fan-tach loss, power-good timeout) are a subset of the workbench's six, and it models no boot stages.
- Matching the workbench vocabulary would change the runner's traces. Its Rust parity partner would then have to change too, and Rust is paused.

The runner rejects any event outside its vocabulary. [`tests/test_sim_vocabulary.py`](../tests/test_sim_vocabulary.py) pins that boundary:
- the runner emits only its seven events, and none of the workbench boot-stage or retired names;
- `crates/bc250-sim` emits the same seven events, checked statically without cargo;
- the scenario names the runner shares with the workbench do not imply identical traces;
- this section stays in step with `model.rs`.

## Inputs still missing

- Redistribution permission and physical board-revision match for the now-available complete GenCAD file
- Detailed power sequencing and actual fan/power-good voltage levels
- Controlled captures from exact reference firmware and PCB revision
- Meaningful verified SMU/VCN command responses and AMDGPU fault traces
- Independent recovery mechanism prior to unattended risky experiments

This plan deliberately does **not** introduce SIM issues or GitHub project boards yet. It establishes evidence and design boundaries for the next refinement discussion.


## Full netlist importer progress

The expanded read-only analyzer now parses 1,446 signals and 9,617 nodes from the complete user-uploaded GenCAD and checks each membership against declared component/shape pins. No structural errors were found. It supports targeted `--component` and `--net` inspection and synthetic integrity tests. Do not infer power sequencing, safe GPIO operation, firmware behavior, or connector voltage from net labels. See [connectivity findings](../research/board/CONNECTIVITY-REPORT.md).


## State-driven simulator v0.2

The [Python reference runner](../tools/sim_experiment.py) now computes virtual state transitions, supports optional bounded synthetic `simulation_inputs.fault` and `simulation_inputs.fault_tick`, calculates actual observations independently of expected criteria, and records missing assertions on failure. Existing nominal boot/fan tach/power-good fixtures remain. An injected `none` fault for a fan-loss expectation **fails** rather than replaying an expected successful shutdown. `timeout_seconds` is treated as a virtual tick budget, **not real time**, hardware interrupt latency, or a watchdog bound.

The [Rust workspace](../Cargo.toml) includes `bc250-core` (headless typed source classifications and input/scene states), `bc250-sim` (matching synthetic transitions) and `bc250ctl` (offline CLI). Cross-language comparison tests exist, but Rust build/parity success is **pending toolchain/CI verification**, not an achieved capability. Rust is paused; see [Runner and Rust model status](#runner-and-rust-model-status). [Evidence axes](EVIDENCE-CONTRACT.md) prevent synthetic runs from being labeled physically supported.

```bash
python tools/sim_experiment.py experiments/examples/nominal-boot.json
python tools/sim_experiment.py experiments/examples/fan-tach-loss.json
python tools/sim_experiment.py experiments/examples/power-good-timeout.json
cargo test --workspace --all-targets
cargo run -p bc250ctl -- simulate fan_tach_loss
```

This is a small **original synthetic model**, not a silicon-accurate virtual BC-250, a QEMU virtual PCI device, a firmware emulator, an immutable artifact registry or a physical recovery test.


## Typed source graph export (offline)

Use the [read-only parser](../tools/gencad.py) with `--graph --strict` to emit a full component/net JSON interchange validated by [board-graph.schema.json](../schemas/board-graph.schema.json). The exporter refuses malformed inputs and explicitly sets `physical_electrical_validation=false`. `NC` remains a no-connect grouping and must never be interpreted as a shared net. Save the full graph privately alongside the source; no exported proprietary CAD or full derived graph is committed here.

```bash
python tools/gencad.py path/to/privately-stored-complete.cad --graph --strict --output /private/output.json
```
