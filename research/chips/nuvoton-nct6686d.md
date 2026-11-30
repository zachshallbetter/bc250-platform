# Nuvoton NCT6686D eSIO

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | Nuvoton |
| Board part / family | `NCT6686D(B)` |
| GenCAD designator(s) | `UIO1` |
| Device role | Embedded Super I/O microcontroller and hardware monitor |
| Identity evidence | GenCAD DEVICE + community identification + Nuvoton public documentation |
| Firmware / programming | External SPI-based microcontroller program expected; exact BC-250 firmware version/image unavailable and must not be copied without rights review. |
| Vendor documentation | [Nuvoton NCT6686D official product page](https://www.nuvoton.com/products/cloud-computing/i-o/esio-series/nct6686d/?page=1) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `104 / 103` | `SYSFANOUT / SYSFANIN` | System fan PWM/tach designations |
| `127 / 126` | `CPUFANOUT / CPUFANIN` | CPU fan PWM/tach designations |
| `124 / 98` | `AUXFANOUT0 / AUXFANIN0` | Aux fan 0 |
| `87` | `FAN_CRTL#` | Fan control-related signal |
| `61` | `O_PWRBTN#IN_R` | Power-button input designation |
| `101` | `SIO_RSMRST#` | Resume reset line |
| `80 / 81` | `PWROK_PS / SIO_PWROK` | Power-good-related signals |
| `84` | `SLP_S4_S5#` | Sleep state transition-related signal |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | External SPI-based microcontroller program expected; exact BC-250 firmware version/image unavailable and must not be copied without rights review. |
| Simulator first pass | Primary candidate for synthetic board controller: fans, watchdog, power button, startup conditions, SPI program image placeholder, and LPC/monitoring responses. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

BIOS-side initialization recovered from the P3.00 image (config ports 0x2E/0x2F, hardware-monitor/EC base 0x0A20, five Setup-selected fan curves) is in [NCT6686D BIOS initialization](../firmware/NCT6686D-BIOS-INIT.md). It is source-derived and unverified, and it says nothing about the program in `SIO1_R`.

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Board-installed firmware image hash and permissible read method |
| 2 | Real eSIO configuration and fan numbering across BIOS/Linux. Partly observed on one board: Linux `nct6683 force=1` finds the chip at 0x2E with EC base 0x0A20, and the `CPU_FAN1` tach reports as `fan2` ([first boot](../board/FIRST-BOOT-2026-11-30.md#super-io-sensors-same-boot-after-loading-nct6683)) |
| 3 | Which sensor and power-control pins are actually populated and operational |

## Vendor behavior versus BC-250 firmware evidence

| Subject | Manufacturer NCT6686D hardware document | BC-250 source / unresolved point |
|---|---|---|
| Microcontroller | XC8051-class embedded controller, executing code directly from external SPI NOR | `SIO1_R` is a separate external SPI device; variant `MX25V4035F` (GenCAD) or `MX25L4006E` (community) |
| Fan capacity | Up to eight PWM outputs and eight tach channels in the *chip family* | GenCAD J4003 names five fan PWM/tach families; BIOS and Linux fan indices vary in community notes |
| System functions | Watchdog, SMBus interfaces, GPIO, LPC/eSPI, environmental monitoring | Which functions are enabled and the actual firmware program are unverified |
| Firmware ownership | MCU needs external executable code | A SPI flash `PART` string does not reveal actual program bytes, firmware revision or boot behavior |
| Safe simulator approach | Model boot-from-external-flash dependency and separate watchdog/fan states with synthetic data | No assumption that a missing tach produces real shutdown unless observed |

The Nuvoton **April 21, 2017, revision 0.5 external-architecture datasheet** supports the generic capabilities above; it does not document the specific BC-250 firmware program. [Community-vs-GenCAD variants](VARIANTS.md) preserve both SIO flash alternatives.

## Header pin-orientation discrepancy

The complete GenCAD labels `I2C_HEADER1` pad 1 `SMB0_DA_ISO` (data), pad 2 `SMB0_CL_ISO` (clock) and pad 3 ground; the community header drawing lists `SCL SDA GND`. The two references may use different viewing perspectives. Do not equate them to a numbered physical connector without verifying pin 1 and board orientation. See [variant register](VARIANTS.md).

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [Nuvoton NCT6686D hardware datasheet](https://www.nuvoton.com/export/resource-files/NCT6686D_HW_Datasheet_V0_5.pdf)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
