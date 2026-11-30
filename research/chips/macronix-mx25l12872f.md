# Macronix MX25L12872F BIOS Flash

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | Macronix |
| Board part / family | `MX25L12872FM2I-10G` |
| GenCAD designator(s) | `BIOS_A1` |
| Device role | 128-Mbit (16 MiB) serial NOR flash |
| Identity evidence | GenCAD part explicitly MX25L12872FM2I-10G; older community source lists a different Winbond part. Physical board markings unverified. |
| Firmware / programming | Stores platform BIOS/UEFI/AGESA and potentially related firmware regions; flash device itself does not run code. No binary is included. |
| Vendor documentation | [Macronix official MX25L12872F product page](https://www.mxic.com.tw/en-us/products/NOR-Flash/Serial-NOR-Flash/Pages/spec.aspx?m=Serial+NOR+Flash&n=PM2541&p=MX25L12872F) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Package marking visually confirmed on one board** (`MXIC MX25L12872F M2I-10G`, 2026-11-30); JEDEC ID not yet read electrically |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `1` | `SB_RSPI_CS#` | Flash chip select; also J4004 pin 3 |
| `2` | `SB_SPI_DI` | SPI data-in label; also J4004 pin 5 |
| `3` | `BIOS_ROM_WP#` | Write protection signal |
| `4` | `GND` | Ground node |
| `5` | `SB_SPI_DO` | SPI data-out label; also J4004 pin 6 |
| `6` | `SB_SPI_CLK` | SPI clock; also J4004 pin 4 |
| `7` | `SB_SPI_HOLD#` | Hold signal |
| `8` | `+3.3V_SB` | Standby rail designation; also J4004 pin 1 |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | Stores platform BIOS/UEFI/AGESA and potentially related firmware regions; flash device itself does not run code. No binary is included. |
| Simulator first pass | Synthetic 16 MiB NOR state with read/write-protect/status/busy/fault behavior, but firmware content replaced with original test data. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Why older documentation labels a Winbond 25Q128JV-family BIOS flash |
| 2 | Exact physical board part marking and JEDEC ID |
| 3 | Safe recovery architecture and flash read/write authorization |

## Alternative reported BIOS flash: retain both records

| GenCAD source | Community source | Disposition |
|---|---|---|
| `MX25L12872FM2I-10G` at `BIOS_A1` | Literal `Winbond 25Q168JVSQ`, described as 16 MiB | Do not assume one device is installed without a board-specific part marking |
| Source text uses `128MB` for a 128-Mbit family device | Winbond W25Q128JV is a plausible **interpretation**, not a verified correction of `25Q168JVSQ` | Manufacturer W25Q128JV document does not prove what the community author meant |
| GenCAD `+3.3V_SB` net label | Community flash device variant has not been confirmed by read-only JEDEC identification | Do not automatically choose a flash tool, opcode set or protection policy |

Read the separate [Winbond community alternative](winbond-w25q128jv-community.md) and [raw-source comparison register](VARIANTS.md). No BIOS firmware bytes have been acquired.

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [Macronix MX25L12872F datasheet](https://www.macronix.com/Lists/Datasheet/Attachments/8935/MX25L12872F%2C%203V%2C%20128Mb%2C%20v1.1.pdf)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
