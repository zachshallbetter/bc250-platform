# Architecture

## Off-device control plane
Maintains Git history, isolated builds, agent research, experiment scheduling, immutable artifacts, policies and approval decisions.

## BC-250 target
Stable OS for daily use and separately bootable experimental OS. A narrowly scoped worker runs authenticated, allowlisted test manifests. No network-exposed unrestricted root shell.

## Independent recovery
A separate device or physically supervised recovery mechanism must prove boot selection, logging and power restoration before unattended kernel/firmware-risk experiments. Power cycling alone is not proof of recoverability.

## Evidence model
Device -> Configuration -> Hypothesis -> Experiment -> Test run -> Artifacts -> Finding -> Patch -> Regression -> Release.

Capture hardware revision, BIOS/SMU versions, kernel and Mesa/ROCm revisions, clocks, active cores/CUs, thermal conditions, test inputs, output hashes and exact failure logs.

## Interfaces
TV: game/controller UX. Phone: health and approvals. Engineering console: full logs and provenance. Shared backend; separate access controls.

## Target stack and migration
**Rust-first application/service core** (shared typed scene/action state, headless experiment client, device and capability projections), Rust restricted worker when independently authenticated, SQLite metadata, Git and versioned artifacts. `egui/eframe` for engineering panels and a renderer-neutral `wgpu` scene are candidates, **not chosen tooling** until a comparative experiment spike. Established Linux graphics, media and upstream driver ecosystems retain their native languages.

**Existing reality:** a no-dependency Rust Cargo workspace now contains a headless scene/action model, deterministic synthetic board controller and offline CLI. Python GenCAD and simulation tools remain reference fixtures until compiler/CI and cross-language trace parity are verified. The production controller, rendered UI, isolated worker, immutable registry and independent hardware recovery remain unimplemented.

## Cross-cutting capability services

- **CAP collector:** read-only inventories and source-revision records, with a separate explicitly approved invasive probe runner; no hidden writes in read-only mode.
- **Evidence registry:** typed status, source claims, board fingerprint, revision pins, measured outputs, risk levels and unresolved blockers.
- **SDK builder:** isolated host compilation and pinned toolchain bundles; no physical hardware access from general-purpose CI.
- **Media backend selector:** choose only experimentally validated CPU, compute or native VCN media pipelines; false capability advertisement is a regression.
- **Runtime UI:** standard gaming use is independent of experimental drivers; optional services degrade gracefully.

All three initiatives share controller authentication, immutable artifact storage, approval gates and stable/experimental isolation. Native VCN and compute media remain separate components with independent correctness criteria.


## Implemented offline safety prototype (November 2026)
The [simulator runner](../tools/sim_experiment.py) accepts only explicitly enumerated synthetic scenarios through L0 simulation manifests. The declared permission level, target environment, approval ID and success criteria are checked before execution. Evidence JSON is marked `MODEL_ONLY` and has a validating schema. **This is a policy prototype, not the authenticated production controller described above.** Runtime privileges, independent recovery, signed manifests, secure artifact retention, hardware adapters and real-world deadlines have not been implemented.


## Shared instrumented UI / game-media runtime
[Instrumented UI platform](UI-PLATFORM.md) · [ADR-001](decisions/ADR-001-RUST-UI-PLATFORM.md) · [12 filed tickets](UI-TICKETS.md).
The same original scene/component implementation runs in desktop laboratory preview and TV presentation; inspection, frame/focus metrics, input replay, evidence grades and simulated fault injection attach to the scene without cloning application logic. Engineering panels and TV presentation are UI modes, **not** authorization levels. LAB owns trusted experiment decisions; CAP owns capability/evidence classification; CONSOLE-008 owns the optional original console content; MEDIA2 owns tested playback/codec/streaming backends. No live BC-250 UI or physical measurement is yet claimed.


## Audit corrections — 2026-11-21

The synthetic model now computes power-good, tach loss, virtual timeout and modeled shutdown transitions rather than replaying canned successful traces. Model results use the [canonical independent evidence dimensions](EVIDENCE-CONTRACT.md). The [offline fingerprint advisor](../tools/fingerprint_plan.py) can report unresolved source conflicts but **cannot authorize any hardware operations**, regardless of its input review flags. Rust headless scene logic cannot call a physical adapter. UI modes are presentation, never authority. No board has been commissioned as part of these updates.
