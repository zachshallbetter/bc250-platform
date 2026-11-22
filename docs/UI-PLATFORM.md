# Instrumented UI platform — engineering workbench to console experience

> **Status: initial headless Rust types and simulation CLI committed; rendering/workbench/product interfaces remain planned.** This document establishes contracts and ticket boundaries; it does not claim a renderer, native desktop UI, video player, or console shell is implemented. Hardware experiments still require independent authorization. See [ADR-001](decisions/ADR-001-RUST-UI-PLATFORM.md).

## Product thesis

**Build the entertainment experience inside the engineering laboratory, not separately from it.** The workbench is a first-class operating mode of one platform, not a disposable debug application. A game launcher, media player, settings view, streaming controls, and system-health panels must be exercisable inside the workbench with observation, test fixtures, deterministic replay, provenance and differential comparison. The identical application scene/components can then be presented in a distraction-free controller-first TV mode.

This is a **hardware-aware application platform**, initially for BC-250; do not bake GenCAD-specific assumptions into the reusable UI framework. A future device may use a different board model or media backend.

## Boundary and ownership

| Layer / responsibility | Technical owner | Rule |
|---|---|---|
| Shared typed UI/scene contract, presentation mode, input and accessibility | **UX** | Reusable and renderer-neutral; never owns privileged hardware actions |
| Rust domain types, backend interfaces and workspace | **PLAT** | No dependency on a GUI runtime for headless execution |
| Experiment manifests, permissions, scheduling, event/evidence lifecycle | **LAB** | UI is an untrusted client; authenticated policy enforcement stays server-side |
| Capability grades, board fingerprint, source variants | **CAP** | Observations and claims remain distinguishable; unknown never defaults to supported |
| Stable Linux/Steam/controller baseline | **UX-001/PLAT** | Reuse tested stock components, not rewrite Steam |
| Original optional console shell | **CONSOLE-008** | Original assets; UI platform supplies scene/input/instrumentation |
| Media/streaming playback pipelines | **MEDIA2/MEDIA** | Use existing tested Linux media backends; UX hosts and observes, not implements codecs |
| Real GPU and power measurements | **GPU/PWR/SDK** | UI displays graded evidence; no synthetic value presented as observed |
| Hardware variants and safe commissioning | **PWR/PLAT/CAP** | Cold inspection and supervised commissioning precede live diagnostics |

**No workstream owns a second source of truth for experiments, capabilities, or authorization.**

## Operating experiences

| Mode | Surface | Exposes | Does not expose by default |
|---|---|---|---|
| Engineering workbench | Desktop, primarily native | Inspectors, board graph, timelines, simulator, experiment editor, evidence, logs, diff views | Privileged device commands without authenticated approval |
| Instrumented preview | Embedded scene inside workbench | The **same scene** used by the product, plus selection, focus, event, frame and error instrumentation | Automatically trusted test results from mock APIs |
| Console / TV | Controller-first fullscreen | Game library, media, system settings, streaming, compatible performance overlays | Engineering authoring, filesystem/secret access, raw register probes |
| Desktop utility | Optional windowed product mode | Appropriate app and system controls | Implicit hardware-management privileges |
| Recovery/diagnostics | Minimal independent interface | Explain faults, display source/version evidence, guide human recovery | Dependencies on experimental renderer or high-risk plugins |
| Remote/mobile | Read-only or separately authorized session | Status, alerts, past traces and review surfaces | Unauthenticated execution or auto-approved L2/L3 hardware tests |

The mode switch is **presentation state**, never a security boundary. A compromised console scene cannot escalate permissions merely by displaying a hidden workbench widget. Privileged access is mediated by separate, least-privilege services and verified manifests.

## Reference architecture

```text
 TV / console scene    engineering workbench    remote / mobile UI       CLI / CI / agents
         \                     |                    /                      /
          \                typed client API / schema-evolved contracts     /
           +-------------------+-------------------+---------------------+
                               |
                   Shared Rust application core
               Components / focus / actions / state
              Scene contracts / asset lifecycle / replay
                               |
                +--------------+---------------+
                |                              |
         Read-only model API             LAB control plane
     Board variants / capabilities    Authorization / experiments
     Telemetry / media capability     Auditable evidence / artifacts
                |                              |
          Backend adapters                   Policy-enforced
          Synthetic / source                 simulation runner
          Physical, if approved             Hardware adapter (future)
                |                              |
                +--------- provenance ---------+
```

