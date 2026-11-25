# Engineering program overview

![Three-part BC-250 engineering platform](assets/platform-overview.svg)

> **As of November 21, 2026:** early code and source research are underway. The 174-item backlog is entirely **planned**; no board-specific capability, recovery mechanism, VCN function, ROCm stability, or retail game compatibility has been validated on our reference hardware.

## Mission

Turn repurposed AMD BC-250 boards into (1) useful, recoverable Linux gaming systems, (2) reproducible graphics and compute development targets, and (3) safely controlled hardware/firmware research laboratories. Publish measurable findings, including negative results, so others can repeat them.

The research goal is to **recover practical capability** on the BC-250. Shared silicon alone establishes neither compatibility nor access to another platform’s security features, online services, or peripherals.

## Current program at a glance

| Metric | Current verified planning state | What it does not mean |
|:--|--:|:--|
| Canonical backlog | **174** tasks | 174 implemented features |
| Engineering workstreams | **12** classifications | 12 separate GitHub Projects |
| Open GitHub issues | **89** filed | All backlog tasks filed |
| Backlog-only tasks | **66** | Work has been abandoned |
| Hardware sources indexed | **9** | All nine fully verified |
| Uploaded GenCAD | **2,163** components; **1,446** nets; **9,617** node memberships | Electrically verified connectivity or physical PCB match |
| Simulator | Source graph, input-driven synthetic state machine and Rust headless scaffold | A hardware-calibrated BC-250 virtual machine exists |

### Six engineering outcomes

| Outcome | Scope | Reference |
|:--|:--|:--|
| 🎮 Linux gaming | TV modes, controller navigation, safe power and recovery | [Project charter](PROJECT.md) |
| 🧠 Compute platform | Vulkan, GFX1013, experimental HIP/ROCm, local inference | [SDK](SDK-PLATFORM.md) |
| 🔧 Firmware/hardware | ACPI, SMU, GDDR6, sensors, recovery, VCN | [Capability enablement](CAPABILITY-ENABLEMENT.md) |
| 📺 Media & streaming | Native VCN research plus independent software/compute codecs | [Media fallback](MEDIA-COMPUTE-STREAMING.md) |
| 🤖 Engineering laboratory | Reproducible experiments, independent permissions, evidence registry | [Architecture](ARCHITECTURE.md) |
| 🕹️ Compatibility research | Independently created test fixtures and an original controller-first interface | [Research scope and dependencies](CONSOLE-COMPATIBILITY.md) |

The product milestones cover Linux gaming and hardware validation. Retail-title feasibility is a separate research question with authorization and evidence requirements. See the [title-specific decision record](CONSOLE-DECISIONS.md).

## Implementation architecture

![Simulation and physical hardware comparison](assets/digital-twin.svg)

The **off-device control plane** is the planned authority for builds, manifests, approvals, artifacts and scheduling. The **stable BC-250 environment** is for everyday gaming; the **experimental environment** is for authorized, reversible tests. Independent recovery must be demonstrated before unattended destabilizing research.

The **digital twin** is intended as a software-first tool to test interfaces, agents, error handling and model assumptions. It cannot prove actual GPU command execution, VCN functionality, GDDR6 timings, firmware startup or thermal performance until validated against a physical device.

### Evidence and safety

| Classification | Meaning |
|:--|:--|
| Hypothesis | Candidate behavior, not observed |
| Source-claimed | Described by an external source; not reproduced here |
| Reproduced | Repeatable on a fingerprinted reference board |
| Verified | Independently checked with correctness evidence |
| Blocked / hardware limit | Constrained by evidence; not silently considered solved |

| Risk level | Planning interpretation |
|:--|:--|
| L0 | Source analysis, fixtures, simulation and static testing |
| L1 | Bounded unprivileged work on the experimental board |
| L2 | Supervised low-level or hang-prone work with approval and recovery |
| L3 | Human-operated potentially irreversible maintenance |

