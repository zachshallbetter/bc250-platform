# Memory split: GDDR6 UMA carveout and usable system RAM

**Status:** L2 · UMA split lowered 8→4 GB, then to 3 GB, both verified on the board 2026-12-03 (after taking the SPI flash backup); the earlier software mitigations (zram, crashkernel reclaim) remain in place · companion to the [first-boot inventory](FIRST-BOOT-2026-11-30.md), the [APCB memory decode](../firmware/APCB-MEMORY-P3.00.md) and the [BIOS backup record](../firmware/BIOS-BACKUP-2026-12-03.md).

The board's 16 GB GDDR6 is one pool split by the BIOS into a GPU framebuffer (UMA/VRAM carveout) and system RAM. The stock split leaves the CPU side starved, which shows up as near-OOM pressure when a memory-heavy workload loads.

## Observed (2026-11-30, kernel 7.0.0-44, BIOS Aptio 2.18.1263)

| Measure | Value |
| --- | --- |
| System RAM (`MemTotal`), before fixes | 7317472 kB (≈ 7.0 GiB) |
| VRAM total (`card*/device/mem_info_vram_total`) | 8589934592 (8.0 GiB) |
| VRAM **used** | ~226 MB — the GPU barely touches its 8 GB carveout |
| GTT total | ~3.5 GiB (scales with system RAM) |
| Swap | 4 GiB disk swapfile (`/swap.img`) only; **no zram**; `vm.swappiness` 60 |
| `crashkernel` in cmdline | `…4G-32G:512M…` → ~512 MB system RAM reserved for an unused kdump |

So 16 GB splits ~8 GB VRAM / ~8 GB system (≈7.0 GiB visible after kernel/reserved), while the GPU uses almost none of its half.

## Root cause

The split is the firmware **UMA frame-buffer size**. In the [APCB decode](../firmware/APCB-MEMORY-P3.00.md), token `0x0712` (`MemUmaSize`) holds **8192** (8 GB), and the setup variable is the `AmdSetup` question **"UMA Frame buffer Size"** (q607); the UMA offset matches a real board's NVRAM (CAP-018). Lowering it (e.g. to 4 GB) returns that memory to the CPU as system RAM; the GPU keeps a smaller dedicated VRAM and borrows GTT (system RAM) on demand.

**This BIOS does not expose the setting.** Observed at the board 2026-11-30, the entire **Advanced** menu is: *Hardware Monitor*, *CPU Configuration* (only **SVM Mode** and **IOMMU**, both Disabled), *Network Stack Configuration*, *NVMe Configuration*, *SATA Configuration*. There is **no AMD CBS, no GFX/iGPU, no UMA entry** — the UMA question exists in the firmware variables but is not surfaced in setup. So the split cannot be changed by a menu toggle on this build.

## Fixes applied (software; live and persistent, verified across reboot)

Neither touches firmware. Both confirmed present after a reboot.

1. **zram** — 8 GB compressed swap (zstd), priority 100, ahead of the disk swapfile. Live now and made persistent via `systemd-zram-generator` (`/etc/systemd/zram-generator.conf`: `zram-size = 8192`, `compression-algorithm = zstd`), so it auto-creates every boot.
2. **crashkernel reclaim** — `kdump-tools` purged and `update-grub` run, removing the `crashkernel=` reservation. Returns ~512 MB.

Verified post-reboot: `MemTotal` **7841764 kB (≈ 7.5 GiB)** (was 7.0), `/dev/zram0` auto-created at 8 G/prio 100, `crashkernel` gone from cmdline, `Swap` total 11 GiB. `vm.swappiness` returns to the default 60 on boot (the runtime bump to 150 was not persisted); zram's higher priority means it still fills before the disk swapfile.

Net headroom for a memory-heavy load: ~7.5 GiB RAM + 11 GiB swap (8 GiB of it fast compressed zram). This greatly reduces OOM-kill risk; heavy pressure shows as slowdown, not a kill.

## Applied: the UMA rebalance (2026-12-03)