**State and evidence contract:** UI projections use [independent evidence axes](EVIDENCE-CONTRACT.md) for origin, verification, availability and risk. Older labels such as `MODEL_ONLY`, `SOURCE_CLAIMED`, `OBSERVED`, `REPRODUCED` and `VERIFIED` are compatibility displays, **not a single comparable state enum**. Visual states must never collapse those axes into a misleading pass/fail. Capture source version, device fingerprint (when legitimately available), simulated/physical backend, test inputs, artifact hashes and redaction state.

### Shared instrumentable component contract

The first typed Rust interface should support:

| Concern | Minimum contract / behavior |
|---|---|
| Stable identity | Component and scene IDs survive serialization and replay; no brittle UI index selectors |
| Declarative state | Versioned inspectable state + known input/action schema; unknown fields handled explicitly |
| Observability | State transitions, domain events, errors, timing and performance counters with origin/provenance |
| Test injection | Explicit synthetic inputs and faults through simulation-only adapters; never bypass a LAB policy gate |
| Replay | Deterministic logical-clock order, stored seed, input/actions, expected assertions and version compatibility |
| Cross-input navigation | Gamepad, keyboard, pointer and optionally touch share semantic actions and focus rules |
| Presentation | Lab inspector overlays are detachable; product fullscreen view renders the **same components and state**, not a clone |
| Failure behavior | Mock backend disconnected, media unavailable, lost controller, resolution change and failed experiment are representable and testable |
| Accessibility | Focus indicator, semantic labels, dynamic sizing, keyboard-only navigation, controller-only navigation and high contrast |
| Resource control | Background workbench sampling must not steal time from product playback; profile actual frame pacing/latency on target before claiming performance |

A renderer-specific integration may choose to host a scene texture inside `egui`, but **scene state and action contracts must not depend on egui object lifetimes or immediate-mode widget identity**.

### Runtime data flow

1. CLI, workbench and console issue typed **intent**; durable core validates actions and maps into either read-only state queries or LAB-authenticated experiment requests.
2. Backend emits normalized events; each has source mode, monotonic logical index, schema version, redacted payload, and provenance references.
3. UI consumes a projection of canonical state. It may show draft edits but cannot write its own physical hardware state.
4. Recorder captures actions, transitions and result references; a playback runner replays with synthetic fixtures and asserts expected state.
5. The exact same scene is mounted in an embedded preview or full-screen console presentation, with instrumentation **optionally displayed**, not baked into product widgets.
6. Background experiment scheduling respects active game/media resources; UX-008 owns interruption and resource scheduling integrated with LAB.

## Workbench modules (UI only)

| Module | Initial fixture | End-user product component | Owner and non-goal |
|---|---|---|---|
| Hardware Explorer | Source-graded GenCAD net/variant graph; mock revision and unknown chip | Hardware/setup and system information | UX view; CAP/PLAT own fingerprint and model |
| Experiment Studio | Existing synthetic nominal boot/fan-tach loss/power-good timeout manifests | Advanced diagnostics / guided settings | LAB owns manifest and execution; no direct socket to raw MMIO |
| Telemetry & Trace Timeline | Deterministic synthetic events, frame sampling and failure injection | Performance overlay and system health | Real sampling supplied by GPU/PWR/SDK |
| Differential Analysis | Two model runs with asserted outcomes and error diffs | Update/regression notices or per-title profiles | LAB owns evidence store, not duplicate UI database |
| Console Preview | Original game/media/settings scenes with mock libraries and media | Fullscreen TV mode | CONSOLE-008/UX-001 own launcher integration |
| Playback Inspection | Reference test video/audio with simulated decoder error | Media player/streaming client | MEDIA2 owns actual codec/capture pipelines |
| Safety & Recovery View | Untrusted requested approval rejected; no hardware adapter available | Read-only safety/status messages | LAB/PWR/PLAT own decisions and recovery |

## Technology direction: Rust-first, measured selection

We prefer a **Rust Cargo workspace** and shared domain types. Candidates: `egui/eframe` for high-iteration engineering panels, `wgpu` for composited scenes and lab preview textures, `Axum/Tokio` for native protocol/service boundaries, and `SQLite` for local metadata. Existing Python source parsers and simulated runner remain **reference implementations** until Rust replacements pass differential tests.

**Do not irreversibly choose a rendering architecture yet.** The technology spike must compare at least (a) egui/eframe with a reusable wgpu scene and (b) a distinct Rust UI/scene approach that can serve a polished TV experience. Consider controller focus, 10-foot typography, game/media rendering, Wayland/AMD drivers, idle CPU/GPU cost, text input, overlays and scene embedding. Choose by benchmark and prototype evidence; do not build a proprietary window manager, compositor or codec unless existing alternatives prove inadequate.