**Risk labels are never executable permissions.** The agent cannot approve its own higher-risk tests, and a successful mock result is not a hardware validation. See [Safety](SAFETY.md) and [Capability evidence](CAPABILITY-EVIDENCE.md).

## Board documentation and GenCAD findings

![GenCAD data coverage and limitations](assets/board-data.svg)

The first uploaded `ASRock AMD BC-250_ISL_X5R r1.00.cad.txt` was truncated after 1,627,673 bytes, ending in `$DEVICES`. The subsequent **complete** `bc250-complete.cad` extends it byte-for-byte to **1,923,019 bytes / 80,813 logical lines**, with SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8`.

The complete export contains **2,163 components**, **2,163 shapes**, **9,617 footprint pins**, **2,163 device definitions**, **1,446 signals** and **9,617 signal-node memberships**. All `NODE` references resolve to declared component pins; no duplicate memberships or unresolved references were detected. The file ends at `$ENDSIGNALS` without a separate `$END` marker, an accepted final section closure for this importer.

**What is now supported:** a source-derived component-to-net connectivity graph for research and simulation input. **Still unverified:** PCB revision match, physical pin orientation, voltage/current ratings, safe power wiring, rail timing, and real firmware behavior. In particular, J2001 pin 4 is named `PWR_SW` in this GenCAD, not confirmed `PGD`. See the [connectivity analysis](../research/board/CONNECTIVITY-REPORT.md) before interpreting pinout claims.

### Board interfaces to investigate

| Interface | Community-described purpose | Verification needed |
|:--|:--|:--|
| J1000 | Main power connector | Physical pin-1 orientation, rated cable/current, measured rails |
| J2000 / J2001 | Rack/backplane power, indicators, PGD | Ground vs **power-good** signal |
| J4003 | Backplane fan PWM/tach | Connector and Nuvoton net validation |
| J4004 | BIOS SPI access | Flash voltage, pinout and external recovery authorization |
| CPU_FAN1 | PWM fan | Cooling fail-safe and tach mapping |
| I2C_HEADER1 | Candidate PMBus diagnostics | Logic levels, actual controller routes |
| TPMS1 / J2 | LPC/TPM and HDT+ debug footprints | Electrical population and permissions |

**Never wire, probe, short or flash a board from this table.** Community pinouts are leads, not a safety-certified schematic. The distinction between J4003 and J4004 is intentional.

Sources and findings: [source registry](../research/board/sources.json), [annotated connector inventory](../research/board/connectors.json), [reconnaissance](../research/board/RECONNAISSANCE.md). A community API by TakiiOS is indexed as a lower-confidence software lead, not an electrical source.

## Current implementation status

| Deliverable | State | Current proof |
|:--|:--|:--|
| Program charter, architecture, roadmap, safety | Documented | Versioned repository documentation |
| Dependency graph and work ownership | Reviewed | 174 unique IDs, no known dependency cycles |
| Experiment manifest schema and basic scaffold tests | Initial code | [Schemas and tests](../tests/) |
| GenCAD inventory parser | Initial code | [Read-only parser](../tools/gencad.py), synthetic fixture/test |
| Source provenance | Cataloged | Pinned upstream GitHub blob SHAs where known |
| BIOS P3.00 image profiles | Initial code (CAP-016) | [Findings](../research/firmware/BIOS-P3.00.md): 1,274 menu defaults match NVRAM; stock-to-chipset-menu diff reproduced; no board check |
| NCT6686D BIOS initialization | Initial code (CAP-019) | [Findings](../research/firmware/NCT6686D-BIOS-INIT.md): Super I/O init table, EC window at 0x0A20 and Setup-selected fan curves recovered statically; Super I/O program unknown; no board check |
| NCT6686D BIOS init executed against a virtual Super I/O | Initial code (VIRT-011) | [Findings](../research/firmware/VIRT-011-NCT6686D-EXEC.md): `NCT6686DPeiInit` run in a sandboxed emulator against a modeled Super I/O; deterministic trace, 45/45 table entries agree with CAP-019; EC program (`SIO1_R`) not executed; no board check |
| BIOS fan tuning executed against a virtual Super I/O | Initial code (VIRT-012) | [Findings](../research/firmware/VIRT-012-FANTUNING-EXEC.md): `FanTuningPei` run in the sandboxed emulator with an IFR-default Setup fixture and seven variants; deterministic traces; Hardware Monitor changes alter exactly the predicted curve bytes, IMC Fan Control changes alter nothing; EC program (`SIO1_R`) not executed; no board check |
| Setup setting consumers | Initial code (CAP-018) | [Findings](../research/firmware/SETTING-DEPENDENCIES.md): static reads traced for IOMMU, SVM, UMA and memory clock; community offsets agree; every effect hypothesis or source-claimed |
| Virtual board peripheral map | Initial code (VIRT-008) | [Findings](../research/virt/PERIPHERAL-MAP.md): per-device matrix and ACPI/reset/interrupt/bus/power edges from cited sources; GenCAD edges stay label membership; four hardware conflicts unresolved; source-only Super I/O fixture refuses undeclared reads; nothing measured |
| Paired physical/virtual comparison | Initial code (VIRT-013) | [Contract](../research/virt/parity/PAIRED-COMPARISON.md): stock P3.00 reference profile, PCI-enumeration scenario with AMDGPU disabled, per-observation exact/allowed/not-compared rules and match, mismatch, incomplete, inadmissible verdicts; synthetic fixtures and the community capture only; no board capture |
| Physical commissioning | Not started / not verified here | None |
| Synthetic state machine / virtual PCI device | L0 state machine implemented / PCI device planned | Python engine, Rust headless scaffold; no QEMU device |
| SMU/VCN/GPU functional unlocks | Research only | No reproduction on our board |
| Independent hardware recovery | Required, unproven | No recovery drill |

## Recommended next deliverable

**Next engineering slice:** verify Cargo compilation and Python/Rust parity in CI, verify and consume the now-available versioned JSON source-graph export from Rust, test shared scene behavior in actual UI renderers, and build authenticated evidence persistence. The synthetic power/fan state engine and evidence classification v0.1 are now committed; physical traces remain future work.

Avoid a cycle-accurate GPU emulator until a small, falsifiable target and good hardware traces justify its cost.

## Project organization remains deferred

The **twelve workstreams are engineering disciplines**, not final project boundaries. We will group by independently useful deliverables after specifying simulator interfaces, estimating implementation effort and reviewing prerequisites. Current roadmap: [milestones](ROADMAP.md) · [2026-11-21 review](REVIEW-2026-11-21.md) · [ownership](WORK-OWNERSHIP.md).

## Source and intellectual property policy

Third-party boardviews, copyrighted datasheets and firmware binaries are not automatically redistributable. The repository stores original diagrams, notes, code, and source metadata. Do not commit game files, console firmware, security keys, or unlicensed SDK materials. See [Licensing](LICENSING.md) and [Security](../SECURITY.md).


## Engineering workbench to console — shared runtime direction

A Rust-first [instrumented UI platform](UI-PLATFORM.md) is now specified, with [ADR-001](decisions/ADR-001-RUST-UI-PLATFORM.md) and [12 filed implementation tickets](UI-TICKETS.md). The same original product scenes are intended to run within a testbench preview, then as controller-first fullscreen game/media UI. The lab adds hardware graph exploration, experiment authoring, telemetry, differential traces, replay and synthetic fault tests. Presentation mode does not change LAB/PLAT safety permissions, and no Rust workbench or TV compositor is claimed implemented yet.


## Latest audit remediation

[Audit remediation and unresolved gates](AUDIT-REMEDIATION.md) · [canonical evidence contract](EVIDENCE-CONTRACT.md) · [Rust workspace](../Cargo.toml). The backlog has 174 distinct tasks; previous 82 generic acceptance sets were rewritten as domain-specific observable success/failure criteria. **No tickets are treated as completed solely by this remediation.** Rust compilation and full repository CI remain unverified in this environment.
