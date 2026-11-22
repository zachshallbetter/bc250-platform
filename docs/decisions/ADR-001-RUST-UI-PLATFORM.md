# ADR-001 — Rust-first instrumented application and UI platform

**Status:** Proposed, accepted as **direction**; renderer/toolkit selection deferred pending spike  
**Date:** 2026-11-21  
**Owners:** PLAT (core contracts) and UX (presentation); LAB (trusted experiment authorization); CONSOLE (optional console shell); MEDIA2 (codec/streaming integration)

## Context

BC-250 begins as a hardware research and experiment environment, eventually exposing the same tested scenes as a controller-first game/media interface. Existing repository includes a Python GenCAD inspector, a simulation-only experiment runner, JSON schemas, a source variant registry, LAB authorization design, stock Linux UX tasks, and a separate experimental original console shell task. Implementing independently maintained lab and console UIs would duplicate state, feature flags, input behavior, media integrations and evidence handling.

## Decision

1. **Rust by default for all new durable BC-250-owned platform logic**: domain types, device provenance/variant reconciliation, headless actions, scene state, experiment client, telemetry contracts, and native UI adapters. Existing Python tooling remains valid until feature-equivalent Rust code passes parity tests.
2. **Single headless application model and scene contracts**, consumed by an engineering workbench, embedded instrumented preview, controller-first console/TV mode, CLI and optional remote client. Reuse components, state, action semantics and media integration adapters; vary the view composition and capabilities of each mode.
3. **Instrument the product during development**: event/state traces, logical clock, synthetic fault input, focus tracking, performance counters, deterministic replay, screenshot/golden comparison, provenance and structured regression reports. Observation is a supported API, not scattered debug-only hacks.
4. **Keep trust separate from rendering.** UI mode or hidden buttons do not authorize hardware operations. LAB policy and an authenticated restricted worker mediate privileges and independently demonstrated recovery. Engineering UI remains capable of offline simulation when no BC-250 exists.
5. **Evaluate toolkit selection before hard commitment.** Explore egui/eframe for the lab and a renderer-neutral wgpu scene layer for reusable console content. Compare against at least one alternative for TV focus, typography, 60 Hz goal, video embedding, Wayland behavior and maintenance. Do not prematurely tie scene state to egui.
6. **Respect upstream native ecosystems**: Linux kernel, Mesa, GPU/driver/codec code may remain C/C++; research scripts may be Python. Rust-first is not grounds to rewrite tested third-party infrastructure.

## Consequences

**Benefits:** one source of UI domain truth; repeatable product behavior; reusable diagnostics and test fixtures; capability-grading shared between UI and CLI; offline contributor workflow; hardware-specific logic isolated from reusable application components.

**Costs/risks:** two presentation idioms (engineering panels and TV scenes), renderer integration complexity, focus/accessibility requirements, possible egui/wgpu lifecycle incompatibility, GPU/driver variation on BC-250, and a Rust migration that must preserve Python fixture behavior.

**Mitigation:** separate common scene contracts from renderer crates; keep minimal vertical slices and measured tool selection; run CLI/preview/console parity tests; preserve artifact/simulator provenance; defer custom media/backend implementations.

## Alternatives considered

| Option | Position |
|---|---|
| Standalone egui workbench + unrelated console app | Rejected: duplicates scene/state logic and prevents direct reuse/replay |
| TypeScript/Tauri for everything | Viable, but not preferred for native Rust-heavy headless/testing core; remote web may still use TypeScript |
| egui for every entertainment view | Not chosen until polished TV/controller and media integration feasibility is demonstrated |
| Rust-first with renderer-neutral scene contracts | **Preferred**, subject to spike validation |
| Rewrite drivers, codecs and firmware in Rust | Rejected absent a specific demonstrated need |

## Required evidence for selecting UI toolkit

A reproducible no-hardware prototype must render an original console/home scene both embedded in a lab inspector and fullscreen, expose stable semantic focus and action IDs, record/replay events with expected hashes, render placeholder media frames, recover from device/context loss in a synthetic test, and compare code size, stability, frame pacing, input navigation and portability.

## Related decisions and work

[Instrumented UI platform](../UI-PLATFORM.md) · [Architecture](../ARCHITECTURE.md) · [Existing CONSOLE-008](https://github.com/zachshallbetter/bc250-platform/issues/28) · [LAB safety](../SAFETY.md). New work should be filed as PLAT/UX tasks, with the existing CONSOLE/MEDIA/LAB owners retained.
