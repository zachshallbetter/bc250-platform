# CONSOLE — PS5-compatible runtime research

**Status:** Investigative. This is not a port of Sony's PS5 operating system. GTA VI is a long-term stretch target, not a supported title or delivery promise.

## Three distinct goals

1. **Living-room UX:** original controller-first launcher, standby behavior, notifications and per-title settings on Linux. Do not copy Sony assets or present the result as Sony-affiliated.
2. **Compatible runtime:** investigate independently implemented loaders, services, CPU execution, memory behavior, native GPU command handling, audio and controllers, using synthetic/open-source homebrew fixtures.
3. **Retail-title feasibility:** evaluate only with legally obtained and authorized materials, subject to local law, rights, licensing, platform protections, and individual board capability. Do not distribute protected content.

Booting the proprietary PS5 OS is **out of scope**. Shared APU lineage does not provide console-specific secure boot, system services, protected storage, identity, or licensing.

## Reference implementations to audit

- [BC5](https://github.com/RedMadKnight/BC5) describes a Linux user-space native GPU pathway on BC-250 and reports progress with selected titles. Claims are maintainer-reported, not validated here.
- [KytyPS5-Native](https://github.com/stephenvalente/kytyps5-native) describes a Kyty-derived BC-250 native backend with a Vulkan fallback. Claimed title support is not validated here.
- [Kyty](https://github.com/InoriRus/Kyty) is a separate upstream reference; inspect provenance and licensing.

These projects may overlap; perform architectural and commit-level comparison before selecting a base. Do not conflate demonstrations, promotional claims, recorded benchmarks and independent reproduction.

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
