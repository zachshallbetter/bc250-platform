# Project charter

## Mission
Make AMD BC-250 boards safe, reproducible Linux computing platforms for gaming, graphics, media, local AI and hardware research.

## Workstreams
- PLAT: Operating system, boot, packaging, telemetry, rollback.
- GPU: AMDGPU, Mesa, Vulkan, DXVK/VKD3D, graphics recovery.
- MEDIA: VCN hardware bring-up, decode/encode, VA-API.
- COMP: Vulkan, ROCm/HIP, correctness, profiling and inference.
- FW: ACPI, SMU, core unlocks, IOMMU, firmware investigation.
- PWR: Power, thermals, fan safety and reliability.
- UX: Steam, display/audio, controllers and mobile status.
- LAB: Agent orchestration, experiments, approvals and artifacts.

## Scope limits
The 16 GB physical GDDR6 and board wiring cannot be upgraded in software. Disabled silicon and VCN may be physically defective. No VCN or ROCm success is guaranteed. Do not assume that other boards match the reference system.

## Success
A stable gaming environment, separate recoverable research environment, measurable improvements with correctness tests, auditable autonomous experiments and upstream-ready reproducible findings.