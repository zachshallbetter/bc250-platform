# Community BC-250 toolkits: source audit (2026-12-04)

**Status:** static source reading only. No toolkit, helper, script or payload from these projects was installed or run on the BC-250 or anywhere else. Each repository was cloned at the commit below and read. Two claims were checked offline against this project's own SPI backup of the board ([BIOS-BACKUP-2026-12-03.md](BIOS-BACKUP-2026-12-03.md), sha256 `b9b8c5a79d84c66be841c51f0610d50d4245a33a5778de6b227a93986051f688`). Everything else is **source-claimed**: it says what the code does or what its authors report, not what any board does. No firmware bytes from these projects are copied here.

## Projects and pins

| Project | Commit | Commit date | Form |
|---|---|---|---|
| [redbeard1083/bc250-toolkit](https://github.com/redbeard1083/bc250-toolkit/tree/df4e58c9712dd3c933eaee846e54d391f4f742a9) | `df4e58c9712dd3c933eaee846e54d391f4f742a9` | 2026-11-28 | One 6,912-line bash menu for CachyOS; `-pre` copy byte-identical |
| [NeOdYmS/bazzite-bc250-toolkit](https://github.com/NeOdYmS/bazzite-bc250-toolkit/tree/a2da3a844f2be6324d2dceba0356af9ee8de74da) | `a2da3a844f2be6324d2dceba0356af9ee8de74da` | 2026-10-24 | Two bash scripts, 3,618 and 3,774 lines |
| [Necrosiak/bc250-toolkit-decky](https://github.com/Necrosiak/bc250-toolkit-decky/tree/aad2093c594f137adae8c2125fd3baceb6093f2b) | `aad2093c594f137adae8c2125fd3baceb6093f2b` | 2026-11-30 | Decky (Steam game mode) plugin, Python backend, runs with Decky's `root` flag |
| [rpf16rj/bc250-steamos-real-toolkit](https://github.com/rpf16rj/bc250-steamos-real-toolkit/tree/88abd200170c8855f45cc6883e72d243151ceb7a) | `88abd200170c8855f45cc6883e72d243151ceb7a` | 2026-11-13 | 8,578-line `start.sh` plus a 195 MB vendored tree |
| [movacx/bc250-control-center](https://github.com/movacx/bc250-control-center/tree/797e38946f1f4b588bcdc36b47279ed868415f2a) | `797e38946f1f4b588bcdc36b47279ed868415f2a` | 2026-11-30 | Python app; 14 polkit-gated root helpers; release v1.23.1 |

## Checked against this board's SPI backup

**SMU firmware blob (rpf16rj).** `external/bc250-steamos/bc250-power/cyan-skillfish-smu-fw.bin` is 262,656 bytes, sha256 `6a3da1ef6024c3143283fb92468fd71d628e9402a751c4a9799a20f473549ad9`. The same 262,656 bytes sit at flash offset `0x8ff000` in the board backup, with header version `0.58.6.0`. That is `$PSP` entry `0x08` (`SMU_OFFCHIP_FW`), whose hash [PSP-DIRECTORY-P3.00.md](PSP-DIRECTORY-P3.00.md) already records from the reference images. So the published blob is the unmodified stock P3.00 SMU image, and this board carries it. The repository redistributes AMD firmware; this project cites the hash and does not copy the file ([LICENSING.md](../../docs/LICENSING.md)).

**AmdSetup UMA fields (Necrosiak).** `bios_uma.py` changes VRAM size by patching the `AmdSetup` EFI variable (GUID `3a997502-647a-4c82-998e-52ef9486a247`) through efivarfs: UMA Mode is one byte at `0x25E` (Auto `0x0F`, Specified `0x01`), UMA Frame buffer Size is a little-endian u32 count of MB at `0x25F` (Auto `0xFFFFFFFF`). It refuses unless the variable's data is 2,229 bytes. Our own menu decode puts the same two questions at offsets 606 and 607 ([p3-consumer-evidence.json](p3-consumer-evidence.json)). In the board backup, the current `AmdSetup` NVAR record (flash `0x4bb`) holds 2,229 data bytes with both fields at Auto, consistent with the board's 4 GB split coming from the CMOS route ([MEMORY-SPLIT-2026-11-30.md](../board/MEMORY-SPLIT-2026-11-30.md)) rather than NVRAM.

Not checked: whether the stock (unmodded) P3.00 honours a changed `AmdSetup` UMA value at POST. The plugin's profile is labelled for the modded chipset-menu P3.00, but its size check would also pass on stock. This is a third UMA route next to the CMOS tool and an APCB flash, and it is untested here.

## Shared community claims (not reproduced)

From rpf16rj's `bc250-power/SMU-FINDINGS.md` and `SMU-HANDLERS.md` (Robin 3.00), building on [bc250-collective/amd_smu_reverse_engineering](https://github.com/bc250-collective/amd_smu_reverse_engineering), which [SMU-MODEL.md](SMU-MODEL.md) already cites:

- The SMU core is Xtensa; the firmware is signed, not encrypted.
- About 120 message handlers across four queues, about 35 in the host queue, including deep-sleep gfxclk, WGP power-gating and S3 power-off messages that amdgpu never sends.
- No handler named for full GFXOFF or BACO.
- A first driver patch maps `SetMinDeepSleepGfxclkFreq` for idle power.

From control center's `bc250-gddr6-temp-helper`: GDDR6 temperature is read by running [pan-Rijovich/bc250-memory-temperature](https://github.com/pan-Rijovich/bc250-memory-temperature) `patch_smu.py` at reviewed revision `4a2221d1da387fa2e738bb9368b39594e242ba4b`. The helper describes it as unlocking the SMU debug gate, writing a payload word by word into SMU RAM, and pointing queue 3 message 5 at it. That is runtime code injection into the SMU until power-off. Under [SAFETY.md](../../docs/SAFETY.md) it is an unapproved SMU write and is not proposed here.

From control center's fan helper: fan PWM is driven through the NCT Super I/O via the out-of-tree `nct6687d` hwmon driver, not amdgpu. The board's "fan PWM read-only" finding covered amdgpu hwmon only; this route is unchecked on the board.

Community operating values, as written in the tools (operator limits, not safe limits):

| Source | Values |
|---|---|
| redbeard GPU governor presets | 1500 to 2350 MHz; top point 2350 MHz at 1100 mV; throttle 90 °C, recover 85 °C |
| redbeard CPU presets (`bc250_smu_oc`) | 3500 MHz at scale −22, cap 80 °C; 3850 and 4000 MHz at scale −30, cap 80 or 90 °C |
| control center custom GPU voltage | 600 to 1210 mV accepted, any frequency; "Oberon safe" 920 to 1210 mV |
| control center `bc250_smu_oc` vendor patch | CPU `freq_min` lowered from 3500 to 3100 MHz |
| Necrosiak / redbeard UMA input | Both offer 2 GB (redbeard: any value ≥ 256 MB), which community reports and this board's record list as no-boot |

## Supply chain and privilege

| Project | Downloads verified | Unsigned package repos | Root path |
|---|---|---|---|
| redbeard | None. Every clone and curl takes the latest branch; EmuDeck is `curl … \| bash` | MastaG kernel and emulator repos with `SigLevel = Optional TrustAll` | Whole script runs as root. Self-update replaces it from `main` with only a `#!` check. Its CU boot service installs a copy of the script and runs it as root at every boot with `--yes apply-service`, writing three GPU registers through `umr` |
| NeOdYmS | None; its `sha256sum` calls detect user edits and print the script's own hash | None | Root script; unpinned clones of smu_oc, duggasco 40-CU patch (off until a module option), ACPI fix, nct6687d |
| Necrosiak | None. Updater pulls the latest GitHub release zip and replaces the root plugin | None | Plugin runs as root. UMA writes go through a passwordless `bc250-uma-helper` that is not in the repository. CU masks via `umr -w` |
| rpf16rj | Partial: sha256 pins for the GPU governor, CoolerControl, Kyty and some release assets | MastaG repo with `TrustAll` | Root script. Vendors two prebuilt ALSA plugins (DTS via dcaenc, E-AC3 via libavcodec; imports are audio and memory calls only; nothing in the repo references them), Arch WirePlumber 0.5.17 packages (metadata names an Arch packager; not in the repo's `SHA256SUMS`; signatures not checked), a Mesa 26.2.0-rc3 tarball (upstream checksum file returned 404), an AIC8800 Wi-Fi tree with chip firmware and an APK |
| control center | Yes for its root payloads. The CPU helper requires the vendored `bc250_smu_oc` zip to be root-owned, not group/other-writable, sha256 `14d1bfb500e1fcb6663cd4c8b4c85f20fa5be737929bc16be1cf5c94955bd105` and upstream commit `17294cb495cf80bbd27254c711af4742c979d951`. The GDDR6 helper pins the patch script, imports and payload by sha256. Release `SHA256SUMS.txt` is unsigned and on the same release | None | One polkit action per helper, mostly `auth_admin_keep`; core unlock and the GDDR6 patch use `auth_admin`. Exception: `bc250-steamos-game-helper` is `allow_active=yes` (no password) and can apply GPU voltage presets or custom MHz=mV pairs, CU masks, fan PWM and governor config, gated only by a gamescope-session process check |

Four of the five offer `mitigations=off` (redbeard, NeOdYmS, rpf16rj, and control center behind its system-setup helper); redbeard's "run all" includes it.

## What this means for the project

- No toolkit is adoptable as-is: each performs SMU writes, voltage changes or GPU register writes outside controller-enforced approval ([AGENTS.md](../../AGENTS.md)).
- Every hardware feature calls the same few upstream projects: `bc250_smu_oc`, the core-unlock family (rw-r-r-0644, GabriWar, Hexxeh EFI), fanoush `bc250_memcfg`, duggasco 40-CU, MastaG's kernel. Control center's pinned-commit-plus-sha256 pattern is the one worth copying if this project ever packages a helper.
- New leads, each needing its own experiment manifest before any board step: the `AmdSetup` NVRAM UMA route; NCT6687 PWM control; SMU deep-sleep messages for idle power; SMU-patch GDDR6 temperature (L2, not proposed).

## Limits

- Code reading at one commit per project; later commits may differ.
- The control center web UI's listen address and authentication were not traced.
- Release packages were not compared with their repositories.
- The two offline checks show the same bytes and offsets, not runtime behaviour.
