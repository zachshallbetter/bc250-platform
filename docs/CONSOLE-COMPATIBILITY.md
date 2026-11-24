# CONSOLE — PS5-compatible runtime research

**Status:** Investigative. This is not a port of Sony's PS5 operating system. GTA VI is a long-term stretch target, not a supported title or delivery promise.

## Three distinct goals

1. **Living-room UX:** original controller-first launcher, standby behavior, notifications and per-title settings on Linux. Do not copy Sony assets or present the result as Sony-affiliated.
2. **Compatible runtime:** investigate independently implemented loaders, services, CPU execution, memory behavior, native GPU command handling, audio and controllers, using synthetic/open-source homebrew fixtures.
3. **Retail-title feasibility:** evaluate only with legally obtained and authorized materials, subject to local law, rights, licensing, platform protections, and individual board capability. Do not distribute protected content.

Booting the proprietary PS5 OS is **out of scope**. Shared APU lineage does not provide console-specific secure boot, system services, protected storage, identity, or licensing.

## Reference implementations to audit

- [BC5](https://github.com/RedMadKnight/BC5) describes a Linux user-space native GPU pathway on BC-250 and reports progress with selected titles. Claims are maintainer-reported, not validated here.
- [KytyPS5-Native](https://github.com/superkeka/KytyPS5-Native/blob/a5e09ee426944ffc21c52fae208f075b75c65897/README.md) documents a Kyty-derived BC-250 native backend and a Vulkan fallback. The hardware evidence subsection below records specific observations.
- [Kyty](https://github.com/InoriRus/Kyty) is a separate upstream reference; inspect provenance and licensing.

These projects may overlap; perform architectural and commit-level comparison before selecting a base. Do not conflate demonstrations, promotional claims, recorded benchmarks and independent reproduction.

### KytyPS5-Native as BC-250 hardware evidence

The upstream source at `a5e09ee426944ffc21c52fae208f075b75c65897` describes a Linux runtime that submits adapted graphics command buffers and shaders to gfx1013 under AMDGPU. Vulkan handles presentation and provides a fallback. The repository includes a GPLv2 license. Hardware and game observations below are upstream reports. [Pinned project README](https://github.com/superkeka/KytyPS5-Native/blob/a5e09ee426944ffc21c52fae208f075b75c65897/README.md) · [License](https://github.com/superkeka/KytyPS5-Native/blob/a5e09ee426944ffc21c52fae208f075b75c65897/LICENSE)

| Upstream observation | BC-250 research question |
|---|---|
| The native path uses KFD queues for asynchronous compute in the documented scheduler mode. The stock compute-ring fallback reports CPU-mediated cross-queue waits. The patched path reports two graphics rings and GPU end-of-pipe notifications. [Queue and driver notes](https://github.com/superkeka/KytyPS5-Native/blob/a5e09ee426944ffc21c52fae208f075b75c65897/tools/bc250-amdgpu/README.md) | Can an original fixture reproduce ordered graphics and compute completion, fence visibility and notification delivery with each driver profile? |
| The upstream report associates large guest-memory loading stalls with a constrained GTT configuration and distinguishes the patched shared-memory mapping from the stock mapping. [Memory and driver notes](https://github.com/superkeka/KytyPS5-Native/blob/a5e09ee426944ffc21c52fae208f075b75c65897/tools/bc250-amdgpu/README.md) | Record GTT limits, UMA allocation, cache/coherence behavior and buffer remapping independently. A loading stall alone cannot identify a physical GDDR6 limit. |
| Upstream reports GPU initialization failing on BC-250 when it attempts host-side command-processor firmware loading. Its related PS5-under-Linux test reached a different outcome. [Firmware dependency observations](https://github.com/superkeka/KytyPS5-Native/blob/a5e09ee426944ffc21c52fae208f075b75c65897/tools/bc250-amdgpu/README.md) | Preserve this as a firmware-handoff difference to investigate. Model only the command-processor readiness and failure behavior supported by evidence for our BC-250 profile. |
| The downstream November 19 beta reports HDR behavior that depends on the Gamescope presentation path and display capability. [Beta 10 hardware report](https://github.com/dmorazasanchez/KytyPS5-Native-beta/releases/tag/2026.11.19-beta10) | Record render backend and presentation path separately when assessing a demonstration. Track HDR, rendered frames and generated frames independently. |

Use these leads in CONSOLE-001 (upstream audit), CONSOLE-002 (platform dependencies) and CONSOLE-006 (memory, synchronization and queues). For emulator work, carry forward the hardware-facing observations as hypotheses and test them with original workloads. Record board, BIOS, kernel, driver, queue mode, memory settings and observed outputs before treating a result as reproduced. The existing supervised L2 gate applies to GPU submission on the board.

## Research architecture

Linux stable OS remains unchanged. Compatibility experiments run only in the experimental environment, under LAB policy and an isolated application user. Direct command-buffer submission to AMDGPU carries full-host crash risk and must not run automatically in CI or without supervised L2 approval. Prefer synthetic fixtures and trace comparisons against documented expected behavior.

Subprojects:
- Loader and object layout, independently produced synthetic executables.
- Public/independently implemented service semantics and error codes.
- Memory allocation, coherence, process lifecycle, synchronization and thread behavior.
- Command-buffer inspection, validation, scheduling, fences, resource ownership, and GPU faults.
- Audio/input/haptics, storage semantics and timekeeping.
- Per-title reproducible capability matrix without distributing title material.
- Profiling under 16 GB shared GDDR6 and measured stock/unlocked configurations.

## GTA VI target: gated feasibility

**G0: Evidence audit.** Confirm actual release/platform availability and lawful test prerequisites from primary sources. Do not assume availability of a PC version or an authorized PS5 test image.
**G1: Test harness.** Run synthetic, independently owned/homebrew compatibility tests with measured correctness.
**G2: Reference reproduction.** Reproduce selected upstream demonstrations on the exact BC-250 and pinned software without unlicensed content redistribution.
**G3: Capability gap assessment.** Characterize game-specific dependencies using authorized observations, memory footprint, GPU instructions, system interfaces and CPU budget.
**G4: Authorized title testing.** If lawful access and prerequisites are satisfied, attempt staged launch, scene correctness, input/audio, stability, and performance testing.
**G5: Playability decision.** Report independently reproducible frame-time distributions, crash rate, artifacts and input correctness; do not declare success based only on booting or showing a menu.

Each gate may end in a documented no-go. Physical 16 GB RAM, reduced stock GPU CUs, firmware and security differences may make the target infeasible regardless of agent effort.

## Security, legal and ethical boundaries

- No Sony firmware, keys, SDK headers, game binaries, dumps, encrypted retail packages or proprietary system libraries in this repository, CI, issues or artifacts.
- No instructions or tools for obtaining unauthorized copies, defeating copy protection or bypassing activation/licensing.
- Use original, open-source or properly licensed test software. Consult qualified legal counsel for jurisdiction-specific interoperability, reverse-engineering and anti-circumvention questions.
- Never ask an agent to infer hardware claims from promotional language. Every hardware-dependent claim requires a source and independent experiment.
- Store sanitized evidence, code hashes and non-proprietary traces only. Keep any privately held licensed material outside shared infrastructure.

## Deliverable criteria

- Technical assessment cites exact upstream revisions, dependencies and licensing.
- Every experimental build has a reproducible provenance record, safe launch mode and rollback.
- Performance results identify clock, CPU/CU configuration, kernel, driver, memory settings, temperature and confidence limits.
- Status categories: proposed / source-claimed / reproduced / independently verified / blocked / not feasible.
- Console UI must remain useful without PS5 runtime compatibility.

See [ticket backlog](../backlog/issues.json), [safety policy](SAFETY.md), and [roadmap](ROADMAP.md).

## Shared Rust UI and engineering-preview integration

The optional original controller-first shell (CONSOLE-008) should consume the [shared Rust scene/input/UI platform](UI-PLATFORM.md) defined by UX-011/012/017 and visually validated by UX-018. Product scenes developed in the engineering workbench remain the same components when presented fullscreen; do **not** maintain a separate console-specific state/scene implementation. This decision does not replace Steam Big Picture, implement PS5 proprietary UI, or change the independent runtime research scope. Backend/media provenance and all LAB safety gates remain authoritative.
