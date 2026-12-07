# Nagi Windows driver (amdgpu-wddm): source audit (2026-12-06)

**Status:** static source reading only. Nothing from this project was installed or run on the BC-250 or on any Windows machine. The repository was cloned at the commit below and read where it touches the installer, Windows trust settings, kernel escapes, SMU messages, clocks and voltages, the fan EC, CMOS, SPI flash and firmware loading. Everything here is **source-claimed**: it says what the code does or what its authors report, not what any board does. The one board number used for comparison (831 mV at 1500 MHz) is this project's own live `OD_VDDC` reading on 2026-12-05, kernel 7.0.0-44, stock BIOS P3.00. No driver code, firmware or binaries from the project are copied here.

Line references use the pinned commit.

## Project and pin

| Project | Commit | Commit date | Form |
|---|---|---|---|
| [D-Ogi/amdgpu-wddm](https://github.com/D-Ogi/amdgpu-wddm/tree/d58af2be9cc84e4f09ebdc28d1f7a3573ba4ae9e) ("Nagi") | `d58af2be9cc84e4f09ebdc28d1f7a3573ba4ae9e` | 2026-11-29 | Windows WDDM kernel driver, Vulkan/D3D user-mode stack, PowerShell installer; latest release `v0.7.216.112-tester.38` (2026-11-12); PolyForm Noncommercial |

## Defaults on this board

The installed defaults come from the driver INF (`driver/kmd/bc250kmd.inf:142`, mirrored in `driver/state/defaults.generated.inf`), not from the compiled fallbacks.

- **DPM to 2000 MHz.** The INF sets `DpmMode 1` (DPM) and `DpmMaxMHz 2000`. The compiled fallback is fixed 1000 MHz (`BC250_DPM_DEFAULT_MODE BC250_DPM_MODE_FIXED`, `driver/shim/include/bc250_board_envelope.h:67`), but the INF overrides it. The project's own fact M790 (`docs/facts/data/hardware.yaml:649`) says "the release default stops at 1500 MHz"; at this commit the INF contradicts it.
- **Voltage from a fixed V/F table.** `driver/shim/bc250_board_gpu_points.inc:4-7` forces VID per clock: 1000 MHz 820 mV, 1200 MHz 860 mV, 1500 MHz 919 mV, 1800 MHz 968 mV, 2000 MHz 1000 mV; opt-in overclock tiers 2200 MHz 1050 mV and 2300 MHz 1075 mV. Against this board's 831 mV at 1500 MHz, the table runs 88 mV higher at 1500 MHz, and 1000 mV at 2000 MHz. The Windows driver never sends `UnforceGfxVid`; the name appears only in the imported Linux reference files under `driver/amdgpu-import/`.
- **Reported lock band.** M790 (status HYPOTHESIS, three community reporters, no log) records a board-level over-current lock between about 1850 and 2200 MHz on 40-CU boards, recoverable only by removing AC. The 2000 MHz default lies inside that band. Where the band sits on 24-CU parts is unknown.
- **Thermal guards:** no clock raises at 87 °C or above; step-down at 90 °C. This board already reached 93–94 °C in all-core `stress-ng` at stock clocks ([DAY-RECORD-2026-12-03.md](../board/DAY-RECORD-2026-12-03.md)), so expect throttling.
- **Fan control on by default** (`EnableFanControl 1`). It writes the NCT6686D EC through ports `0x0A00`, `0x0A01` and `0x0A29` only (`driver/kmd/fan.c:8`, `driver/kmd/hwmon.c:165`), goes to emergency full speed at 87 °C (`BC250_FAN_EMERGENCY_ON_MC`), keeps a 20 % floor (`BC250_FAN_FLOOR_PCT`), hands control back on stop, and has a watchdog and a bugcheck callback. A hard freeze is not covered.
- **Other defaults:** `CuMode 24`, `CpuTune 1` (CPU temperature limit 87 °C, `BC250_CPU_TEMP_DEFAULT_C`), `EnableMmioWrite 0`, TDR delay 10 s. SMU message allowlist: `GetSmuVersion`, `RequestGfxclk`, `ForceGfxVid`, `GetGfxFrequency`, `GetGfxVid`.

## Opt-in hardware features

- **40-CU unlock:** off by default. Volatile in hardware but re-applied from the registry on every driver start. Validated by register readback only, with no compute check.
- **8-core unlock:** optional; SMU `StoreFF` message `0x98` to SMN `0x0115A870`, the same route as the Linux core-unlock tools ([COMMUNITY-TOOLKITS-2026-12-04.md](COMMUNITY-TOOLKITS-2026-12-04.md)).
- **UMA size:** writes CMOS through ports `0x72`/`0x73` (`driver/kmd/uma_transport.c:7,29`), index `0x90` and up, 8192 or 12288 MiB only. The project's `docs/hardware.md:195` says "No writes to SPI flash, CMOS or UEFI variables from our code"; this feature contradicts that line.

## Not shipped

- No SPI flash writes in the kernel driver or the installer. The EFI-stage flash tool and the CH341A tool are lab-only and not packaged; an "apply" path is not built.
- No UEFI variable writes.
- Firmware: loads the eight standard `cyan_skillfish2` blobs from linux-firmware commit `2b8daaf`, each pinned by SHA-256. PSP and SMU firmware are not modified.
- Raw register, PSP and GART escapes are compiled into the lab build only. Every settings-write escape checks for an administrator caller.

## Installer and Windows trust

`tools/release/installer/install.ps1` at the pinned commit:

- **Release certificate trusted machine-wide.** Adds `amdgpu-wddm-release.cer` to LocalMachine `Root` and `TrustedPublisher` (lines 1561-1583). It is one author-held certificate with three-year validity, and the same key signs the self-update manifest (`nagi-update.json` with a `.p7s`). Any kernel driver signed with that key loads while test signing is on. Uninstall removes the certificate.
- **Smart App Control turned off.** Sets `CI\Policy VerifiedAndReputablePolicyState = 0` and runs `CiTool.exe --refresh` (line 1381; `common.ps1:1542`). The uninstaller also turns it off if it finds it on (`uninstall.ps1:58-65`) and never restores it. Windows allows Smart App Control back on only after a reset or reinstall.
- **Test signing turned on without a prompt.** `bcdedit /set {current} testsigning on` (lines 1473-1477). `-AcceptTestSigning` is accepted and ignored (line 45). Suspends BitLocker for the restarts (line 1462) and creates a restore point (line 1425). On the custom-kernel-signers route test signing is skipped (line 259).
- **Board check:** PnP match on `VEN_1002&DEV_13FE` only; no BIOS version or CU-count gate.
- **Scheduled tasks:** registered from a plan in the package, including one with an at-startup trigger (lines 2330-2350).
- **Updates:** checks the GitHub API on a schedule (opt-out); self-update needs UAC and verifies the signed manifest. No telemetry found; the support bundle is built locally and redacted.
- **Build provenance:** releases are built on the author's machine. `SECURITY.md` promises signed checksums and a published key fingerprint; neither was found in the repository or the latest release.
- **Other downloads** (VC++ runtime, LunarG Vulkan runtime) are pinned by hash.

## Hang recovery

Per-queue reset only; there is no full ASIC reset. A failed recovery ends in bugcheck `0x116`. The project's own evidence also records an undiagnosed hard stop with no dump. Open upstream issues at the time of reading include a Task Manager driver hang (#43), a `0x116` bugcheck (#36), Code 43 (#40), a probe failure (#38) and the CPU staying slow (#6, #26).

## What this means for the project

- Not adoptable on this board with its defaults: the INF default forces GPU voltage above the board's measured stock level, sets a DPM ceiling inside a reported lock band, and replaces the quiet Linux fan curve with one that goes to 100 % at 87 °C. None of these sit behind controller-enforced approval ([AGENTS.md](../../AGENTS.md)).
- If a Windows trial is ever proposed, its experiment manifest should at least set `DpmMaxMHz` to 1500 or lower, keep `CuMode 24`, leave the UMA and core-unlock features off, use a separate disk, and record that Smart App Control stays off afterwards.
- Pattern worth noting: the fan path's write allowlist, watchdog and give-back are a stricter design than the Linux `nct6687d` route.

## Limits

- Code reading at one commit; the latest release (`tester.38`) predates it and was not compared with the source.
- The V/F comparison uses a single live voltage reading at one clock on one board.
- Not traced: the user-mode Vulkan/D3D stack, the support-bundle redaction rules in full, or the behaviour of the scheduled tasks beyond their registration.
- M790 is a community report; nothing here measures the lock band.
