# Why 16 GB of GDDR6 is not enough here: the console memory path (2026-12-04)

[CONSOLE-002](https://github.com/zachshallbetter/bc250-platform/issues/22) (partial) · [CONSOLE-014](https://github.com/zachshallbetter/bc250-platform/issues/34) · board-side numbers **measured on one project board**; runtime internals are **lane-reported**; PS5 figures are **source-claimed**

The BC-250 carries the same memory configuration as a PS5, yet the console workload outgrows it. This record sets out why, separates what was measured from what is claimed, and assigns the next work. It draws on the [memory split record](../board/MEMORY-SPLIT-2026-11-30.md) and the run 27–29 captures.

## PS5 and BC-250, graded

| Item | PS5 | Grade | BC-250 (this board) | Grade |
|---|---|---|---|---|
| CPU | Zen 2, 8c/16t, up to 3.5 GHz | source-claimed | Zen 2, 6c/12t (two cores fused off, unlock is FW-005) | measured |
| GPU | Custom RDNA 2, 36 CUs | source-claimed | gfx1013 "Cyan Skillfish", 24 active CUs | measured |
| Memory | 16 GB GDDR6, 256-bit, 448 GB/s | source-claimed | 16 GB GDDR6; eight x32 16 Gbit Micron devices in the CAD, so 256-bit | capacity measured; part and width from CAD |
| Memory split | Unified; the GPU uses any address | source-claimed | 4 GiB VRAM carve set in CMOS; OS sees ≈ 11.4 GiB | measured |
| Game's share | Roughly 12.5 GB; the rest reserved for the system | community-reported | Whatever Linux, the desktop and the runtime leave | measured per run |
| Storage | Custom SSD, 5.5 GB/s raw, hardware decompression | source-claimed | M.2 at PCIe 2.0 ×2 (≈ 1 GB/s ceiling); decompression on the CPU | measured link |
| Silicon relationship | — | — | "Oberon-derived" | community claim, not established |

The operator's comparison table (2026-12-04) is the source of the PS5 column. Several of its figures come from independent silicon analysis rather than Sony documentation and are graded accordingly.

## Where the memory goes

On a PS5 the game writes a texture or command buffer into memory and the GPU reads those bytes in place. Here the same data passes through Linux, Vulkan (RADV) and amdgpu:

- **Guest memory** is the runtime's shared direct memory: 4–5.8 GB of non-reclaimable Shmem (measured, runs 25–29).
- **Imports, not copies, where possible** (lane-reported): shared direct memory is imported zero-copy through `/dev/udmabuf`; private memory through host-pointer (userptr) imports. Both pin pages. A budget (`APS5_HOST_IMPORT_MIB`) caps imports, because pinning heavily under pressure caused the kernel stall in runs 19 and 25.
- **Mirrors** are created only when an import is refused, mostly by that budget. Each mirror slab also keeps a CPU-side staging copy, which keeps CPU refreshes ordered behind GPU work already recorded; it cannot simply be dropped.
- **Textures are not the cost**: run 29's caches held ~39 MiB of sampled textures and ~200 MiB of storage images (lane-reported).

So the duplication is mirror memory plus its staging copy, created where imports are refused. "One copy" means raising import coverage while keeping total pressure low enough that pinning does not stall, not adding a new path.

**Run 29 (measured):** the crawl after ~4.5 min was not page-in I/O. Swap-in was 0–13 MB/s with swap flat at ~9.3 GB; the thread sampler caught no D-state (I/O wait) threads in 301 samples; the runtime summary showed 0.0 ms GPU work per present and one queue worker at 100% in `Graphics.Draw.draw_and_resource_release`. The lane traced it to a mirror-eviction sweep that rescanned all ~64k entries per victim once the soft budget stayed exceeded, and has committed a single-pass fix (not yet run on the board).

## Scanout and the carve

Scanout framebuffers must pin inside the VRAM carve on this chip, as the [memory split record](../board/MEMORY-SPLIT-2026-11-30.md) states. Upstream source at Linux v7.0 and its history confirm it:

- `amdgpu_drv.c` lists `0x13FE` as `CHIP_CYAN_SKILLFISH | AMD_IS_APU`.
- `amdgpu_dm.c` sets `gpu_vm_support = (amdgpu_sg_display == 1)` when the display IP (`DCE_HWIP`) version is 2.0.3, and `(amdgpu_sg_display != 0) && AMD_IS_APU` for other APUs.
- Commit [`66369db7fdd7`](https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/commit/?id=66369db7fdd7) ("drm/amd/display: disable SG displays on cyan skillfish", 2024-10-04) added that 2.0.3 case, so 2.0.3 is Cyan Skillfish's display IP. The maintainer's message says S/G display was never validated on Linux for these chips and leaves `sg_display=1` for experimentation.
- It closed [drm/amd#3356](https://gitlab.freedesktop.org/drm/amd/-/issues/3356) (2024): full system freezes on a BC-250 (`1002:13FE`) from Linux 6.6, bisected to an S/G display change.
- `amdgpu_display_supported_domains` adds GTT for a scanout buffer only when S/G display is on and the buffer carries `AMDGPU_GEM_CREATE_CPU_GTT_USWC`; with it off, scanout is VRAM-only.

The first-boot log's "DCN 2.0.1" is the display core's chip name (`DCN_VERSION_2_01`, chosen by device ID), not the IP-discovery version. The board runs Ubuntu `7.0.0-44`, whose patches have not been diffed against v7.0; the unprivileged sysfs read in [CONSOLE-014-E001](../../experiments/console-014/E001-scanout-placement.json) confirms the version and placement on the board.

**Consequence:** shrinking the carve below the scanout need is not available through S/G display without re-entering a known full-system freeze. An `sg_display=1` test would be an L2 experiment with attended recovery, and is not proposed unless upstream validates it.

## Work direction

| # | Work | Owner | State |
|---|---|---|---|
| 1 | Raise import coverage (udmabuf and userptr) without the pinning stall; reduce mirror plus staging memory | Runtime lane (emulator project) | Single-pass eviction fix committed, untested on board |
| 2 | Texture-format survey | Runtime lane | Deferred: texture caches are small; revisit only if a profile points there |
| 3 | Confirm on the board that the display IP is 2.0.3 and scanout is VRAM-only ([E001](../../experiments/console-014/E001-scanout-placement.json)). Moving scanout to GTT needs `sg_display=1`, a known freeze on this chip (drm/amd#3356) | This repository ([#227](https://github.com/zachshallbetter/bc250-platform/issues/227)) | Version read is unprivileged on next boot; placement read needs an operator `sudo`. `sg_display=1`: not proposed |
| 4 | Lower render resolution | Runtime lane | Not available: the runtime reports any output below 3840×2160 as 1080p, and the title then renders a quarter-size picture (run 18). Resolution did not change memory in earlier runs |
| 5 | Storage streaming versus swap ([E002](../../experiments/console-014/E002-storage-streaming.json)), deciding whether faster storage is worth buying | This repository ([#228](https://github.com/zachshallbetter/bc250-platform/issues/228)) | Logger extended ([`tools/memside_log.sh`](../../tools/memside_log.sh)); runs on the next boot |

Board check for the next boot, from the lane: confirm `/dev/udmabuf` exists and the runtime's user can open it read-write. If it cannot, shared direct memory is silently copied instead of imported.

## Limitations

- One board, three heavy runs, all of one title under one runtime; numbers are run-specific.
- Runtime internals (imports, mirrors, staging, caches, the eviction cause) are the lane's reports from its code and logs, not reproduced here.
- The S/G display conclusion rests on upstream v7.0 source, its commit history and the upstream bug report; the board's own version read is pending, and Ubuntu's kernel patches may differ.
- No claim is made that the title runs or is playable.
