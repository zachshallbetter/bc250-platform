# Instrumented UI platform — filed implementation tickets

> **Status:** 12 new planned work items filed on GitHub (2026-11-21). This is a deliverable-oriented ticket map, **not a GitHub Project board**. Canonical requirements and dependencies live in [`backlog/issues.json`](../backlog/issues.json); implementation decisions in [UI-PLATFORM.md](UI-PLATFORM.md) and [ADR-001](decisions/ADR-001-RUST-UI-PLATFORM.md).

## New implementation backlog

| Issue | Outcome | First usable slice | Priority / stage | Dependencies |
|---|---|---|---|---|
| [PLAT-010](https://github.com/zachshallbetter/bc250-platform/issues/79) | Establish Rust workspace and renderer-neutral application contracts | 0 · core | P0 · prehardware | — |
| [UX-010](https://github.com/zachshallbetter/bc250-platform/issues/80) | Evaluate egui, wgpu and alternative Rust UI strategies for lab and TV | 0 · evaluation | P0 · prehardware | `PLAT-010` |
| [UX-011](https://github.com/zachshallbetter/bc250-platform/issues/81) | Define instrumentable scenes, widgets, state and event provenance | 1 · contracts | P0 · prehardware | `PLAT-010` |
| [UX-012](https://github.com/zachshallbetter/bc250-platform/issues/82) | Embed the real console scene inside the engineering workbench | 1 · preview | P1 · prehardware | `UX-010`, `UX-011` |
| [UX-013](https://github.com/zachshallbetter/bc250-platform/issues/83) | Build native engineering workbench shell and panel framework | 2 · workbench | P1 · prehardware | `UX-010`, `UX-011` |
| [UX-014](https://github.com/zachshallbetter/bc250-platform/issues/84) | Create hardware graph and source-variant explorer panel | 2 · explorer | P1 · prehardware | `UX-013`, `CAP-001` |
| [UX-015](https://github.com/zachshallbetter/bc250-platform/issues/85) | Build simulation-first experiment studio client and safety display | 3 · studio | P1 · prehardware | `UX-013`, `LAB-003`, `LAB-005` |
| [UX-016](https://github.com/zachshallbetter/bc250-platform/issues/86) | Build trace timeline, differential run viewer and replay controls | 3 · replay | P1 · prehardware | `UX-013`, `LAB-004` |
| [UX-017](https://github.com/zachshallbetter/bc250-platform/issues/87) | Unify semantic controller, keyboard, pointer and focus navigation | 4 · input | P1 · prehardware | `UX-011` |
| [UX-018](https://github.com/zachshallbetter/bc250-platform/issues/88) | Automate UI event replay, golden scenes and accessibility regressions | 4 · regression | P1 · prehardware | `UX-012`, `UX-013`, `UX-017` |
| [UX-019](https://github.com/zachshallbetter/bc250-platform/issues/89) | Promote instrumented scenes to controller-first TV presentation | 5 · TV | P1 · integrate | `UX-012`, `UX-017`, `CONSOLE-008` |
| [UX-020](https://github.com/zachshallbetter/bc250-platform/issues/90) | Host game/media components with optional engineering instrumentation | 6 · integration | P2 · integrate | `UX-019`, `MEDIA2-008`, `UX-001` |

All tickets remain **planned**; UI implementation, toolkit selection, real hardware performance and media functionality are **not yet validated**.

## Dependency backbone

```mermaid
flowchart TD
    A["PLAT-010 · Rust core contracts"] --> B["UX-010 · Toolkit spike"]
    A --> C["UX-011 · Instrumented scenes"]
    B --> D["UX-012 · Embedded console preview"]
    C --> D
    B --> E["UX-013 · Workbench shell"]
    C --> E
    E --> F["UX-014 · Hardware Explorer"]
    E --> G["UX-015 · Experiment Studio"]
    E --> H["UX-016 · Timeline and replay"]
    C --> I["UX-017 · Focus/input"]
    D --> J["UX-018 · UI regression"]
    E --> J
    I --> J
    D --> K["UX-019 · TV presentation"]
    I --> K
    L["CONSOLE-008 · Original console UI"] --> K
    K --> M["UX-020 · Game/media hosts"]
    N["MEDIA2-008 · Codec fallback"] --> M
    O["UX-001 · Steam baseline"] --> M
```

Only the **UX/PLAT dependency backbone** is rendered above; see each ticket's `depends_on` for additional CAP and LAB dependencies.

## Existing issue owners and explicit scope exclusions

| Existing task | Remains responsible for | What the new tickets consume |
|---|---|---|
| UX-001 | Stock Steam Big Picture and controller launch baseline | Existing reliable game launch path; no rewrite of Steam |
| [CONSOLE-008](https://github.com/zachshallbetter/bc250-platform/issues/28) | Original optional controller-first launcher content | Shared scene and focus runtime, not a second renderer/business model |
| LAB-003 / LAB-005 / LAB-006 | Manifest, policy and trusted approvals | Typed client interfaces; no new UI authorization engine |
| LAB-004 / LAB-007 | Evidence persistence and generic correctness harness | Read-only UI timeline and test projections |
| LAB-012 | Remote dashboard and conversational client | Same source-of-truth API contracts, not an unrelated platform |
| MEDIA2-008 / MEDIA2-009 / MEDIA2-011 | Codec fallback, media regression and streaming integration | Instrumented media host and telemetry display, not another decoder |
| CAP-001 | Source-qualified capability and variant semantics | Hardware graph/variant explorer projections |

The `UX-001` issue link must be resolved from GitHub before publishing; its stable canonical ID is in the backlog. No safety behavior is delegated to the UI.

## Stage gates

| Stage | Required proof before promotion |
|---|---|
| Host-only architecture/prototype | CLI/headless and mock UI pass deterministic contracts; no BC-250 or proprietary assets |
| UI parity | Same original scene semantics and focus transitions across embedded and standalone modes |
| Workbench | Explorer, experiment, trace and replay use source-qualified data with MODEL_ONLY labeling |
| TV/product | Controller-only navigation, keyboard/pointer equivalence and test harness pass; instrumentation hidden without reducing service security |
| Hardware/media integration | Approved physical baseline, tested media pipeline, reproducible performance and recovery evidence; no unsafe assumptions |

**No Projects have been created.** Grouping into delivery projects remains a future agreed step.
