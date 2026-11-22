# BC-250 audit remediation register — 2026-11-21

> **Scope:** This register describes what changed in response to the full gap audit. Source-code presence is not evidence of a working physical BC-250, an authenticated controller, an active GUI or a released console. The 155 canonical backlog tasks remain planned unless their **entire** acceptance contract is demonstrated. No GitHub Projects were created.

## Remediation outcomes

| Audit gap | Current disposition | Evidence / reference | What remains |
|---|---|---|---|
| Broken GenCAD hash assertion | **Code corrected** | [test_gencad.py](../tests/test_gencad.py) now reads source.sha256 | Confirm entire repository test suite in current CI |
| Obsolete assumption that uploaded GenCAD lacks signals | **Documentation corrected** | [Overview](OVERVIEW.md), [simulation](SIMULATION.md), [source graph report](../research/board/CONNECTIVITY-REPORT.md) | Physical PCB/revision and electrical characteristics unverified |
| Canned synthetic success traces | **Offline state-engine implemented** | [Python runner](../tools/sim_experiment.py), [Rust model](../crates/bc250-sim/src/lib.rs), [regressions](../tests/test_sim_experiment.py) | Rust compilation/parity verification; actual physical calibration |
| Missing negative fault/virtual timeout tests | **Tests added** | Fault disabled, late fault, early timeout, invalid synthetic option rejection | Real-time limits and independent hardware watchdog not present |
| Conflated evidence grades | **Canonical contract/schema committed** | [Evidence contract](EVIDENCE-CONTRACT.md), [classification schema](../schemas/evidence-classification.schema.json), [test](../tests/test_evidence_contract.py) | Versioned migration of historical records, trusted actor/reviewer identity and durable registry |
| Variant tests only allow unresolved status | **Corrected** | [Variant test](../tests/test_chip_variants.py) retains both source strings and requires evidence for resolved claim | Real device markings and source-specific resolution remain absent |
| Fingerprint record can claim human review | **Offline advisor created, fails closed** | [Advisor](../tools/fingerprint_plan.py), [tests](../tests/test_fingerprint_plan.py) | Authenticated review service and supervised physical electrical gate absent |
| Rust-first platform nonexistent | **Headless workspace scaffold committed** | [Cargo](../Cargo.toml), [core](../crates/bc250-core/src/lib.rs), [synthetic model](../crates/bc250-sim/src/lib.rs), [CLI](../apps/bc250ctl/src/main.rs) | Build verification, GUI renderer, media/launcher/driver integration |
| Cross-language regression absent | **Parity test and CI definition added** | [Parity tests](../tests/test_rust_parity.py), [workflow](../.github/workflows/scaffold.yml) | No passing GitHub Actions workflow result confirmed; current host lacks Rust toolchain |
| 82 weak generic acceptance sets | **All 82 rewritten** | [Canonical backlog](../backlog/issues.json), with further criteria added to 41 CAP/SDK/MEDIA2 tasks | Execution, evidence and owner/effort decisions not implied |
| Stale issue acceptance against canonical backlog | **17 filed issues updated** | Source-specific checklist in each issue, canonical JSON remains authoritative | 66 backlog-only tasks still not filed; project grouping intentionally deferred |
| Release/license policy undecided | **Explicit release blocker documented** | [Licensing](LICENSING.md), SDK-014 | Maintainer must choose license after rights and dependency assessment |
| Other structural security/deployment gaps | **Not fixed by documentation** | [Architecture](ARCHITECTURE.md), [safety](SAFETY.md), [work ownership](WORK-OWNERSHIP.md) | Production controller, least-privilege worker, signed approvals, isolated stable/experimental boot, immutable artifact retention and independent recovery |

## Local verification versus repository-wide verification

- Local Python checks of the **new state-machine implementation** exercised nominal boot, fan tach loss and power-good timeout against JSON Schema v0.2, plus missing fault, late injected fault, and truncated virtual time. These synthetic cases behaved as intended in the working container.
- Regression tests and CI declarations have been committed, but **the complete repository suite has not been independently executed in this container**, because the current GitHub repository is accessed through the connector rather than a network checkout.
- A Rust compiler is not installed in the execution environment. Cargo, rustfmt, Rust unit tests, and Python/Rust trace parity are **not yet verified**. A CI job has been defined; do not claim it passed until GitHub reports an actual result.
- The synthetic model remains **MODEL_ONLY / unverified**, not proof of electrical voltage, real-time response, thermal safety, firmware execution, GPU correctness, or VCN.
- The full GenCAD has structurally valid 1,446 nets and 9,617 signal nodes. This does not prove installation of the exact chips or orientation of any connector.

## Still-open production gates

