# Community BC-250 toolkits: source audit (2026-12-04)

**Status:** static source reading only. No toolkit, helper, script or payload from these projects was installed or run on the BC-250 or anywhere else. Each repository was cloned at the commit below and read in full where it touches hardware, persistence, downloads or privilege. Where a toolkit downloads third-party code at run time, that code was read at its current head with read-only GitHub API calls. Two claims were checked offline against this project's own SPI backup of the board ([BIOS-BACKUP-2026-12-03.md](BIOS-BACKUP-2026-12-03.md), sha256 `b9b8c5a79d84c66be841c51f0610d50d4245a33a5778de6b227a93986051f688`). Everything else is **source-claimed**: it says what the code does or what its authors report, not what any board does. No firmware bytes, handler addresses or disassembly from these projects are copied here.

Line references use the pinned commit of each project.

## Projects and pins

| Project | Commit | Commit date | Form |
|---|---|---|---|
| [redbeard1083/bc250-toolkit](https://github.com/redbeard1083/bc250-toolkit/tree/df4e58c9712dd3c933eaee846e54d391f4f742a9) | `df4e58c9712dd3c933eaee846e54d391f4f742a9` | 2026-11-28 | One 6,912-line bash menu for CachyOS; `-pre` copy has identical content |
| [NeOdYmS/bazzite-bc250-toolkit](https://github.com/NeOdYmS/bazzite-bc250-toolkit/tree/a2da3a844f2be6324d2dceba0356af9ee8de74da) | `a2da3a844f2be6324d2dceba0356af9ee8de74da` | 2026-10-24 | Bazzite bash script in two versions: `bc250-toolkit.sh` v2.9 and `bc250-toolkit-bazzite.sh` v2.11 |
| [Necrosiak/bc250-toolkit-decky](https://github.com/Necrosiak/bc250-toolkit-decky/tree/aad2093c594f137adae8c2125fd3baceb6093f2b) | `aad2093c594f137adae8c2125fd3baceb6093f2b` | 2026-11-30 | Decky (Steam game mode) plugin, Python backend, Decky `root` flag; companion [Necrosiak/bc250-tweaks](https://github.com/Necrosiak/bc250-tweaks/tree/1260ff832860f53995733a3c3773ea7adc058643) `1260ff8` |
| [rpf16rj/bc250-steamos-real-toolkit](https://github.com/rpf16rj/bc250-steamos-real-toolkit/tree/88abd200170c8855f45cc6883e72d243151ceb7a) | `88abd200170c8855f45cc6883e72d243151ceb7a` | 2026-11-13 | 8,578-line `start.sh` plus a 195 MB vendored tree |
| [movacx/bc250-control-center](https://github.com/movacx/bc250-control-center/tree/797e38946f1f4b588bcdc36b47279ed868415f2a) | `797e38946f1f4b588bcdc36b47279ed868415f2a` | 2026-11-30 | Python app with desktop, web, Android and Decky front ends; 14 root helpers; release v1.23.1 |

## Checked against this board's SPI backup

**SMU firmware blob (rpf16rj).** `external/bc250-steamos/bc250-power/cyan-skillfish-smu-fw.bin` is 262,656 bytes, sha256 `6a3da1ef6024c3143283fb92468fd71d628e9402a751c4a9799a20f473549ad9`. The same 262,656 bytes sit at flash offset `0x8ff000` in the board backup, with header version `0.58.6.0`. That is `$PSP` entry `0x08` (`SMU_OFFCHIP_FW`), whose hash [PSP-DIRECTORY-P3.00.md](PSP-DIRECTORY-P3.00.md) already records from the reference images. The published blob is therefore the unmodified stock P3.00 SMU image, and this board carries it. No script in that repository installs or loads it; it sits beside the authors' SMU notes. It is still a public redistribution of AMD firmware, so this project cites the hash and does not copy the file ([LICENSING.md](../../docs/LICENSING.md)).

**AmdSetup UMA fields (Necrosiak).** `bios_uma.py` changes VRAM size by patching the `AmdSetup` EFI variable (GUID `3a997502-647a-4c82-998e-52ef9486a247`) through efivarfs. UMA Mode is one byte at `0x25E` (Auto `0x0F`, Specified `0x01`). UMA Frame buffer Size is a little-endian u32 count of MB at `0x25F` (Auto `0xFFFFFFFF`). The plugin refuses unless the DMI BIOS string is exactly `P3.00` and the variable's data is 2,229 bytes. Our own menu decode puts the same two questions at offsets 606 and 607 ([p3-consumer-evidence.json](p3-consumer-evidence.json)). In the board backup, the current `AmdSetup` NVAR record (flash `0x4bb`) holds 2,229 data bytes with both fields at Auto. That fits the board's 4 GB split coming from the CMOS route ([MEMORY-SPLIT-2026-11-30.md](../board/MEMORY-SPLIT-2026-11-30.md)), not NVRAM.

Not checked: whether stock P3.00 honours a changed `AmdSetup` UMA value at POST. The plugin's profile is labelled for the modded chipset-menu P3.00, but the label is cosmetic: stock P3.00 passes the same string and size gates. This is a third UMA route next to the CMOS tool and an APCB flash, and it is untested here.

## Shared building blocks

Every hardware feature in these toolkits goes through a small set of upstream projects. A defect or change upstream reaches all of them.

| Function | Upstream | Method (as the code states) | Used by |
|---|---|---|---|
| CPU clock and voltage | [bc250-collective/bc250_smu_oc](https://github.com/bc250-collective/bc250_smu_oc) | SMU queue 3 through PCI config `0xB8`/`0xBC`; upstream limits 3500–4500 MHz, VID 950–1325 mV, 0–100 °C, scale −50–0 (`bc250_limits.py`) | all five |
| GPU clock and voltage | filippor `cyan-skillfish-governor-smu` | Safe-point table in `/etc/cyan-skillfish-governor-smu/config.toml`, `set-method = "smu"` | all five |
| 8-core unlock (volatile) | [rw-r-r-0644/bc250-core-unlock](https://github.com/rw-r-r-0644/bc250-core-unlock) and WinnieLV's `cpu-unlock` | SMU queue 3 message `0x98` with argument SMN `0x0115A870`; raises the core presence mask `0x77` to `0xFF` until a full power-off | redbeard, NeOdYmS (via WinnieLV), Necrosiak, rpf16rj, control center |
| 8-core unlock (boot) | Hexxeh EFI shim; rw-r-r-0644 `bc250-smu-unlock` (BIOS 3, SMU 0.58.6.0) and GabriWar `bc250-smu-unlock-bios5` (SMU 0.58.7.1); movacx boot service | EFI application or root boot service | redbeard, Necrosiak, control center |
| 40-CU routing | WinnieLV `bc250-cu-live-manager`; redbeard's built-in copy | `umr -w` to `mmCC_GC_SHADER_ARRAY_CONFIG` (cleared to 0), `mmSPI_PG_ENABLE_STATIC_WGP_MASK` (per SE/SH, `mask & 0x1f`) and `mmRLC_PG_ALWAYS_ON_WGP_MASK` (union); 2 SE × 2 SH × 5 WGP | all five |
| VRAM size | [fanoush/bc250_memcfg](https://github.com/fanoush/bc250_memcfg); Necrosiak `AmdSetup` patch; control center's own CMOS writer | CMOS ports `0x72`/`0x73`, bank `0x90`–`0xAB`; or efivarfs | redbeard, rpf16rj, Necrosiak, control center |
| Fan PWM | Fred78290 `nct6687d` (out of tree) | `modprobe nct6687 force=true`; `pwmN_enable`, `pwmN` | NeOdYmS (load only), rpf16rj, control center |

The CMOS writers (bc250_memcfg and the control center's `system_setup_vram.py`) rewrite the whole 28-byte bank with a fresh signature and checksum and never check that the bank was valid before writing. On a cleared CMOS that would write a signed bank with every other strap at zero; whether the ABL accepts that is unknown.

## Per toolkit

### redbeard1083/bc250-toolkit

- **Runs as root throughout** and sends no SMU messages itself. CPU, GPU and core-unlock work is delegated to upstream code fetched at run time.
- **CU routing** writes the three registers ten times per apply (CC global and per bank, SPI per bank, RLC global). It never saves the prior values and never reads back; a write counts as successful if `umr`'s output lacks error words. The table editor applies on Enter with no confirmation and no board check. "Reset to driver default" writes masks derived from the amdgpu CU_INFO query, not the original register values.
- **Boot services (two, both root).** `bc250-cu-live-manager.service` runs a full copy of the toolkit installed at `/usr/local/bin/bc250-cu-live-manager` with `--yes apply-service`. Self-update replaces only the running script from `main` (first-line `#!` check only); the boot copy changes the next time "Install Boot Service" is chosen, and from then on every boot runs that version as root. The unit's `EnvironmentFile` can also set the `umr` path. A saved profile that hangs the GPU re-applies every boot with no boot-count guard. The second unit, `bc250-smu-metrics-patch.service`, runs `unlock.py` and `patcher.py` from an unpinned clone of the BIOS 3 or BIOS 5 SMU-unlock repository at every boot.
- **Other root execution from unpinned sources:** the core-unlock test script from `main`; the Decky installer saved to the fixed path `/tmp/user_install_script.sh` and run; `bc250_memcfg` cloned and built in the fixed path `/tmp/bc250_memcfg_build`; the VA-API driver's `build_and_install.sh` run as root from a user-owned clone; SSDT `.aml` files from `main` placed in an early initrd override.
- **Package repos:** MastaG's `[bc250-cachyos]` and `[bc250-emulators]` are inserted **above** the stock repos with `SigLevel = Optional TrustAll`. Pacman takes the first repo that has a package, so these supersede any package they publish, not only the kernel and Mesa. Removal deletes exactly three lines after the header.
- **Bounds:** VRAM accepts any integer ≥ 256 MB with no ceiling and no 16 MB alignment, ignores the tool's exit status and has no revert. `ttm.pages_limit` takes any positive value. Custom temperature is bounded 60–100 °C. GPU voltages come from fixed tables; hand edits in `nano` are unvalidated.
- **Unprompted or broad changes:** "Run all" asks once for seven tasks including `mitigations=off`, a full `pacman -Syu --noconfirm` and a swap rebuild that deletes `/var/swap` unconditionally. Cmdline edits assume the line ends in `"` and report success if `sed` matched nothing.
- **Defects noted:** every preset apply resets `set-method = "smu"`, undoing the "modified BIOS" kernel-mode patch; `initramfs_add_module` matches the module name anywhere in the file, comments included.

### NeOdYmS/bazzite-bc250-toolkit

- **Two versions, not two variants.** v2.9 is the initial release; v2.11 fixes the NCT6687 module path and other bugs. The README's quick start runs the stale v2.9.
- **The duggasco 40-CU kernel-patch route is dead code.** A second `cu_unlock_menu()` definition (v2.11 line 2620) shadows the first (line 2359). The live path layers `umr` with rpm-ostree, then downloads WinnieLV's `bc250-cu-live-manager.sh` from `refs/heads/main` with `curl` and installs it as root with no verification. That manager also exposes `cpu-unlock`, the SMU `0x98` core-mask write, from its menu.
- **Bounds:** CPU and GPU prompts accept any digits; only `bc250_smu_oc`'s own CPU limits apply, and GPU `max` is unbounded. The GPU table runs 500 MHz at 700 mV to 2400 MHz at 1125 mV.
- **Persistence without revert:** layered packages (no `rpm-ostree uninstall` anywhere), the `filippor/bazzite` COPR, `rpm-ostree initramfs --enable`, the ACPI cpio and GRUB line, the NCT6687 unit and module. Revert deletes every `loglevel` and `mitigations` karg, not only the toolkit's.
- **Defects noted:** in the ensure-ready path `|| true` disables errexit, so a partial `curl` failure can install a truncated manager as root; nct6683 is removed before the NCT6687 build checks run, so a failed build leaves no fan sensor driver; `/opt/nct6687d` is chowned to the user and then built as root; the ACPI tables are staged in a fixed `/tmp` directory as root; the kernel-range check `^6\.15\.[0-6]` also matches 6.15.10–19.
- **No self-update.** Its `sha256sum` calls only detect edits to a temporary config copy and compare local copies of the toolkit.

### Necrosiak/bc250-toolkit-decky

- **UMA write path.** Because the plugin runs as root, it writes efivarfs directly (`chattr -i`, write, `chattr +i`). The passwordless helper `bc250-uma-helper` from bc250-tweaks is only a fallback. That helper accepts any `/sys/firmware/efi/efivars/AmdSetup-*` path and any stdin bytes of the same length, and its sudoers rule has no argument restriction, so any process of the desktop user can rewrite the whole `AmdSetup` variable without a password.
- **UMA guards.** The plugin offers Auto, 2G, 4G and 8G; 2 GB is a reported no-boot setting and carries no warning. The documented layout fingerprint is dead code; there is no read-back after a write; the mode write is best-effort, so the size can land with the mode still Auto. Backups are named by Unix second, so the two writes in one call can overwrite the original-state backup. The UI has no restore.
- **CU and other hardware.** The plugin's own CU path is limited to four profiles (stock, 32, 36, 40 CU) and installs a restore service that hardcodes `cyan_skillfish@1`. When the control center is installed, CU, GPU safe-points (500–2600 MHz), CPU frequency (3500–4200 MHz), CPU VID (950–1325 mV) and fan (20–100 %) go through the control center's quick-access helper instead.
- **Core unlock** runs the rw-r-r-0644 script as root (queue 3 `0x98`, argument SMN `0x0115A870`) and can install a boot service that writes the mask and reboots, up to twice; `bc250.nocoreunlock` on the kernel command line disables it. Plugin updates refresh the boot script but not the root-run copies under `/usr/local/lib/bc250-core-unlock/`.
- **Updater:** auto-update is on by default and runs at every backend start as root. It installs the latest release zip (or the source zipball) over the plugin directory, including `main.py`, with no hash check, although the release API publishes one.
- **Game database:** `games_db.json` is fetched from raw `main` at every start, unverified, and its launch options are written verbatim into Steam's `localconfig.vdf`. Steam evaluates them at launch, so a poisoned entry is user-level command execution. The `process-game-request.yml` workflow interpolates the issue's game name into a JavaScript string in `actions/github-script` with write permissions; a quote in that field runs code with the workflow token. It runs only after a maintainer applies the `approved` label, and the body is read at label time.
- **bc250-tweaks** (companion, read for the helper only) grants `NOPASSWD` for `/usr/bin/umr` with no argument limit and for `tee` to root-run script paths, which together amount to passwordless root for the desktop user.

### rpf16rj/bc250-steamos-real-toolkit

- **`bc250-power/` is reference material.** No script references the SMU blob, `bc250-smu-poke.py`, `amdsetup-dump.py` or the deep-sleep patch. The patch maps four messages and sends only `0x19` with a raw value of 500 on every clock commit; it targets a 6.16 tree while the toolkit builds 7.2, so nothing applies it.
- **Install All** runs without prompts: `mitigations=off`, the RAM/VRAM split (CMOS, hardcoded 512 MB), core unlock with auto-reboot defaulting to yes, a CPU undervolt search (`bc250-detect --frequency 3500 --vid 1000 --keep`) with a boot service, the GPU governor and the CU live manager.
- **Revert All writes UMA 8192 unconditionally.** The install never saves the prior UMA value, and the recovery boot unit does the same with no prompt. On this board, whose split is 4096, that would change the split.
- **Root runs user-owned files:** the core-unlock boot wrapper is chowned to the user and executed by a root service every boot; the recovery unit runs a script from `$HOME/.bc250-toolkit`; the root Decky fan plugin's directory is chowned to the user. `emergency_revert` deletes every path listed in a user-writable keep file. `AUTO` from the environment makes every confirmation return yes.
- **Read-only and repo handling:** `steamos-readonly` is disabled around package operations with no `trap`, so an interrupt leaves the root filesystem writable. The MastaG `TrustAll` block is appended to `pacman.conf` and removed after the download loop, again with no `trap`. Several paths run `pacman -Sy` (partial upgrade).
- **Downloads:** sha256 pins exist for the governor tarball (it matches GitHub's asset digest), CoolerControl daemon and GUI, and the Mesa 26.2.4 tarball. Kyty and the prebuilt Mesa/`amdgpu.ko` use checksum files from the same release; Kyty is run as root unverified if its `SHA256SUMS` asset is absent. Unpinned and unverified: the governor's unit and helper scripts installed to `/usr/bin`, SSDT `.aml` from `main`, the VA-API `.so`, a Debian `.deb`, the Decky installer piped to `sh`, `umr` from GitLab master.
- **Vendored binaries:** the two ALSA surround plugins are built from open-source code (dcaenc; libavcodec), import only audio and memory calls, and are not installed by any script. The WirePlumber 0.5.17 packages are installed with `pacman -U --overwrite '*'`; they ship no signatures and are not in the repo's `SHA256SUMS`, which no script checks and in which two of eight entries no longer match. The Mesa 26.2.0-rc3 tarball is dead (the build fetches 26.2.4). The AIC8800 tree is the radxa USB Wi-Fi/BT dongle driver, built and installed only from the Extras menu; its APKs are not installed.
- **Defects noted:** the core-unlock script takes no lock on the SMN window while `bc250_smu_oc` uses the same queue; the CU manager allows an all-zero mask; the Decky fan plugin accepts 0 % and swallows errors.

### movacx/bc250-control-center

- **Polkit:** 12 actions for 14 helpers. Most use `auth_admin` for inactive and any, `auth_admin_keep` for active. Core unlock and the GDDR6 patch use `auth_admin` throughout. `bc250-quick-access-helper` and `bc250-cyan-overlay-preflight` have no action.
- **Quick-auth, on by default.** The package post-install hook enables `/etc/sudoers.d/zz-bc250-control-center` (`NOPASSWD`) and a polkit rule returning `YES` for six helpers: CPU SMU, CU, fan PWM, governor config, service control and OpenRC service, plus fixed `systemctl`, `udevadm` and `busctl` commands. On a default install any process of the installing account can use those helpers as root without a password, on every distribution. The helpers' own validation is then the only bound. Core unlock, system setup, maintenance and GDDR6 still ask.
- **Game-mode helper** (`allow_active=yes`). It can set fan PWM (0–255, no floor), apply GPU voltage levels or custom pairs, edit and restart the governor, run a CPU stress-and-apply search (3100–4200 MHz, VID 950–1325 mV, 70–90 °C) and install its boot service, and change CU routing. The "gamescope session proven" check reads `GAMESCOPE_WAYLAND_DISPLAY` from a caller-chosen PID's environment or looks for a process named `gamescope` in its ancestry. Both are under the user's control, despite the docstring. CU actions need only a matching uid.
- **Voltage bounds** at the root layer: 600–1210 mV, the curve must not decrease, and custom frequencies must match safe-points that already exist in the TOML. The GPU frequency ceiling applies only when a kernel limit is known (2230 MHz with the SteamOS module).
- **GDDR6 temperature patch.** The helper refuses unless the DMI BIOS string is P3.0 or P3.00, the checkout of [pan-Rijovich/bc250-memory-temperature](https://github.com/pan-Rijovich/bc250-memory-temperature) is clean at revision `4a2221d1da387fa2e738bb9368b39594e242ba4b`, and the script, its imports, `SMUPayload.bin` and its symbol file match pinned sha256 values. Files are staged to a root-only directory and run with `python3 -I`, under locks on the SMN window and the SMU queue. Upstream's own code, read at that revision, checks the SMU version word is `0x00580600`. It then gets past the SMU's debug lock with a memory-corruption exploit: it overflows the ring of queue 2 message `0x23` to replace a transfer-table pointer, and uses a DRAM-to-SMU transfer to clear the debug-disable byte. It writes a payload into SMU RAM and redirects queue 3 messages 5, 6 and 7 (`umc_read_temp_per_chip`, `umc_read_temp_packed`, `regdump_read`). A failed redirect rolls back the slots; the payload and the cleared byte remain until a cold power cycle. The separate reader helper has no write path to SMU RAM but still uses the SMN window and sends queue 3 messages, and can only report temperatures once some patch is active.
- **CPU SMU helper** requires its vendored `bc250_smu_oc` zip to be root-owned, not group/other-writable, sha256 `14d1bfb500e1fcb6663cd4c8b4c85f20fa5be737929bc16be1cf5c94955bd105`, upstream commit `17294cb495cf80bbd27254c711af4742c979d951`. It sets the GPU temperature limit to the CPU limit as a side effect, and its revert sets both limits to 100 °C rather than the prior values. It caps CPU frequency at 4200 MHz (upstream 4500) and lowers the minimum to 3100 MHz.
- **System setup:** VRAM 256–12,288 MB in 16 MB steps with 2048 refused; a fixed allowlist of 12 kernel flags including `mitigations=off` and `modules-load=bc250_memory`; an embedded ACPI cpio pinned by sha256.
- **Fan control** uses the out-of-tree NCT6687 driver through DKMS (its pinned commit can be overridden from the environment). The persistent control loop has a sensor-loss failsafe of 40–100 % and runs at 100 % at critical temperature; direct and game-mode writes have neither.
- **Web UI:** Cheroot, refuses to run as root, binds `127.0.0.1:8250` with TLS by default. LAN mode binds `0.0.0.0` and admits directly attached RFC1918 subnets. Login uses an 8-character key from a 31-symbol alphabet (about 40 bits) with five tries per IP per 300 s, or a single-use 10-minute QR token. Every successful login creates a trusted session of about 50 years. An authenticated client can start privileged actions, including core unlock with reboot and the GDDR6 patch; where quick-auth applies, those helpers run without a password.
- **Distribution:** releases are built on an unpinned `archlinux:latest` image with tag-pinned actions and carry an unsigned `SHA256SUMS.txt`. The in-app updater installs the package as root from the latest GitHub release, checking it only against that same release's digest, and the package's post-install hook enables quick-auth.

## SMU claims compared with the CAP-020 model

rpf16rj's `SMU-FINDINGS.md`, `SMU-HANDLERS.md` and decompiled notes for Robin 3.00, compared with [smu-model.json](smu-model.json) (mostly Robin 5.00 community tables):

- **Agree:** the queue 0–3 SMN register triples, the `0xB8`/`0xBC` transport, response codes `0x01`, `0xFF`, `0xFE`, `0xFD`, `0xFC`, and the names of Q0 `0x0E`, `0x16`–`0x1A`, `0x1E`, `0x3B`–`0x3D`, Q2 `0x05`/`0x06` and Q3 `0x98`.
- **New to the model:** a claim that feature bit 6 (`feature.gfx_dpm`) gates `RequestActiveWgp`; argument limits for Q0 `0x18` (≤ 18) and `0x1A` (1–6); a claim that the SMU metrics layout differs by BIOS, with stock P3.00 needing the MastaG kernel's `amdgpu.cs_legacy_8core_metrics=1`; a kernel patch widening the driver's SCLK range to 350–2230 MHz (model: 1000–2000).
- **Conflict:** rpf's Q3 ids appear one lower than `bc250_smu_oc` and the model for the VID-unforce and OC-clock messages (rpf `0x0f`, `0x24`, `0x25` against `0x10`, `0x25`, `0x26`), unresolved.
- **Conflict:** its "lever" for setting CPU/GPU VID rests on a decompile that only clears forces.
- **Conflict:** "queue 2 is safe" against the model's report that Q2 `0x11`–`0x3F` hung one board's SMU, which includes the `0x2C` power-limit message the poke script exposes with an argument treated as watts.
- **Conflict:** "about 120 handlers across four queues" against the model's 212 entries across Q0–Q3 and seven dispatch tables.
- **Conflict:** the notes' runtime-to-file offset is given as both `+0x104` and `+0x100`.
- **Conflict:** one row's labels (`0x3B`/`0x3C`) look shifted by one.

None of these is promoted in the model by this record; they are candidates for the model's `disagreements` section.

## Community operating values

As written in the tools; operator limits, not safe limits.

| Source | Values |
|---|---|
| redbeard GPU tables | Every table starts at 500 MHz / 700 mV. Tops: 1500 / 900 mV, 1600 / 910, 1750 / 925, 1850 / 930, 2000 / 960, 2100 / 1000 (throttle 80 °C, recover 75); 2300 / 1075 (Custom menu only) and 2350 / 1100 (throttle 90, recover 85) |
| redbeard CPU presets | 3500 MHz scale −22 cap 80 °C; 3850 MHz scale −30 cap 90; 4000 MHz scale −30 cap 80 or 90 |
| rpf16rj CPU presets | 3500 / −22 / 80; 3850 / −30 / 90; 4000 / −37 / 90 |
| NeOdYmS | GPU 500 MHz / 700 mV to 2400 MHz / 1125 mV; CPU 3650 MHz at 1160 mV called daily-safe; 3700 MHz at 1180 mV reaching 95 °C reported on one machine |
| control center | GPU 600–1210 mV on existing safe-points; Oberon points 500–2400 MHz, 920–1210 mV; CPU 3100–4200 MHz, VID 950–1325 mV |
| VRAM inputs | Necrosiak offers 2 GB; redbeard any integer ≥ 256 MB; control center 256–12,288 MB with 2048 refused; rpf16rj installs 512 MB and reverts to 8192 |

## Supply chain and privilege summary

| Project | Pinned or verified | Unverified root execution | Unsigned package repos | Passwordless root added |
|---|---|---|---|---|
| redbeard | Nothing | Self-update from `main`; boot copy of the toolkit; SMU-unlock scripts every boot; Decky installer from `/tmp`; memcfg build in `/tmp`; VA-API build script | MastaG, first-listed, `TrustAll` | No |
| NeOdYmS | Nothing | WinnieLV manager from `main`; smu_oc, ACPI fix, nct6687d clones | No (COPR) | No |
| Necrosiak | Control center RPM v1.19.0 (sha256 pinned) | Plugin auto-update; tweaks `update.sh` from `main` | No | Via bc250-tweaks: `umr`, `tee` to root paths, `bc250-uma-helper` |
| rpf16rj | Governor tarball, CoolerControl, Mesa 26.2.4 | Governor helpers; Kyty if sums absent; SSDT; VA-API; Decky installer; user-owned boot wrapper | MastaG `TrustAll`, removed after use | No |
| control center | CPU vendor zip, GDDR6 files, ACPI cpio (sha256); others by git revision | In-app updater checked only against the same release | No | Quick-auth for six helpers, on by default |

Four of the five offer `mitigations=off`: redbeard ("run all"), NeOdYmS, rpf16rj (Install All, no prompt) and control center (system-setup helper, asks for a password).

## What this means for the project

- No toolkit is adoptable as-is: each performs SMU writes, voltage changes or GPU register writes outside controller-enforced approval ([AGENTS.md](../../AGENTS.md)).
- Do not run any of their revert or "stock" paths on this board without checking the UMA value they write: rpf16rj reverts to 8192 and NeOdYmS's "Stock" GPU profile is not a measured factory value.
- Patterns worth copying if this project packages a helper: control center's pinned commit plus sha256 for root payloads, staging to a root-only directory, and locks on the shared SMN window.
- New leads, each needing its own experiment manifest before any board step: the `AmdSetup` NVRAM UMA route; NCT6687 PWM control; SMU deep-sleep messages for idle power; the SMU metrics-layout difference between BIOS versions; GDDR6 temperature through the SMU (L2 and an exploit; recorded, not proposed).

## Limits

- Code reading at one commit per project; later commits may differ. Run-time downloads were read at their heads on 2026-12-04 and may change.
- Not traced: the control center's `remote.ssh` mechanism, the staged CU backend's provenance, `fan-daemon-pwm` identity spoofing, the GPU governor binary's behaviour above its table, and bc250-tweaks beyond its UMA helper and sudoers rules.
- Release packages were not compared with their repositories.
- The two offline checks show the same bytes and offsets, not runtime behaviour.
