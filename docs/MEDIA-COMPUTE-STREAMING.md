# MEDIA2 — Compute-based media and streaming

## Mission
Provide an independently testable fallback for capture, transcoding and game streaming if native BC-250 VCN remains unavailable. MEDIA2 is distinct from MEDIA's dedicated VCN bring-up; improving one does not imply the other works.

## Initial codec paths

1. **CPU baseline** — FFmpeg software encode/decode for H.264 and optionally AV1/VP9/HEVC where codec libraries and licenses permit; quantify CPU load/power.
2. **GPU compute prototype** — investigate Vulkan compute implementations for specific image/video operations; a full codec is not implied by successful GPU filters.
3. **Capture and compositing** — PipeWire/Wayland or compatible frame capture path; verify color space, timestamps, audio/video sync and input latency.
4. **Streaming integration** — protocol/server such as Sunshine-class remote gaming only after compatible capture/encoder interfaces are proven; record client interoperability and fallback.
5. **VCN integration** — optional future native backend with independent codec correctness gate and explicit runtime detection.

## Key engineering challenges
Motion estimation, entropy coding and rate control are much harder than raw color-space conversion. Partial GPU compute offload may be slower and consume more power than CPU software encoding. Avoid claiming a hardware encoder or 4K streaming without measurements.

## Benchmarks
Profiles: 720p30, 1080p30, 1080p60, 1440p/4K only if supported; local capture plus streaming. Measure end-to-end latency, encode/decode throughput, frame drops, game FPS impact, CPU/GPU utilization, watts, thermals, audio drift, visual quality (reference metrics and sample audit), crashes, and sustained session behavior.

## Acceptance ladder
- Correct reference frames / bitstream.
- End-to-end live video with synchronized audio.
- Configurable bandwidth, frame rate and resolutions.
- Measured stability, thermals and performance.
- Optional packaged gaming profile with graceful fallback.

## Dependencies
MEDIA-001 (VCN baseline), GPU-001, COMP-001/003, LAB-003/004, PWR-002/003, UX-001/002, external network/adapter availability and independent recovery for fault-prone GPU experiments.

## Constraints
Do not rely on DRM or protected-content extraction. Use original/open, properly licensed video fixtures. No unsafe thermal tuning, raw GPU commands without L2 authorization, or unattended crashing tests.