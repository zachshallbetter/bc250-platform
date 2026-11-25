# Project charter

## Mission
Make AMD BC-250 boards safe, reproducible Linux computing platforms for gaming, graphics, media, local AI, hardware research and independent console compatibility investigations.

## Workstreams
- PLAT: Operating system, boot, packaging, telemetry, rollback.
- GPU: AMDGPU, Mesa, Vulkan, DXVK/VKD3D, graphics recovery.
- MEDIA: VCN hardware bring-up, decode/encode, VA-API.
- COMP: Vulkan, ROCm/HIP, correctness, profiling and inference.
- FW: ACPI, SMU, core unlocks, IOMMU, firmware investigation.
- PWR: Power, thermals, fan safety and reliability.
- UX: Linux gaming setup, display and audio, controllers and mobile status.
- LAB: Agent orchestration, experiments, approvals and artifacts.
- CONSOLE: Original controller-first UI and independent compatibility research with lawful fixtures. The [research scope](CONSOLE-COMPATIBILITY.md) records platform-specific hypotheses, dependencies and feasibility gates.
- CAP: Evidence-based capability discovery, BIOS/SMU/PSP and memory-controller mapping, per-board feature classification.
- SDK: Reproducible GFX1013 kernel/Mesa/ROCm toolchains, profiler and numerical/graphics correctness fixtures.
- MEDIA2: Compute-assisted multimedia, CPU codec fallback, capture, network streaming and performance validation.
- VIRT: Virtual Robin device models, QEMU integration, scoped offline firmware emulation, and behavioral fidelity checks against source and hardware evidence.

VIRT targets behavioral equivalence at supported firmware, register, and device interfaces, including observable failure modes. Cycle timing and electrical behavior are outside that target. [VIRT-004](https://github.com/zachshallbetter/bc250-platform/issues/101) reuses [CAP-021’s source-qualified PSP boot graph](https://github.com/zachshallbetter/bc250-platform/issues/109) as the PSP portion of its virtual boot feasibility assessment. See [work ownership](WORK-OWNERSHIP.md#virtual-robin-boundary) for the handoff.

## Scope limits
The 16 GB physical GDDR6 and board wiring cannot be upgraded in software. Disabled silicon and VCN may be physically defective. VCN, ROCm and compatibility claims require reproducible evidence. Board-specific results apply to the tested reference system. Keep third-party operating systems, game files, keys, firmware and protected libraries outside project distribution. The [compatibility policy](CONSOLE-COMPATIBILITY.md) excludes circumventing copy protection or licensing restrictions.

## Success
A stable gaming environment, separate recoverable research environment, measurable improvements with correctness tests, auditable autonomous experiments and upstream-ready reproducible findings. Console research can succeed with a defensible negative conclusion or smaller independently verified compatibility milestones. See CONSOLE-COMPATIBILITY.md.

## Execution governance
Before grouping into projects, technical work remains tracked by workstream and issue ID. The [review](REVIEW-2026-11-21.md) records refined dependency gates, overlap corrections and unresolved engineering risks. [Ownership boundaries](WORK-OWNERSHIP.md) distinguish implementation owners from evidence, tooling and integration support. The authoritative planning record is [backlog/issues.json](../backlog/issues.json). Risk levels in it describe review requirements, not executable permissions.


## Adaptive setup / source-discrepancy handling
Hardware-specific installation begins with [staged hardware fingerprinting](HARDWARE-CHECK.md), not assumed GenCAD or community part identity. The pre-power visual stage gates safety-critical connector/cooling uncertainties; a separate controlled post-power inventory may follow attended electrical clearance. Each variant remains source-qualified, and only a human-reviewed conservative install profile may be proposed. JSON Schema and a synthetic example are provided for offline checks, but no physical installer or authenticated approval system is yet implemented.


## Engineering workbench as product foundation
The [instrumented UI platform](UI-PLATFORM.md) treats the desktop engineering bench as the development and testing environment for the eventual controller-first game/media interface. Original scenes, components, focus semantics, state and input recording are shared; only presentation, layout and authorized service access differ. Rust is the default for new BC-250-owned durable logic. Workstream ownership remains with PLAT/UX for platform/UI, LAB for experiment authorization/evidence, CONSOLE for original optional shell content, and MEDIA2 for real media backends. See [ADR](decisions/ADR-001-RUST-UI-PLATFORM.md) and [filed tickets](UI-TICKETS.md).
