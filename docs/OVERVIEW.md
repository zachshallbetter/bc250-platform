# Engineering program overview

![Three-part BC-250 engineering platform](assets/platform-overview.svg)

> **As of November 21, 2026:** early code and source research are underway. The 143-item backlog is entirely **planned**; no board-specific capability, recovery mechanism, VCN function, ROCm stability, or PS5-compatible game has been validated on our reference hardware.

## Mission

Turn repurposed AMD BC-250 boards into (1) useful, recoverable Linux gaming systems, (2) reproducible graphics and compute development targets, and (3) safely controlled hardware/firmware research laboratories. Publish measurable findings, including negative results, so others can repeat them.

The research goal is to **recover practical capability**, not assume that shared PlayStation-derived silicon supplies the missing console security, proprietary services, or physical hardware features.

## Current program at a glance

| Metric | Current verified planning state | What it does not mean |
|:--|--:|:--|
| Canonical backlog | **143** tasks | 143 implemented features |
| Engineering workstreams | **12** classifications | 12 separate GitHub Projects |
| Open GitHub issues | **77** filed | All backlog tasks filed |
| Backlog-only tasks | **66** | Work has been abandoned |
| Hardware sources indexed | **9** | All nine fully verified |
| Uploaded GenCAD | **2,163** components; **9,617** footprint pins | Electrical nets present |
| Simulator | Data parser and fixture tests exist | A BC-250 virtual machine exists |

### Six engineering outcomes

| Outcome | Scope | Reference |
|:--|:--|:--|
| 🎮 Stable console | Bazzite, Steam, TV modes, controller navigation, safe power | [Project charter](PROJECT.md) |
| 🧠 Compute platform | Vulkan, GFX1013, experimental HIP/ROCm, local inference | [SDK](SDK-PLATFORM.md) |
| 🔧 Firmware/hardware | ACPI, SMU, GDDR6, sensors, recovery, VCN | [Capability enablement](CAPABILITY-ENABLEMENT.md) |
| 📺 Media & streaming | Native VCN research plus independent software/compute codecs | [Media fallback](MEDIA-COMPUTE-STREAMING.md) |
| 🤖 Engineering laboratory | Reproducible experiments, independent permissions, evidence registry | [Architecture](ARCHITECTURE.md) |
| 🕹️ Compatibility | Independent legal fixtures, PS5-style UI and speculative PS5 runtime | [Console research](CONSOLE-COMPATIBILITY.md) |

GTA VI is a **gated stretch hypothesis**, not a product milestone or a playable title claim. Retail-title work is subject to authorization, legal constraints and technical go/no-go decisions.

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

The user-provided file `ASRock AMD BC-250_ISL_X5R r1.00.cad.txt` is **1,627,673 bytes / 65,478 lines** with SHA-256 `abbf5760362b17639883afaa5d9dc27833a1e1eb743c7f08b72226a893e13132`. The source was archived to the private **BC250 Research** Library folder, not copied into GitHub pending redistribution review. The parser found **2,163 component placements, 2,163 shapes, 9,617 footprint pins**, and **no `$SIGNALS` section**. It ends in `$DEVICES` without a complete closing marker. Its metadata says `REVISION "NA"`, while the filename refers to r1.00.

**What is supported:** board geometry, placement, footprint/pin enumeration and partial part metadata. **What is not supported by this particular upload:** nets, verified signal routes, power rail sequencing, or safe electrical wiring.

A separately browsed online boardview apparently exposes connectivity, but those net observations cannot be treated as validated against this partial uploaded export. Reconcile the full source and revision before deriving topology.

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
| Dependency graph and work ownership | Reviewed | 143 unique IDs, no known dependency cycles |
| Experiment manifest schema and basic scaffold tests | Initial code | [Schemas and tests](../tests/) |
| GenCAD inventory parser | Initial code | [Read-only parser](../tools/gencad.py), synthetic fixture/test |
| Source provenance | Cataloged | Pinned upstream GitHub blob SHAs where known |
| Physical commissioning | Not started / not verified here | None |
| Simulator state machines and virtual PCI device | Planned | No implementation |
| SMU/VCN/GPU functional unlocks | Research only | No reproduction on our board |
| Independent hardware recovery | Required, unproven | No recovery drill |

## Recommended next deliverable

**Hardware Reference Model v0.1**: validate importer integrity; archive exact source hashes; extract geometry/placements safely; acquire the complete `$SIGNALS` data under suitable rights; create a fixture-based power/controller state model; design trace formats and compare synthetic vs device evidence when the board is available.

Avoid a cycle-accurate GPU emulator until a small, falsifiable target and good hardware traces justify its cost.

## Project organization remains deferred

The **twelve workstreams are engineering disciplines**, not final project boundaries. We will group by independently useful deliverables after specifying simulator interfaces, estimating implementation effort and reviewing prerequisites. Current roadmap: [milestones](ROADMAP.md) · [2026-11-21 review](REVIEW-2026-11-21.md) · [ownership](WORK-OWNERSHIP.md).

## Source and intellectual property policy

Third-party boardviews, copyrighted datasheets and firmware binaries are not automatically redistributable. The repository stores original diagrams, notes, code, and source metadata. Do not commit game files, console firmware, security keys, or unlicensed SDK materials. See [Licensing](LICENSING.md) and [Security](../SECURITY.md).


## Complete GenCAD follow-up — connectivity recovered

The subsequent `bc250-complete.cad` upload contains **1,446 named signals and 9,617 component-pin memberships**, with no unresolved pin references or duplicate memberships in the source graph. It is 1,923,019 bytes, SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8`, and is privately archived in the BC250 Research Library. The first export was an exact prefix, truncated before signals. The complete upload closes `$SIGNALS` at the end of the file.

These are source-level connectivity records; rail electrical ratings and physical revision matching remain unresolved. J2001 pin 4 is identified as `PWR_SW` in this GenCAD and must not be assumed identical to community references to PGD. [Detailed connectivity report](../research/board/CONNECTIVITY-REPORT.md) · [Validated net analyzer](../tools/gencad.py).
