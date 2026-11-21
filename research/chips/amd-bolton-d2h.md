# AMD Bolton-D2H FCH

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | AMD |
| Board part / family | `218-0844029 · Bolton-D2H(A1) · A68H family designation` |
| GenCAD designator(s) | `SU1` |
| Device role | I/O and system-management chipset (FCH) |
| Identity evidence | GenCAD DEVICE and community hardware reference; full proprietary chipset programming reference not found |
| Firmware / programming | Chipset initialization is intertwined with BIOS/AGESA and platform configuration. Do not assume the FCH has an independently obtainable firmware file. |
| Vendor documentation | No verified public full chipset register-level datasheet |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `T6` | `SB_RSPI_CS#` | BIOS flash chip select |
| `V6 / V5` | `SB_SPI_DI / SB_SPI_DO` | BIOS SPI data signals |
| `V3` | `SB_SPI_CLK` | BIOS SPI clock |
| `J4` | `SB_PWRBTN#` | Power-button-related net |
| `U4` | `SYS_RESET#` | System reset |
| `N7` | `PWROK` | Power-good-related net |
| `T3 / W2` | `SLP_S3# / SLP_S4_S5#` | Sleep signals |
| `AD25 / AD26` | `SMBDATA / SMBCLK` | SMBus-related lines |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | Chipset initialization is intertwined with BIOS/AGESA and platform configuration. Do not assume the FCH has an independently obtainable firmware file. |
| Simulator first pass | Minimal synthetic FCH-side SPI/boot/reset/sleep interface and PCI/ACPI fixture behavior, not proprietary full chipset emulation. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Official FCH revision/programming manual and access rights |
| 2 | Physical reset/power sequence and presence of off-chip configuration |
| 3 | Actual PCI/SATA/USB routing and firmware-defined behavior |

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [BC-250 hardware notes](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
