# Capability enablement program

**Status:** Proposed research, not verified on our reference board. These investigations extend PLAT, FW, GPU, PWR, COMP, MEDIA and UX rather than replacing them.

## Capability ladder

Every claimed feature must move through evidence states:
1. **Physical presence** — silicon/IP block or controller identified by trustworthy source or read-only observation.
2. **Discoverable** — firmware/kernel exposes registers, descriptors or capabilities.
3. **Initializable** — safe power, firmware and driver bring-up.
4. **Operational** — actual output validated against independent reference.
5. **Reliable** — bounded and soak tests show correct behavior without unsafe temperatures/errors.
6. **Integrated** — end-user API, packaging and fallback available.
7. **Released** — documented compatibility matrix and recovery, multiple board revisions when appropriate.

Never equate a BIOS setting, version string, exposed API or a successful register read with a functional feature.

## Workstreams

### CAP — Capability discovery and firmware research
Read-only BIOS/UEFI, ACPI, SMU, PSP, memory-controller, PCIe, sensors, display and power-domain inventory; evidence classification; hypothesis generation; debug interfaces; board-specific differences; thermal and GDDR6 diagnostics; controlled firmware analysis. Parent workstream for research artifacts, not carte blanche to flash firmware.

### SDK — Developer enablement
Pinned reproducible builds for kernel/Mesa/Vulkan/HIP/ROCm, independent test fixtures, profiler/debugger access, memory/compute correctness and package provenance. Optimize for an external contributor rebuilding results without our reference hardware.

### MEDIA2 — Compute media and streaming
A *separate* fallback path from native VCN: CPU and GPU compute-based codec pipelines, capture, FFmpeg/GStreamer interop, local network streaming, profile/power quality tradeoffs. GPU compute coding does not establish hardware VCN support or guarantee real-time encode.

## Layered opportunity inventory

| Layer | Candidate capability | Initial evidence classification | Prerequisites |
|---|---|---|---|
| UEFI/ACPI | CPU P-/C-state scaling, S3/hibernation, IOMMU, fTPM, Secure Boot | Community-reported, board/firmware dependent | PLAT inventory, rollback |
| SMU/PSP | Power gating, clock governor, CU/core harvest visibility, clock/reset dependencies | Research hypothesis / selectively community-reported | Signed-off register access, recovery |
| GDDR6/UMC | Temperature readings, training characterization, memory fault counters | Unverified or invasive experiments | External instrumentation, correctness testing |
| Linux AMDGPU/KFD | Fault recovery, queue scheduling, GPU profiling, memory accounting | Partial support / research blocker | GPU baseline and synthetic fault tests |
| Mesa/DRM | Vulkan feature correctness, DSC/VRR/HDR, display hotplug | Hardware- and adapter-dependent | Kernel/driver/adapter matrix |
| ROCm/HIP/LLVM | GFX1013 developer toolchain and optimized kernels | Community patch-dependent | COMP correctness, SDK pinning |
| Media | VCN dedicated engine and software/compute alternatives | VCN unresolved; alternatives to benchmark | MEDIA baseline, controlled workloads |
| UX | Controller wake, game streaming, audio/CEC | External hardware/driver dependencies | UX and power safety |

### Guardrails on speculative work
- Firmware reflash, PSP/SMU code changes, memory timings, direct mode-register writes or voltage changes are L3 supervised maintenance unless independently reviewed and explicitly reclassified.
- No autonomous "scan all registers" operations. Limit each probe to documented allowlists and test-specific reversible action.
- Do not assert per-chip GDDR6 sensors, ECC, 4K120/DSC, VR support, fTPM integrity or S3 stability solely from online claims.
- Modern software APIs cannot provide missing physical RAM, PCIe lanes, display hardware, security identity or functional harvested silicon.

## Capability record

Every capability should store: capability ID, subsystem, source URL + revision/date, claim status, board/BIOS/SMU/kernel/driver fingerprint, prerequisite conditions, probe method, actual evidence artifacts, correctness result, reliability result, thermal constraints, rollback path, upstream status and owner. Explicitly separate *source-claimed*, *reproduced-on-our-board*, *independently-verified*, *blocked*, *hardware-absent*.

## Research priorities and gates

**CAP-A** read-only inventory and evidence model before hardware access. **CAP-B** instrument CPU/GPU/memory thermal and power without modifying firmware. **CAP-C** investigate ACPI/SMU boot/power behaviors and recovery only after proven rollback. **CAP-D** controlled per-board memory and fault analysis after external recovery and review.

**SDK-A** reproducible source/build matrix. **SDK-B** numerical, shader, multimedia and GPU fault correctness harness. **SDK-C** supported contributor toolchain and profiler integration.

**MEDIA2-A** codec workload matrix and baselines. **MEDIA2-B** one minimal working end-to-end capture/stream path. **MEDIA2-C** correctness, latency, reliability and power evaluation. **MEDIA2-D** selective deployment to console UI with explicit CPU/VCN fallback, never mandatory for basic gaming.

## Completion requirements
A feature is "enabled" only when its expected output is measured, its configuration can be reproduced, its impact on stable operation is understood, and it has a known fallback. Negative findings are valid deliverables.

See [Safety](SAFETY.md), [Roadmap](ROADMAP.md), [Architecture](ARCHITECTURE.md), [Evidence methodology](CAPABILITY-EVIDENCE.md).