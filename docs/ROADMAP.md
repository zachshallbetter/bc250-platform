# Milestone roadmap

- **M0 — Commissioning and hardware fingerprint:** First unpowered PCB/chip/connector/cooling inspection and GenCAD-vs-community variant reconciliation; independent attended electrical clearance; then a bounded baseline inventory and conservative reviewed installer profile. Test stock boot and record thermal/electrical baseline. See [Hardware compatibility check](HARDWARE-CHECK.md).
- **M1 — Stable/recoverable console:** TV output/audio, controller UX, known-good boot and attended rollback.
- **M2 — Agent laboratory:** Off-device orchestrator, scoped target worker, manifests, approval gate, immutable logs, bounded experiments.
- **M3 — Platform improvements:** Governor, ACPI, graphics/memory compatibility and reversible unlocks, each with regression tests.
- **M4 — GPU compute:** Reproduce Vulkan and patched ROCm reference, validate mathematical correctness, profile failure recovery.
- **M5 — VCN research:** Reproduce upstream state, investigate power/clock/reset dependencies, ring tests, decoding if possible.
- **M6 — Community distribution:** Repeatable installer, compatibility data from more than one board, documented recovery, license audit.

## Parallel CONSOLE research track
- **C0 — Source audit and constraints:** Establish upstream lineage, build evidence, rights and hardware gaps. The [compatibility research scope](CONSOLE-COMPATIBILITY.md) identifies the sources under review.
- **C1 — Legal fixtures:** Open independently created fixtures for loading, graphics, services, input and audio.
- **C2 — GPU/runtime feasibility:** Supervised native GPU experiments with independent correctness gates.
- **C3 — Product integration:** Original controller-first interface and per-title compatibility reports.
- **C4 — Retail-title feasibility:** Confirm official platform support and authorized access, then assess runtime prerequisites before evaluation. The [decision record](CONSOLE-DECISIONS.md) names the title and documents its gates.
- **C5 — Stretch outcome:** Correct, stable, independently verified game scenes and measured frame times if technically and legally possible. No promised launch or playability.

CONSOLE C2 depends on M1/M2 recovery readiness and GPU baseline. C4 cannot skip C0–C3. See CONSOLE-COMPATIBILITY.md and CONSOLE-DECISIONS.md.

## Exit gates
Never advance to unattended destabilizing tests without demonstrated independent recovery. Never call VCN functional until decoded frames are validated. Never call GPU compute functional until numerical outputs are verified. Never advertise a console title as playable merely because it launches. Publication of a negative finding is a valid research outcome.

## Parallel capability, SDK and media tracks

- **E0 — Evidence foundations (CAP-001, CAP-002):** typed feature inventory, read-only probes, source confidence and board fingerprinting. Gate: no unsubstantiated hardware claims.
- **E1 — Instrumentation (CAP-003–007, CAP-010, CAP-011):** map power/clock/reset, memory thermal behavior, correctness and display compatibility. Gate: L2/L3 approval for invasive probing and verified recovery.
- **E2 — Developer reproducibility (SDK-001–004, SDK-009):** pinned toolchain, safe CI, numerical and Vulkan references, contributor simulator. Gate: clean-machine rebuild and reliable expected results.
- **E3 — Compute service (SDK-005–014):** experimental ROCm packages, profiler, diagnostics, stable/research isolation, upstream patches. Gate: correctness, provenance and no unauthorized firmware distribution.
- **E4 — Media fallback (MEDIA2-001–005):** codec matrix, measured CPU baseline, capture and a 720p30 streaming path. Gate: reference quality, synchronized audio and measured thermal/power overhead.
- **E5 — Streaming integration (MEDIA2-006–013):** optional compute acceleration, capability-based runtime fallback, secure client interoperability and eventually 1080p60 only if demonstrated.

**Cross-track dependencies:** CAP underpins SDK capability reporting and firmware risk decisions; SDK correctness and instrumentation underpin GPU/COMP/MEDIA2; MEDIA2 complements but does not replace VCN. Existing M0–M2 recovery/safety gates precede destabilizing experiments. The CONSOLE track may consume verified SDK capabilities but must not block routine platform releases.

The canonical engineering tasks are tracked in [backlog](../backlog/issues.json) and [GitHub issues](https://github.com/zachshallbetter/bc250-platform/issues). The exact roadmap is contingent on the received board and independent hardware measurements.


## Review refinement (2026-11-21)
The [review](REVIEW-2026-11-21.md) replaces informal ordering assumptions with an explicit, acyclic dependency graph. Stage tags are execution *readiness categories*, not deadlines. Source-only audits, schemas, CI and simulation can proceed without hardware; commissioning follows safe electrical/thermal verification. Any GPU hangs, register probes, firmware changes, memory timings or other potentially destructive work require the documented control-plane approval and independent recovery gates. Do not reorganize technical workstreams into GitHub Projects until deliverable boundaries are agreed.


## First offline vertical slice
A minimal deterministic simulation runner, strict experiment and evidence JSON schemas, three synthetic power/fan/boot fixtures and unit tests have been added. This is **partial implementation** of LAB-003/005/007 and the digital-twin feasibility track, not proof that any ticket's complete production acceptance criteria are met. Next gates: explicit state transitions computed from model input, hardened persistence and signatures, independent controller authentication, verified source identity, then supervised real hardware integration.


## Parallel instrumented UI-to-console track (Rust-first)

**One platform, multiple presentation modes.** UI architecture: [specification](UI-PLATFORM.md) · [ADR](decisions/ADR-001-RUST-UI-PLATFORM.md) · [filed tickets](UI-TICKETS.md).

| Stage | Work | Exit evidence |
|---|---|---|
| UI0 · Foundation | PLAT-010, UX-010, UX-011 | Clean headless Rust build, renderer comparison, versioned instrumentable scene/action contract |
| UI1 · Embedded scene | UX-012, UX-017 | Same original scene inside workbench and standalone preview, deterministic controller/keyboard focus |
| UI2 · Engineering workbench | UX-013, UX-014, UX-015, UX-016 | Source-graded hardware explorer, safe synthetic experiment client, event timeline and run diff |
| UI3 · Test rigor | UX-018 | Event replay and accessibility/golden tests without target device |
| UI4 · Product presentation | UX-019 + existing CONSOLE-008 | Controller-first fullscreen mode shares product components and preserves LAB boundaries |
| UI5 · Game/media host | UX-020 + existing UX-001/MEDIA2 | Instrumented tested backend integration with measured media/game performance and safe fallback |

Work through the synthetic host-only slices immediately; hardware-facing performance, TV/audio, firmware and resource claims stay blocked behind M0–M2 safety and independent recovery gates. This UI track adds **12 planned tasks** to the existing workstreams; **no GitHub Projects** have been created.


## Execution readiness update — 2026-11-21

**Implemented offline subset:** Python GenCAD parser with a complete source-level connectivity graph; input-driven synthetic power/fan transitions; schema v0.2 model evidence; offline source-variant fingerprint advisor; headless Rust core/model/CLI files with test scaffolding; 82 rewritten acceptance sets. **Not completed:** Cargo build proof, renderer comparison/TV scenes, independent permission/immutable evidence services, hardware commissioning, recovery drill, distribution license decision. Review [remediation register](AUDIT-REMEDIATION.md). UI0's source code has started, but its exit criteria are not yet verified; UI1+ remain planned.
