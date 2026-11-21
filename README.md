# BC-250 Platform Enablement

A reproducible, safety-first Linux enablement and autonomous hardware research program for AMD BC-250 boards.

> **Status:** Planning / pre-commissioning. No hardware capability, VCN decoding, ROCm stability or recovery mechanism has been validated on our reference board yet.

## Objectives

1. A reliable living-room Linux gaming computer with measured power and thermal behavior.
2. An off-device engineering controller and constrained on-device experiment worker.
3. Reproducible graphics, media (VCN), compute (ROCm/Vulkan), firmware and power research.
4. Publicly reviewable tests, documented negative results and upstream-friendly patches.

## Architecture

- **Development host (off device):** source control, compilation, agents, experiment scheduling, analysis and artifacts.
- **Experimental BC-250 environment:** constrained test worker, diagnostics and instrumentation.
- **Stable BC-250 environment:** everyday gaming and known-good boot target.
- **Independent recovery path:** required for unattended kernel-hang tests; not assumed available.

Read [Project](docs/PROJECT.md), [Architecture](docs/ARCHITECTURE.md), [Safety](docs/SAFETY.md), [Roadmap](docs/ROADMAP.md), and [Agent instructions](AGENTS.md).

## Project status and issues

The [machine-readable backlog](backlog/issues.json) contains **86 planned work items** across 8 workstreams. The [first 20 GitHub issues](../../issues) have been filed as the initial engineering tranche. Remaining items are tracked in JSON until triaged. None of these issues implies that code or hardware fixes have been implemented.

## First steps

1. Verify board revision, PSU/switch wiring, cooling and firmware before modification.
2. Establish stock Linux baseline and repeatable tests.
3. Prove stable/experimental boot isolation and attended recovery.
4. Implement experiment manifests, controller and read-only inventory worker.
5. Reproduce upstream VCN and ROCm research before novel modifications.

## Related research

- [BC-250 community documentation](https://elektricm.github.io/amd-bc250-docs/)
- [VCN research](https://github.com/thelamer/bc250-vcn)
- [ROCm research](https://github.com/akandr/bc250-rocm)

Do not commit proprietary firmware, credentials, personal device identifiers or unverified claims.

## Licensing

A project license has not yet been selected. Third-party driver, kernel, firmware and ROCm components retain their own licenses. Do not assume redistribution permission.