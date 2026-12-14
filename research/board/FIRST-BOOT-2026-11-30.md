# First boot of the project board: stock inventory (2026-11-30)

[PLAT-001](https://github.com/zachshallbetter/bc250-platform/issues/8) · **Measured on one project board** · read-only collection, no register, firmware, clock or fan access

This is the project's first observation of a physical BC-250. It records what stock Ubuntu sees on one board, and it keeps the gaps and anomalies. It is a stage B baseline inventory in the [hardware check](../../docs/HARDWARE-CHECK.md) flow. It is not a board fingerprint record: the stage A cold-inspection data that record needs (PCB revision, chip markings, connector photos) has not been collected. The electrical commissioning that preceded power-on (PWR-001) is not recorded in this repository.

Follow-on records from this board: [ACPI C-states](ACPI-CSTATES.md), [memory split and UMA carveout](MEMORY-SPLIT-2026-11-30.md), [day record 2026-12-03](DAY-RECORD-2026-12-03.md) (SPI backup, split, thermals, console memory).

## Setup and method

| Item | Value |
|---|---|
| Board | One BC-250. Its pseudonymous ID and PCB revision are not yet assigned or recorded |
| BIOS | DMI reports `P3.00`, 12/09/2021. The installed image hash was not read |
| OS | Ubuntu 26.04.1 LTS installed to the board's Kingston NV3 1 TB NVMe (installed, not a live session; the drive's previous contents were overwritten) |
| Kernel | `7.0.0-44-generic`, default command line plus Ubuntu's `quiet splash` and `crashkernel` |
| Graphics stack | Mesa `26.0.8-1ubuntu0.3`, libdrm-amdgpu `2.4.131-1`, linux-firmware `20260319.git217ca6e4.1ubuntu` |
| Collection | [`tools/live_hardware_check.sh`](../../tools/live_hardware_check.sh) at `5e2b23a`, run unprivileged over SSH, plus a read of the current boot's kernel journal and `lspci -tv` |
| Load during collection | A 6-job compile and a network copy were running (load average about 4) |
| Private archive | `bc250-check-20261130-125426.tar.gz`, SHA-256 `f2f1014ebe3ec1ccd97cd38851be9cff3023747522c4da553b4d9b7f23a0c6ee`. Kept outside Git, as [CONTRIBUTING](../../CONTRIBUTING.md#share-evidence-responsibly) asks. The VIRT-022 capture bundle inside it has manifest SHA-256 `0de6322afb17267bbfbc94b0304de938950883e1c9ebf44b28a1a50b6883e008` |

## GPU (`1002:13fe`)

| Observation | Value |
|---|---|
| Identity | Subsystem `1022:0000`, revision `00`, class `030000`, at `0000:01:00.0` behind the internal GPP bridge `00:08.1`, with audio `1002:13ff` at `.1` and an encryption controller `1022:143e` at `.2` |
| BARs | BAR0 256 MiB, 64-bit prefetchable · BAR2 2 MiB, 64-bit prefetchable · BAR4 256 B I/O · BAR5 512 KiB, 32-bit non-prefetchable; BAR1 and BAR3 not separately implemented |
| PCIe link | 16 GT/s, x16 |
| Driver | `amdgpu` 3.64.0 bound. The kernel identifies `CYAN_SKILLFISH`, IP blocks nv_common, gmc v10, navi10 IH, PSP v11.0.8, SMU v11.0, DCN 2.0.1, gfx v10 and SDMA v5.0, and reports "SMU is initialized successfully" |
| Firmware | VBIOS `113-AMDRBN-003`, fetched from the ACPI VFCT table. The eight `cyan_skillfish2_*` GPU firmware files are present, and the log has no firmware load error |
| Compute units | 2 shader engines × 2 shader arrays × 10 CUs, `active_cu_number 24` |
| Memory | 8,192 MiB VRAM carve-out, 3,572 MiB GTT, 512 MiB GART; the OS sees 7.0 GiB of RAM. The driver prints "RAM width 1024bits UNKNOWN" |
| Clocks (DPM tables) | GPU core 1000 / 1500 / 2000 MHz, at 1500 under `auto`; memory clock, fabric clock and SoC clock each list a single step (450, 450 and 1254 MHz). No governor is installed |
| Vulkan | RADV, `AMD BC-250 (RADV GFX1013)`, API 1.4.335, conformance 1.4.0.0. OpenGL was not checked (`mesa-utils` is not installed) |
| Display | A desktop session ran; the driver registered DisplayPort connector DP-1. Startup logged a display-interrupt warning (`dal_irq_service_ack`), "Failed to clear hpd(rx)" for eight display sources, "Failed to setup vendor infoframe on connector DP-1: -22" and "DTM TA is not initialized". **Explained, benign:** these are init-only (they do not recur after startup), and they follow from the board being a headless mining APU — unwired display connectors and a cut-down PSP that never loads the display trust app (DTM TA, i.e. HDCP/topology). The desktop and the DP output work. No fix without different PSP firmware; ignored. |
| DMA | Two "Fence fallback timer expired on ring sdma0" messages during driver startup, none afterwards. **Benign:** one missed interrupt at init that fell back to a timer; does not recur. |

**Comparison with the community capture and the virtual stub.** The board's capture bundle was normalized with [`tools/board_capture.py`](../../tools/board_capture.py) (provenance: origin `board_capture`, no fingerprint, BIOS hash unknown) and compared with the [archived virtual record](../virt/parity/virtual-robin-enumeration.json). The function count, vendor and device, subsystem, revision, class, all four BAR sizes and types, and the absence of BAR1 and BAR3 are equal. These are the fields the [Robin PCI stub](../virt/ROBIN-PCI-STUB.md) took from community unit A's capture. Only BAR5's host address differs from unit A (`0xfe800000` against `0xfe900000`), and addresses are an allowed difference. The verdict is still `inadmissible`, as it should be: this was not the reference scenario (installed Ubuntu, AMDGPU bound, DRM nodes present, no guards, kernel `7.0.0-44`), and the board has no fingerprint, BIOS hash or settings evidence. The comparison therefore corroborates unit A's PCI identity on a second board but is not a paired VIRT-013 result.

See also the [driver inventory and the Mac USB link](DRIVER-INVENTORY-2026-11-30.md) for what binds a driver and what does not.

## Platform

| Observation | Value |
|---|---|
| CPU | `AMD BC-250`, 6 cores and 12 threads |
| PCI topology | Root complex `1022:13e0`, FCH controllers (USB XHCI/OHCI/EHCI, SATA AHCI, SMBus, LPC, PCI bridge), Hudson bridges `1022:43a0`/`43a1` at `00:15.0`/`00:15.1`, and data-fabric functions `1022:13f0`–`13f7` at `00:18.*` |
| M.2 NVMe | Kingston NV3 (`2646:5025`) behind `00:15.0`: **5 GT/s x2** negotiated, against the drive's 16 GT/s x4 capability. **Explained, not fixable:** the parent bridge `00:15.0` itself advertises a maximum of 5 GT/s x2, so the drive trained to the slot's hard ceiling — a board-routing limit, not a fault. ~1 GB/s, far above the gigabit NIC; not a bottleneck. |
| Ethernet | Realtek RTL8111/8168 (`10ec:8168`, subsystem ASRock `1849:8168`) behind `00:15.1`, `r8169` driver, 2.5 GT/s x1 |
| ACPI | Twelve "Could not resolve symbol [\_PR.C000]"–"[\_PR.C00B]" BIOS errors at boot. **Explained:** the BIOS declares processor objects that do not match the harvested topology, so the CPU idle driver is `none` (no deep C-states). Idle-power only, not correctness. Optional reversible SSDT fix drafted in [ACPI C-states](ACPI-CSTATES.md). |
| CPU features | "CPU0 has '13*32+ 3' enabled but 'pcid' disabled" feature-dependency warning |

## Sensors and thermals

- hwmon exposes `k10temp` (CPU Tctl), `amdgpu` (GPU edge temperature, power and clock) and the NVMe drive. **No fan or Super I/O sensor appears by default**; the [next subsection](#super-io-sensors-same-boot-after-loading-nct6683) shows them after loading the Super I/O driver.
- Under the compile load: CPU Tctl 88.3 °C, GPU edge 77 °C, GPU-reported power about 79 W, NVMe composite 49.9 °C. About a minute later: 76.3 °C and 70 °C.
- Thermal coverage is therefore unknown, as the [expected-versus-observed rules](../../docs/HARDWARE-CHECK.md#expected-versus-observed-evidence-rules) put it for an unavailable sensor. No stress test should rely on these sensors.

### Super I/O sensors (same boot, after loading `nct6683`)

The kernel's `nct6683` hwmon driver does not recognize the board's vendor ID, so it loads only with `force=1`. The operator ran `modprobe nct6683 force=1`. The driver then logged "Found NCT6686D or compatible chip at 0x2e:0xa20" and "NCT6686D EC firmware version 1.0 build 07/28/21". The address matches the `0x2E` configuration port and `0x0A20` EC base found in the [P3.00 BIOS initialization](../firmware/NCT6686D-BIOS-INIT.md). Readings from a new hwmon device named `nct6686`:

| Channel | Reading |
|---|---|
| `fan1`–`fan5` | `fan2` 1465 RPM; the others 0 |
| `temp1` "AMD TSI Addr 98h" | 73.0 °C |
| `temp2` "Thermistor 14" / `temp3` "Thermistor 15" | 56.5 °C / 56.0 °C |
| `in0`–`in5` (labels VIN0, VIN1, VIN2, VIN6, VIN7, VIN16) | 800, 1008, 992, 1392, 848, 896 mV, raw, without scaling |
| `pwm1`–`pwm5` | 255 each, exposed read-only by the driver |

- Two fans on a splitter in `CPU_FAN1` report through `fan2`, so this board's CPU fan header is Linux `fan2`. A splitter normally passes one fan's tach line, so the reading describes one of the two fans.
- The voltage labels are the chip's input names. Which rail each one measures, and its scaling, are not established, so the millivolt values are not rail voltages.
- The PWM values read 255 (full duty) on every channel. Whether the EC firmware is driving the fan at full duty or the register does not reflect the active curve is not established. Nothing was written to the chip. Later, under the out-of-tree `nct6687` driver, the CPU fan channel read PWM 127 and accepted writes, so `nct6683`'s 255 does not reflect the firmware's active duty. See the [setup guide](../../docs/OWNER-SETUP.md#2-a-quiet-fan-curve).

## Earlier boots and reset reason

The journal holds four earlier boots that day, each ending 9 to 58 seconds after start with no shutdown messages. The current boot reports the previous reset reasons as a 4-second power-button hold, a software write of `0x6` to reset register `0xCF9`, and "a parity error occurred" (code `0x40080402`). The operator held the power button during earlier no-display attempts, which likely accounts for the first reason. The parity flag is unexplained and is recorded as an open anomaly. No machine-check or hardware error was logged during the current boot.

## Limitations and next steps

- One board, one boot, collected under load. Nothing here generalizes to other boards or revisions.
- Not collected: PCB revision, chip markings, installed BIOS image hash and settings, OpenGL renderer, privileged `dmesg` (the journal was read instead), and fan behavior.
- Follow-ups this inventory points to:
  - fan and Super I/O visibility (PWR);
  - a deliberate thermal check without a background build;
  - the reset-reason parity flag;
  - the single-step memory and fabric clock tables;
  - the M.2 link width;
  - a cold-boot capture in the VIRT-013 reference scenario, for an admissible paired comparison.