With the SPI flash backup taken first (`~/bc250-bios-backups/`, kept off-repo; see the [BIOS backup record](../firmware/BIOS-BACKUP-2026-12-03.md)), the split was lowered **8 GB → 4 GB** with the community tool [`fanoush/bc250_memcfg`](https://github.com/fanoush/bc250_memcfg):

```
sudo ./bc250memcfg UMA_SIZE 4096   # then reboot
```

The tool writes the split into **battery-backed extended CMOS** (ports `0x72`/`0x73`, block `0x90`–`0xAB`, with its own checksum) — **not** the SPI flash. It is reversible by a CMOS clear, survives reboots and even a BIOS reflash, and needs no modified BIOS (confirmed by the tool's author on stock P3.00/P5.00). The tool owns the block layout and checksum, which is why it is used rather than raw port writes.

**Verified after reboot (2026-12-03):**

| Measure | Before | After |
| --- | --- | --- |
| VRAM carveout (`mem_info_vram_total`) | 8 GiB | **4 GiB** (4294967296) |
| System RAM (`MemTotal`) | 7.5 GiB | **11.4 GiB** (11958240 kB) |
| GTT total (dynamic VRAM ceiling) | ~3.7 GiB | **11.4 GiB** |

### Correction: the split is a minimum, and it — not `ttm.pages_limit` — is the fix

The VRAM split sets the **minimum** carve; all splits are dynamic above it (elektricM `vram.md`). Two consequences, both measured against the earlier crash analysis:

- On gfx1013, amdgpu **disables scatter-gather display** (mainline since 6.13, never validated on this silicon), so **scanout framebuffers must pin inside the real carve** — dynamically borrowed GTT does not qualify. Too small a carve makes the compositor's next framebuffer un-pinnable and the session aborts (`Failed to pin framebuffer`, `-ENOMEM`; no GPU hang, no OOM-kill).
- `ttm.pages_limit` only raises the *dynamic* ceiling, so it does **not** fix the pin-in-carve failure — only a larger minimum split does. Raising `ttm.pages_limit` earlier moved the wall from "GTT cap" to "total-RAM pressure" but could not resolve the framebuffer-pin abort.

For this board's observed workload (peak ~1.7 GiB pinned VRAM, ~5 GiB in GTT), **4 GiB was the first chosen split** (later lowered to 3 GiB; see the evening update below): the carve comfortably holds the pinned VRAM plus framebuffers, and system RAM rises to 11.4 GiB for the GTT + CPU side. If a `Failed to pin framebuffer` crash shows up under a heavier title, bump to `UMA_SIZE 6144` (one command + reboot; ~11 GiB max dynamic VRAM vs ~10 GiB at 4 GiB).

## Update, evening 2026-12-03: 3 GB split and the 16 GB ceiling

The console-compatibility workload (the CONSOLE GTA VI lane) became RAM-bound during its character/story load, with VRAM peaking at 1.43 GB of the 4 GB carve. The split was lowered again, **4096 → 3072**, and verified after reboot: VRAM carve 3 GiB, `MemTotal` **12990432 kB (≈ 12.4 GiB)**, GTT ceiling 12 GiB. `UMA_SIZE 2048` was considered and rejected: it is documented as failing to boot.

The next run got further into the load than any earlier one, which exposed two limits:

- **The carve filled.** VRAM used reached **3,062 of 3,072 MiB** about 6 minutes in. No framebuffer-pin error occurred, but at that fill the compositor's next scanout framebuffer could fail to pin (the abort described above). Whether RADV fills whatever device-local memory exists or the title genuinely needs it at that stage is not yet known.
- **Total demand exceeds the board.** The run ended at 6:22 when the lane's own service guard (`MemorySwapMax=5G`) killed it at ~10.8 GB RAM plus 5 GB swap, and the lane reports 5–7.5 GB of swap by 4–6 minutes into the load, still climbing. With ~3 GB in the carve, that is roughly **19 GB of demand on a 16 GB board**. Changing the split only moves where the overflow lands; no split resolves it. Demand has to come down at the source.

Board-side observations behind that:

- **Swap traffic is compressed RAM, not disk.** `zram0` (priority 100) took nearly all of it; `/swap.img` saw ~13 MB. The zstd ratio was 4.8× early and fell to ~2.5× as the stored data became less compressible. The 100–200 MB/s swap rate is compression CPU, not disk I/O.
- **`amdgpu.sg_display` is `-1`** (auto, which resolves to off on gfx1013). That is why scanout framebuffers must pin inside the carve. Forcing `sg_display=1` would let them come from GTT, but it has never been validated on this silicon; it is an untried experiment, not applied.
- **Thermals by workload:** the game run holds ~57–62 °C CPU, builds peak at ~64 °C, and only sustained all-core `stress-ng` reaches 93–94 °C (see the [FW-005 runbook](../firmware/FW-005-UNLOCK-PROCEDURE.md)).

The lane traced the load stutter to emulator-side heap-mirror creation; those records belong to the emulator project, not this repository. Open decisions: whether 3072 stays given the full carve (4096 restores pin headroom), and whether to enlarge zram.

## Guardrails

- The SPI flash is **backed up** ([record](../firmware/BIOS-BACKUP-2026-12-03.md)) — the recovery net for any APCB/flash work. The UMA change above touches no flash: it is CMOS and reversible by a CMOS clear.
- **`UMA_SIZE 2048` fails to boot** (per the tool author); 256–12288 otherwise fine. 3072 is in use (since the evening of 2026-12-03); 4096 is the fallback if pin aborts appear.
- A CMOS clear / battery pull resets the split to the stock 8 GB — re-run `bc250memcfg` if it reads small afterward.
- **Do not `apt autoremove`** — it would delete the `7.0.0-30` fallback kernel.

## Limitations / grades

- The ~19 GB demand figure combines the lane's reported RAM and swap with the observed carve fill at one point in one run; it is an estimate, not a measured peak.
- One board. RAM/VRAM/GTT/swap, the absent BIOS menu entry and the post-change values are **measured on this board** (`board_physically_validated`).
- The UMA change is **applied and verified at the memory level** (the split and the resulting RAM/VRAM/GTT numbers). Whether it resolves the demanding GPU workload end-to-end is **not yet validated** — that test is in progress separately, and no "it runs" claim is made here.
- `bc250_memcfg` is a community tool run as root; its CMOS block format and checksum are the author's, pinned at the fetch. The write is reversible (CMOS clear).
