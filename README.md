# BC-250 Platform Enablement

A reproducible, safety-first Linux enablement and autonomous hardware research program for AMD BC-250 boards, including firmware capability discovery, reproducible GPU toolchains, and software/compute media acceleration.

> **Status:** Planning / pre-commissioning. No hardware capability, VCN decoding, ROCm stability, PS5 runtime or recovery mechanism has been validated on our reference board yet.

## Objectives

1. A reliable living-room Linux gaming computer with measured power and thermal behavior.
2. An off-device engineering controller and constrained on-device experiment worker.
3. Reproducible graphics, media (VCN), compute (ROCm/Vulkan), firmware and power research.
4. Research independently implemented PS5-compatible runtimes with open fixtures; GTA VI is an aspirational, gated feasibility target, not a promised deliverable.
5. Publicly reviewable tests, documented negative results and upstream-friendly patches.

## Architecture

- **Development host (off device):** source control, compilation, agents, experiment scheduling, analysis and artifacts.
- **Experimental BC-250 environment:** constrained test worker, diagnostics and instrumentation.
- **Stable BC-250 environment:** everyday gaming and known-good boot target.
- **Independent recovery path:** required for unattended kernel-hang tests; not assumed available.

Read the [engineering review](docs/REVIEW-2026-11-21.md) and [ownership boundaries](docs/WORK-OWNERSHIP.md). Read [Project](docs/PROJECT.md), [Architecture](docs/ARCHITECTURE.md), [Safety](docs/SAFETY.md), [Roadmap](docs/ROADMAP.md), [Capability enablement](docs/CAPABILITY-ENABLEMENT.md), [Evidence standards](docs/CAPABILITY-EVIDENCE.md), [Developer SDK](docs/SDK-PLATFORM.md), [Compute media/streaming](docs/MEDIA-COMPUTE-STREAMING.md), [Console research](docs/CONSOLE-COMPATIBILITY.md), and [Agent instructions](AGENTS.md).

## Project status and issues

The [machine-readable backlog](backlog/issues.json) contains **143 work items across 12 workstreams**. **77 GitHub issues** have been filed, including 15 console research tasks and 42 CAP/SDK/MEDIA2 tasks. The remaining 66 tasks are tracked in JSON for triage. All 143 entries now include dependency, risk, execution stage, and definition-of-done metadata. These are technical workstreams; GitHub Projects have not yet been organized. Filed issues do not imply completed implementations.

## First steps

1. Verify board revision, PSU/switch wiring, cooling and firmware before modification.
2. Establish stock Linux baseline and repeatable tests.
3. Prove stable/experimental boot isolation and attended recovery.
4. Implement experiment manifests, controller and read-only inventory worker.
5. Reproduce upstream VCN, ROCm and compatibility research before novel modifications.

## Related research

- [BC-250 community documentation](https://elektricm.github.io/amd-bc250-docs/)
- [VCN research](https://github.com/thelamer/bc250-vcn)
- [ROCm research](https://github.com/akandr/bc250-rocm)
- [BC5 research](https://github.com/RedMadKnight/BC5)
- [KytyPS5-Native research](https://github.com/stephenvalente/kytyps5-native)

Third-party project claims require independent verification. Do not commit proprietary firmware, games, keys, SDK components, credentials, personal device identifiers or unverified capability claims.

## Licensing

A project license has not yet been selected. Third-party driver, kernel, firmware and runtime components retain their own licenses. Do not assume redistribution permission.

## Board hardware reference study

Before starting a hardware simulator, review the [source manifest](research/board/sources.json), [connectivity reconnaissance](research/board/RECONNAISSANCE.md), and [annotated connector inventory](research/board/connectors.json). Third-party boardview and firmware files are linked by upstream provenance rather than copied into this repository until rights and exact hashes can be validated. This is a research study, not an approved electrical wiring guide; no SIM project or implementation tickets have been created yet.
