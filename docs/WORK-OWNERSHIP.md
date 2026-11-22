# Work ownership before project grouping

These are **technical workstreams**, not schedule projects or boards. They share a common experiment infrastructure and evidence registry.

## Boundaries
- PLAT owns stock Linux and recoverable installation; CAP does not replace the machine inventory.
- FW owns actual platform-firmware validation and changes; CAP maps and grades possibilities without automatically altering firmware.
- GPU owns rendering, AMDGPU and reset implementation; SDK provides standard synthetic fixtures and developer tooling.
- COMP owns validated ROCm/Vulkan compute outcomes; SDK owns reproducible build/toolchain distribution.
- MEDIA owns **dedicated VCN**; MEDIA2 owns independent CPU/compute media and remote streaming.
- PWR owns safety-critical cooling and actual governor operation; CAP catalogs limits, not new unsafe power settings.
- UX owns the stable TV experience; CONSOLE may build an opt-in original launcher and experimental PS5-compatible runtime.
- LAB owns authentication, approvals, experiment runner, provenance, audit trail and independent recovery integration.
- CAP owns capability taxonomy and evidence grades shared across all workstreams.
- VIRT owns virtual Robin device contracts and models, QEMU integration, approved offline firmware emulation, and validation of virtual behavior and failure traces.

## Virtual Robin boundary

- [CAP-021](https://github.com/zachshallbetter/bc250-platform/issues/109) owns the canonical PSP boot graph, its schema, and the evidence and unknowns attached to its stages and edges. [VIRT-004](https://github.com/zachshallbetter/bc250-platform/issues/101) consumes that graph directly as the PSP portion of the virtual boot dependency assessment. VIRT owns the emulator feasibility and interface requirements derived from it. Corrections to the PSP graph go through CAP-021.
- CAP supplies source-qualified evidence, including [CAP-019’s static Super I/O initialization trace](https://github.com/zachshallbetter/bc250-platform/issues/95). [VIRT-011](https://github.com/zachshallbetter/bc250-platform/issues/112) owns the scoped execution of the host BIOS module against a virtual Super I/O interface and comparison with that trace. Execution of the EC program depends on acquisition of the separate `SIO1_R` image.
- LAB retains experiment authorization, worker isolation, and evidence retention. PLAT and FW retain physical platform and firmware validation. PWR retains board cooling and fan safety. VIRT reports the scope and fidelity of virtual results against those workstreams’ evidence.

## Change-review rule
Cross-workstream patches should identify the capability owner and affected supporting workstreams. A proposed new ticket should first search for the same outcome with different subsystem language. Duplicate outcomes should be consolidated into existing owner work rather than assigned to another group.

## Release gating
Safety and correctness are acceptance requirements independent of workstream: stock boot recovery, numeric/image correctness, bounded temperature measurements, licensing/provenance and reliable fallback. The agent may recommend release readiness but cannot approve its own high-risk hardware experiments or unilaterally redefine the gates.

## Backlog structure
Each record has `id`, `workstream`, `priority`, `depends_on`, `execution_stage`, `outcome_type`, `risk_level`, `safety_gate`, `acceptance`, and `definition_of_done`; `scope_note` is optional. Tickets filed on GitHub use the same ID and refer to canonical JSON. Workstream grouping and project membership are intentionally separate future decisions.


## Unified laboratory + entertainment UI boundary
The [shared UI platform](UI-PLATFORM.md) makes **UX** the owner of renderer-neutral scene/component contracts, native workbench panels, instrumented preview, semantic input/focus, deterministic UI replay, and the same-scene TV presentation. **PLAT-010** establishes the shared Rust workspace and headless API surface. UX does **not** authorize physical operations, implement codecs, replace existing Steam, duplicate evidence storage, or create another console runtime.

- CONSOLE-008 owns optional original game/TV launcher product scenes and assets, consuming the shared UX contract rather than writing a parallel UI system; UX-001 retains stock Steam Big Picture readiness.
- MEDIA2 owns real codecs, capture, streaming and capability fallback. UX-020 only hosts instrumented media/playback views and shows validated backend results.
- LAB owns experiment manifests, authorization, worker isolation, durable artifacts and the authoritative test state. UX-015/016 are untrusted typed clients with simulation fixtures.
- CAP supplies board/source discrepancy, fingerprint, and capability evidence; UX-014 is a source-graded viewer only.
- Rendering technology (egui/wgpu or alternative) remains pending the UX-010 measurement spike.

See the [12 new filed tasks](UI-TICKETS.md). No Project boards are created by these workstream assignments.
