# SDK and reproducible developer platform

**Purpose:** Enable independent, safe kernel, graphics and GFX1013 compute development with traceable toolchains.

## Toolchain matrix
Track pinned Linux kernel/AMDGPU/KFD, Mesa/RADV, Vulkan loader/tools, LLVM/Clang, HIP runtime, rocBLAS, PyTorch and llama.cpp. Each combination has a source reference, patch series, build artifact hash, target instruction architecture, host build image and tested board configuration.

## Distribution model
- Off-device builds produce checksummed versioned artifacts in a quarantined registry.
- Stable and experimental artifacts use separate repositories/channels and signing keys.
- Do not distribute proprietary firmware or components without rights.
- Never automatically install new kernels/ROCm on the stable gaming OS.
- Publish build instructions, container manifests and patch inventories before releasing binaries.

## Core validation
- Compile-only and static tests in CI; hardware tests require explicitly enrolled experimental BC-250.
- CPU reference numerical tests: integer, FP16/32, matmul, reductions, quantization, random seeds and overflow conditions.
- GPU memory synchronization and queue ordering tests, including correct error handling and timeouts.
- Vulkan feature correctness, shader compilation, graphics and mesh-shader tests only if actual support is demonstrated.
- Profiling: GPU clocks/CUs, memory pressure, bandwidth, latency, numerical correctness, faults and resets.
- Preserve negative tests and attach upstream-version pins.

## Developer APIs
A small capability-query API should expose *validated* hardware/software features, without pretending unsupported instructions exist. Tooling emits evidence links, reproducible manifests and safe fallbacks.

## Community contributions
Document host prerequisites, offline build steps, test data licensing, how to submit benchmark results, source patches and CI limitations. Avoid giant downstream forks where upstream-sized patches work.

## Out of scope
A proprietary PS5 SDK substitute; redistribution of Sony or AMD restricted binaries; promises of official ROCm support; claiming that Vulkan feature exposure guarantees correct shaders.

See [Capability evidence](CAPABILITY-EVIDENCE.md), [Safety](SAFETY.md) and existing COMP/GPU issues.