| Gate | Owner / existing tickets | Why it is not yet complete | Required independent proof |
|---|---|---|---|
| Cargo/host developer baseline | PLAT-010, UX-011, SDK-009 | Rust build and formatting not run here | Clean Linux compile, unit tests and cross-language parity |
| Real instrumented workbench and console preview | UX-010–020, CONSOLE-008 | Rust has headless scene state only; no renderer or GPU integration | Same scene actually renders in embedded and fullscreen modes with focus/replay parity |
| Typed board graph API | CAP-001, UX-014 | Versioned read-only GenCAD graph JSON and schema now implemented; Rust graph bindings and actual viewer remain missing | Validate complete private source export, Rust consumption, UI graph selection and source provenance |
| Reliable artifact registry | LAB-004 | Exclusive local file creation is not immutable audit evidence | Content-addressed storage, tamper detection, durable transactions and review |
| Authenticated hardware controller | LAB-002, LAB-005, LAB-006 | L0 prototype only; records cannot authorize physical actions | Server-side auth, signed manifest binding, wrong-target/replay/expiry rejection |
| Physical commissioning | PWR-001, PLAT-001, FW-001 | Reference board uninspected and unpowered in this workflow | Verified revision/chips/cables/cooling; attended electrical clearance and safe inventory |
| J2001 and header ambiguity | PWR-001, CAP-001 | PWR_SW versus community PGD; I2C/J4004 orientation conflict | Physical oriented documentation and independent circuit verification before connection |
| Independent recovery | PLAT-004, PWR-009, LAB-010 | No separate watchdog/hardware recovery drill | Demonstrated restore after representative failure, with logs external to crashed board |
| Linux deployment and update channels | PLAT-002/003/008/009, SDK-010 | No actual installer, stable/experimental images, signatures or rollback | Reviewable artifact, clean installation and rollback on reference board |
| Media/game capability | GPU, COMP, MEDIA, MEDIA2, UX | Hardware not commissioned and driver/media behavior unverified | Source-pinned output correctness, performance and fallback under measured conditions |
| Distribution/license | SDK-014 | Copyright ownership, upstream terms and chosen license outstanding | Explicit maintainer license decision, approved source/binary redistribution audit |

## Execution order without inventing ownership

1. **Verify the committed baseline in an environment with Cargo and network access to official dependency registries.** Fail the gate on lint, Rust format, unit or cross-language parity mismatch.
2. **Implement a typed Rust/JSON board graph API** from the internally validated private GenCAD using synthetic fixtures; never publish proprietary full CAD without rights.
3. **Build one actual renderer spike and embed the original headless scene.** Prove identical action/state semantics in workbench and fullscreen preview; do not rewrite codecs/Steam.
4. **Persist a synthetic run as content-addressed evidence and validate tamper/replay/identity failures.** Keep physical execution completely disabled.
5. **Prepare physical commissioning checklist** and collect board photos only when hardware is available; independently resolve chip/connector discrepancies before powering.
6. **Obtain maintainer licensing/distribution decision** before packaging open-source releases. Do not fabricate an SPDX license.

## Backlog and process

The 155 canonical tasks have unique IDs and noncyclic dependency relationships (as checked in the earlier audit); no missing prehardware dependency references were found in the latest static review. All tasks have at least three structured criteria after this remediation, including meaningful success/failure and provenance gates. This improves executable definitions of done but **does not change any task to completed**.

No named engineer assignments, effort estimates or schedules were invented. These should be allocated when actual team availability and resources are known. The 12 workstreams remain engineering ownership domains, **not final GitHub Projects**. The 66 backlog-only tasks remain in JSON rather than being filed without a prioritization decision.

## Non-negotiable safety boundary

No firmware flash, chipset register write, SMU adjustment, raw GPU command injection, unsafe power wiring, automated power cycling, unattended destabilizing physical tests or protected software redistribution is authorized by this remediation. **Schema validation, a claimed human review field and UI presentation state are never permission tokens.**

[Architecture](ARCHITECTURE.md) · [Hardware check](HARDWARE-CHECK.md) · [Capability evidence](CAPABILITY-EVIDENCE.md) · [Source variants](../research/chips/VARIANTS.md) · [UI tickets](UI-TICKETS.md)


## Additional offline source-graph slice

The [GenCAD parser](../tools/gencad.py) now supports an opt-in complete graph export, with [versioned schema](../schemas/board-graph.schema.json) and [negative tests](../tests/test_board_graph.py). Export refuses invalid/truncated inputs, labels NC as non-conductive grouping, records source SHA and explicitly sets physical_electrical_validation=false. This is a **source-only typed JSON interchange**, not a Rust hardware graph, electrically verified schematic, chip driver or permission for probing. The original CAD and generated full graph should remain in private research storage until reuse/redistribution rights are assessed.