## Deliverable slices and acceptance

| Slice | Development boundary | Offline success evidence | Physical dependency |
|---|---|---|---|
| 0. Core + technology evaluation | Cargo workspace, shared contracts, research spike | Clean headless build, reproducible input/render probe, recorded tradeoffs | No |
| 1. Instrumentable scene | Reusable original home/settings/video placeholder scenes | Same component ID/state/action behavior in preview and standalone scene; fixture screenshots | No |
| 2. Native lab shell | Docking/panel layout, navigation, board source explorer | Valid source variant display, component selection, no hidden data mutation | No |
| 3. Experiment & evidence tools | Mock experiment composer, trace/diff, deterministic replay | Both successful and failure fixture paths replay from CLI and workbench | No |
| 4. Controller-first preview | Gamepad/keyboard/mouse semantics + accessibility | Deterministic focus traversal and controller disconnect/reconnect tests | No |
| 5. Console presentation | Same scenes in TV mode, optional overlay | No separate implementation of launcher/media/settings components; mock console can start without BC-250 | No for model-only; yes for actual hardware performance |
| 6. Real integrations | Safe GPU/media backends, hardware fingerprint, recovery and capability grading | Correctness/latency logs + independent rollback and release approval | Yes, after gates |

**Quality gates:**
- Reproduce the same scene action sequence headlessly and in instrumented UI, yielding equivalent state/result hashes (with explicitly versioned rendering differences when relevant).
- All material UI events retain simulation/physical mode and provenance, so a synthetic result cannot appear as physically verified.
- Mode-switch tests never change service authority or bypass authentication.
- Controller-only navigation including focus traps, modal dismissal, back/confirm, disconnect, and TV readable scale; keyboard/pointer equivalents.
- Capture performance, input latency, memory cost, frame pacing and media under load, with explicit hardware/driver configuration, before declaring the finished console smooth.
- UI may crash or detach without losing an experiment's durable evidence or granting hardware privileges; headless CLI path remains operational.
- Never auto-enable raw register writes, fan or regulator tweaks, SPI flash, SMU commands, power cycling or arbitrary shell access via UI controls.

## Explicit non-goals

- No separate game console built outside the workbench that repeats all rendering and state logic.
- No attempt to replace Linux/Steam/Mesa, create proprietary PS5 assets, emulate Sony OS, or write custom media codecs for basic playback.
- No claim that a simulator scene proves real hardware features or safety.
- No need for every engineering tool to be navigable with a controller, or every TV view to expose laboratory panels.
- No live firmware editing or power control from an untrusted UI.
- No GitHub Projects reorganization before the deferred work grouping review.

## Links and ticket boundaries

[Filed implementation tickets](UI-TICKETS.md) · [Architecture](ARCHITECTURE.md) · [Simulation](SIMULATION.md) · [Hardware fingerprint](HARDWARE-CHECK.md) · [Capability evidence](CAPABILITY-EVIDENCE.md) · [Safety](SAFETY.md) · [ADR](decisions/ADR-001-RUST-UI-PLATFORM.md) · [Canonical backlog](../backlog/issues.json)

Existing tasks retained: **UX-001–009** (stock UX/TV/input/power integration), **CONSOLE-008** (optional original launcher), **LAB-003–007/012** (manifest/policy/evidence/harness/remote dashboard), **MEDIA2-003/008/009/011** (real media pipeline, capability fallback, correctness, streaming UX), **CAP-001/SDK-008** (capability classification and API). New UI-core tickets must not duplicate these owners.


### Implemented headless seed and open renderer gate

The [Rust core](../crates/bc250-core/src/lib.rs) now has source-graded types, stable original home-scene tile IDs, semantic navigation actions and deterministic headless replay. The [synthetic board](../crates/bc250-sim/src/lib.rs) exercises independently computed virtual states. No actual workbench, renderer integration, controller HID driver, product media player, or TV scene has been delivered. Verify Rust compilation and event-trace parity before advancing the toolkit comparison in UX-010. [Remediation state](AUDIT-REMEDIATION.md).


The [source-only GenCAD graph schema](../schemas/board-graph.schema.json) and `--graph` exporter can provide typed component/net data for the eventual UX-014 inspector. The actual rendered graph, Rust data binding and electrical validation remain incomplete; the complete source and derived full graph should stay private until redistribution rights are reviewed.
