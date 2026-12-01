# Memory split: GDDR6 UMA carveout and usable system RAM

**Status:** L1 · measured on the board 2026-11-30 · software mitigations applied and verified across a reboot; the BIOS UMA change is deferred (gated on the SPI flash backup) · companion to the [first-boot inventory](FIRST-BOOT-2026-11-30.md) and the [APCB memory decode](../firmware/APCB-MEMORY-P3.00.md).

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

## Deferred: the UMA rebalance (the +4 GB)

Lowering UMA 8 GB → 4 GB would add ~4 GB of real system RAM (→ ~11 GiB), the largest single lever. With no BIOS menu option, the only routes are both firmware-level and can fail memory training and prevent boot:

- **Extended-CMOS "vram" request block** — the community method writes an extended-CMOS block (ports `0x72`/`0x73`, offsets `0x90`–`0xAB`) that the BIOS reads at next boot (elektricM `vram.md`; `skillfish-memcfg`). Not the flash APCB. Recoverable by clearing CMOS, but still a hardware-register write.
- **APCB edit in the SPI flash** — change token `0x0712`; requires flashing.

Both are **gated on the Tigard + SPI flash backup (Thu 2026-12-03)**, which makes a bad outcome recoverable. Per the repository hardware rules, register/CMOS/flash writes are not to be performed automatically or before that backup exists. Until then, the software mitigations above are the mitigation.

## Guardrails (for anyone operating the board before the Tigard)

- **Do not** change UMA via CMOS or flash, enter BIOS to "fix" memory (no option exists), or otherwise write firmware/MMIO/SMU registers.
- **Do not `apt autoremove`** — it would delete the `7.0.0-30` fallback kernel.
- Avoid unnecessary reboots. zram returns automatically; runtime sysctl tuning does not persist.

## Limitations / grades

- One board. RAM/VRAM/GTT/swap and the absent BIOS menu entry are **measured on this board** (`board_physically_validated`). The UMA token→meaning link is `source_claimed` + value-match (see the APCB decode), not independently proven on this board.
- The software fixes are verified across one reboot; longer-term behaviour under a sustained heavy load is not yet characterised.
- The UMA rebalance is **unverified** — not attempted, pending the SPI backup.
