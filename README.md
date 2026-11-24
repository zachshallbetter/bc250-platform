## Cloud workbench (Python-first)

The first **synthetic, browser-accessible engineering workbench** is deployed on Railway: [Open BC-250 workbench](https://bc250-cloud-production.up.railway.app/). It exposes six bounded virtual scenarios, source-variant inspection, traces, and a mock console-scene replay. This is L0 **MODEL_ONLY**; no real BC-250, firmware, GPU, media, or unsafe operations are connected. Railway reports successful deployment and eight passing Docker build tests; browser accessibility is not independently verified from this environment.

**Language choice:** Python is the active cloud runtime and Docker build; Rust remains paused and is not in the cloud/CI build path. See [cloud workbench operations](docs/CLOUD-WORKBENCH.md).

<div align="center">

# BC-250 Platform Enablement

**Recover capability. Verify behavior. Publish evidence.**

A safety-first Linux platform and autonomous engineering research program for repurposed AMD BC-250 hardware.

![BC-250 project architecture](docs/assets/platform-overview.svg)

[![Status: early research](https://img.shields.io/badge/status-early%20research-386b7c)](docs/OVERVIEW.md)
[![Backlog: 175](https://img.shields.io/badge/backlog-175-44546b)](backlog/issues.json)
[![Hardware: unverified](https://img.shields.io/badge/hardware-unverified-a87934)](docs/SAFETY.md)
[![Simulator: synthetic prototype](https://img.shields.io/badge/digital%20twin-synthetic%20prototype-536e8d)](docs/SIMULATION.md)

[**Overview**](docs/OVERVIEW.md) · [**Digital twin**](docs/SIMULATION.md) · [**Architecture**](docs/ARCHITECTURE.md) · [**Roadmap**](docs/ROADMAP.md) · [**Backlog**](backlog/issues.json) · [**Safety**](docs/SAFETY.md)

</div>

---

> [!IMPORTANT]
> **This repository documents planning and early engineering tooling, not proven BC-250 hardware unlocks.** No VCN, ROCm, GPU reset, PS5-compatible runtime, autonomous recovery, or firmware modification has been validated on our own reference board. Community results and simulated results are never treated as independent hardware verification.

## 🎯 Mission

Turn unusual, partially supported AMD BC-250 boards into:

| Experience | Capability | Engineering outcome |
|:--|:--|:--|
| 🎮 **Living-room console** | Bazzite, Steam, controller-first UX, video/audio, low-noise power profiles | Stable, recoverable everyday gaming |
| 🧠 **GPU compute platform** | Vulkan, experimental HIP/ROCm, GFX1013 tooling, local AI | Measurable, numerically correct workloads |
| 🔧 **Hardware research platform** | ACPI, SMU, GDDR6, GPU recovery, firmware interfaces, VCN | Evidence-backed capability discoveries |
| 🤖 **Autonomous engineering lab** | Agent proposals, constrained experiments, approvals, trace analysis | Reproducible and supervised research |
| 🕹️ **Console compatibility research** | Open test fixtures, independent runtime studies, original TV UI | Clear feasibility evidence, not promises |

**GTA VI is a speculative, legally and technically gated stretch target**, not a supported game, release commitment, or a reason to distribute Sony software, keys, game binaries, or SDK material.

## 📊 At a glance

| Program data | State |
|:--|--:|
| Canonical backlog items | **175** |
| Technical workstreams | **12** |
| Filed open issues | **89** |
| Backlog-only items | **66** |
| Engineering references cataloged | **9** |
| Active GitHub Projects | **None — grouping deferred** |

All 175 backlog items are currently marked `planned`. Each has planning dependencies, a provisional L0–L3 risk tier, an execution stage, and an evidence-based definition of done. [Review the program audit](docs/REVIEW-2026-11-21.md) and [work ownership](docs/WORK-OWNERSHIP.md).

## 🧩 System architecture

![Simulation versus physical hardware](docs/assets/digital-twin.svg)

| Layer | Responsibility | Implementation status |
|:--|:--|:--|
| **Off-device controller** | Agent research, builds, permissions, audit trail | Designed; not yet an operating controller |
| **Stable BC-250 OS** | Steam/TV use and known-good operation | Not validated on reference board |
| **Experimental BC-250 OS** | Approved driver/firmware tests | Recovery and isolation unproven |
| **Digital twin** | Synthetic board, firmware-interface and fault tests | Complete GenCAD net parser + deterministic L0 synthetic state machine, with original Rust parity scaffold |
| **Evidence registry** | Compare source claims, simulated output and real traces | Schema/policy design in progress |

**No automated high-risk hardware operations are authorized by documentation.** See [AGENTS.md](AGENTS.md), [security](SECURITY.md), and the [L0–L3 safety policy](docs/SAFETY.md).

## 🗺️ Hardware reference study

![What our uploaded boardview contains](docs/assets/board-data.svg)

A user-provided GenCAD export of an ASRock BC-250 board is now preserved in the private **BC250 Research** Library folder, with a recorded SHA-256 and analysis report. The original upload was **partial**, but a subsequent **complete GenCAD was supplied and validated for internal consistency**:

| Evidence | Extracted from uploaded file |
|:--|--:|
| Complete file size | **1,923,019 bytes** (initial partial: 1,627,673) |
| Complete file lines | **80,813** (initial partial: 65,478) |
| Component placements / footprint shapes | **2,163 / 2,163** |
| Shape pins | **9,617** |
| Electrical nets / nodes in complete upload | **1,446 / 9,617** |

The **earlier partial copy** ends inside `$DEVICES` and has no `$SIGNALS` section. The **new complete copy** contains `$SIGNALS` and `$ENDSIGNALS`, and all 9,617 node references pass structural validation. These are **file-internal connectivity observations, not an electrically verified wiring guide or confirmed physical board revision**. See [connectivity report](research/board/CONNECTIVITY-REPORT.md).

| Interface | Research focus |
|:--|:--|
| 🔌 J1000 / J2000 / J2001 | Power inputs, indicators, power-good behavior |
| 🌬️ J4003 / CPU_FAN1 | Tachometer/PWM fan control |
| 💾 J4004 / BIOS_A1 | BIOS SPI interface and potential recovery |
| 📟 UIO1 / I2C_HEADER1 | Super I/O and possible PMBus diagnostics |
| 🧪 TPMS1 / J2 | LPC and debug footprints |

> [!CAUTION]
> These labels are research leads, **not an electrical assembly guide**. Never short PGD, attach SPI programming hardware, probe rails, or connect power based solely on third-party pinouts. Verify silkscreen, component revision, voltage and protection independently.

**Read:** [Illustrated overview](docs/OVERVIEW.md) · [Board reconnaissance](research/board/RECONNAISSANCE.md) · [Source registry](research/board/sources.json) · [Connector inventory](research/board/connectors.json).

## 🧰 One instrumented UI — laboratory to living room

**Build the finished game/media experience inside the engineering workbench, not separately from it.** The Rust-first platform will share typed scenes, state and actions between an instrumented lab preview and the controller-first fullscreen interface. Hardware exploration, synthetic experiments, trace replay, profiling and test fixtures attach to the very same scene components used in the product. **Rendering modes never grant hardware authority**; LAB policy and independently reviewed hardware gates remain mandatory.

| Runtime surface | Purpose |
|:--|:--|
| 🔬 Workbench | Inspect components/nets, author synthetic experiments, visualize provenance and compare traces |
| 🎮 TV console | Present the same original, tested game/media scenes without engineering panels |
| 🧪 Embedded preview | Run and replay actual product scenes inside the lab with focus/error/performance instrumentation |
| 🛡️ Recovery | A minimal independent path, not coupled to experimental UI or privileged features |

**Current state:** Rust headless core, synthetic board model, semantic input/scene replay and Cargo workspace committed. The actual native GUI renderer, embedded preview, TV compositor and media integration are **not implemented or physically verified**. [Full UI architecture](docs/UI-PLATFORM.md) · [Technology decision](docs/decisions/ADR-001-RUST-UI-PLATFORM.md) · [Implementation tickets](docs/UI-TICKETS.md).

## 🧪 Current progress

| Work | Current proof | Status |
|:--|:--|:--|
| Research charter and engineering governance | Docs, safety policy, roadmap | ✅ Documented |
| Refined engineering backlog | Unique IDs, reviewed dependency graph | ✅ Documented |
| GenCAD source preservation | Source hash + Library archival | ✅ Archived privately |
| Read-only GenCAD inspector | [Python parser](tools/gencad.py), [synthetic tests](tests/test_gencad.py) | 🛠️ Initial code |
| BIOS image profiler and setup-menu model | [P3.00 findings](research/firmware/BIOS-P3.00.md), [extractor](tools/bios_profile.py), workbench BIOS panel (CAP-016) | 🛠️ Initial code; menus decoded, hardware effect of settings unverified |
| NCT6686D BIOS-side initialization | [Findings](research/firmware/NCT6686D-BIOS-INIT.md), [static recovery tool](tools/sio_init.py) (CAP-019) | 🛠️ Initial code; Super I/O writes and fan curves recovered from the image, unverified on a board |
| NCT6686D BIOS init executed against a virtual Super I/O | [Findings](research/firmware/VIRT-011-NCT6686D-EXEC.md), [sandboxed runner](tools/sio_exec.py) (VIRT-011) | 🛠️ Initial code; BIOS `NCT6686DPeiInit` emulated against a modeled Super I/O, trace matches CAP-019's 45 table entries; no hardware evidence |
| BIOS fan tuning executed against a virtual Super I/O | [Findings](research/firmware/VIRT-012-FANTUNING-EXEC.md), [sandboxed runner](tools/sio_exec.py) (VIRT-012) | 🛠️ Initial code; BIOS `FanTuningPei` emulated with a Setup fixture behind the PEI variable service; curve writes follow CAP-019 for 7 of 8 Setup variants, one refinement explained; no hardware evidence, not safe limits |
| Setting-to-consumer trace | [Findings](research/firmware/SETTING-DEPENDENCIES.md), [static tracer](tools/setting_deps.py), [schema](schemas/setting-dependency.schema.json) (CAP-018) | 🛠️ Initial code; reads located in firmware code, no effect measured |
| Virtual board peripheral map | [Findings](research/virt/PERIPHERAL-MAP.md), [map](research/virt/peripheral-map.json), [checker and source-only Super I/O fixture](tools/virt_peripherals.py) (VIRT-008) | 🛠️ Initial code; 18 devices and 57 dependency edges from cited sources, four hardware conflicts kept unresolved, nothing measured |
| Paired physical/virtual comparison | [Contract](research/virt/parity/PAIRED-COMPARISON.md), [comparator](tools/parity_compare.py) (VIRT-013) | 🛠️ Initial code; stock P3.00 reference profile and enumeration scenario, exercised only with synthetic and community inputs; no board capture, nothing promoted |
| Real board commissioning | Power/thermal validation | ⏳ Not yet verified |
| Simulation-only experiment runner | Deterministic nominal boot, fan-tach loss and power-good timeout | 🛠️ Initial code; no physical behavior verified |
| GPU/ROCm/VCN compatibility | Correctness/driver tests on our board | 🔬 Research |
| PS5-compatible execution | Independently verified test workloads | 🔬 Research |

## 🔎 Hardware fingerprint before installation

The proposed [hardware compatibility check](docs/HARDWARE-CHECK.md) is the **first commissioning/setup gate**: an unpowered human inspection of the PCB revision, flash chip markings, connectors, PSU arrangement and cooling, followed **only after independent electrical clearance** by a constrained software inventory. It compares each observed detail against **both the GenCAD and community alternatives**, retains the evidence and generates a conservative install *candidate*.

| Result | Setup behavior |
|:--|:--|
| Verified GenCAD part | Record exact source/profile and continue only through approved steps |
| Verified community variant | Preserve alternate chip specification; prefer compatible conservative software |
| Unknown or new variant | Flag and collect evidence; disable unsupported hardware-specific configuration |
| Safety-critical disagreement | Block affected powered/electrical steps until independent resolution |

The [fingerprint JSON schema](schemas/board-fingerprint.schema.json) and [synthetic uninspected example](fixtures/board-fingerprint.example.json) are implemented for offline validation. **There is no automatic hardware probe, installer wizard or power-on authorization yet.**

## 🧭 Next engineering deliverable

**Hardware Reference Model v0.1** — a source-provenance-aware importer, reliable incomplete-file detection, geometry/connector inventory, and synthetic control-state fixtures.

1. Confirm source identity and obtain an authorized complete `$SIGNALS` export.
2. Extend the read-only importer, keeping every unknown explicit.
3. Introduce a deterministic, isolated power/fan/reset/flash behavioral model.
4. Establish trace comparison before sending any real low-level probe to a BC-250.
5. Keep simulation milestones separate from claims of hardware functionality.

Run the first offline synthetic scenarios with `python -m pip install -r requirements-dev.txt`, then `python -m unittest discover -s tests -v` and `python tools/sim_experiment.py experiments/examples/nominal-boot.json`. See the [digital twin design](docs/SIMULATION.md) for the model's fidelity limits, current test contract and remaining hardware calibration work. No SIM tickets or GitHub Projects have been created yet.

## 📚 Documentation

| Topic | Starting point |
|:--|:--|
| **Full visual program overview** | [docs/OVERVIEW.md](docs/OVERVIEW.md) |
| **Digital twin and simulator design** | [docs/SIMULATION.md](docs/SIMULATION.md) |
| Charter and priorities | [PROJECT](docs/PROJECT.md) · [ROADMAP](docs/ROADMAP.md) |
| System architecture | [ARCHITECTURE](docs/ARCHITECTURE.md) |
| Safety and experiments | [SAFETY](docs/SAFETY.md) · [AGENTS](AGENTS.md) |
| Capability evidence | [CAPABILITY-EVIDENCE](docs/CAPABILITY-EVIDENCE.md) · [CAPABILITY-ENABLEMENT](docs/CAPABILITY-ENABLEMENT.md) |
| Compute developer SDK | [SDK-PLATFORM](docs/SDK-PLATFORM.md) |
| Hardware media and streaming | [MEDIA-COMPUTE-STREAMING](docs/MEDIA-COMPUTE-STREAMING.md) |
| PS5 compatibility research | [CONSOLE-COMPATIBILITY](docs/CONSOLE-COMPATIBILITY.md) |
| Review and ownership | [REVIEW-2026-11-21](docs/REVIEW-2026-11-21.md) · [WORK-OWNERSHIP](docs/WORK-OWNERSHIP.md) |
| Source evidence and board research | [sources.json](research/board/sources.json) · [RECONNAISSANCE](research/board/RECONNAISSANCE.md) |

## 🔗 Upstream research

[Community BC-250 hardware docs](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md) · [BC-250 boardview](https://bc-250.com/cad) · [Firmware/ACPI notes](https://github.com/lorek123/bc250-notes) · [SMU reverse engineering](https://github.com/bc250-collective/amd_smu_reverse_engineering) · [VCN research](https://github.com/thelamer/bc250-vcn) · [ROCm research](https://github.com/akandr/bc250-rocm) · [BC5](https://github.com/RedMadKnight/BC5) · [KytyPS5-Native](https://github.com/stephenvalente/kytyps5-native)

Community claims are starting points, **not board-independent verification**. Read [source provenance and rights](research/board/sources.json) before copying, building on or distributing third-party materials.

## ⚖️ License and scope

A repository-wide software license has **not yet been selected**. Preserve external project licenses and do not assume that boardviews, datasheets, firmware, protected system libraries or game binaries can be redistributed. See [licensing](docs/LICENSING.md) and [security](SECURITY.md).


## Chip-level hardware references

The [chip documentation index](research/chips/INDEX.md) links **11 individual component-model reference files** for the APU, eight Micron GDDR6 packages, Renesas power controllers and stages, Nuvoton eSIO, two distinct SPI NOR flash chips, AMD FCH, Realtek Ethernet and NXP PCIe mux. Each file has identity, selected net connections, firmware relevance, simulation strategy, source links and unresolved validation questions in tables. The GenCAD part list is source-derived, not a guarantee of physical population. No firmware binaries have been added.


### Source variant policy

When a GenCAD part number, signal name or function differs from community accounts, **retain both exact claims**, their source revisions, manufacturer cross-references and an explicit unresolved status. [Chip variants and discrepancies](research/chips/VARIANTS.md) · [Structured variant records](research/chips/VARIANTS.json) · [Winbond community BIOS alternative](research/chips/winbond-w25q128jv-community.md) · [Macronix community SIO alternative](research/chips/macronix-mx25l4006e-community.md). No firmware binaries or physical wiring actions are authorized by these records.


## Audit remediation and developer commands (2026-11-21)

The [remediation register](docs/AUDIT-REMEDIATION.md) separates implemented offline slices from unverified CI, missing security services, hardware prerequisites and license decisions. The canonical backlog has **175 tasks with no generic acceptance criteria**; all remain planned pending complete acceptance evidence.

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python tools/sim_experiment.py experiments/examples/fan-tach-loss.json
python tools/fingerprint_plan.py fixtures/board-fingerprint.example.json
cargo test --workspace --all-targets
cargo run -p bc250ctl -- simulate nominal_boot
cargo run -p bc250ctl -- scene-replay
```

**The Rust tests require an installed toolchain; passing CI is not yet confirmed.** These tools remain L0 synthetic/offline and are not approved for physical board operation. The repository has no selected top-level redistribution license; consult [licensing](docs/LICENSING.md) before distribution.


### Offline GenCAD graph export

`python tools/gencad.py path/to/private-complete.cad --graph --strict --output /private/graph.json` emits a versioned source-only graph for future UI exploration. [Schema](schemas/board-graph.schema.json) · [Tests](tests/test_board_graph.py). Do not commit a complete derived proprietary graph, and do not use net labels as safe wiring or physical board verification.
