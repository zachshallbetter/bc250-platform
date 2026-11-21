# Macronix MX25V4035F Super I/O Flash

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | Macronix |
| Board part / family | `MX25V4035FM2I` |
| GenCAD designator(s) | `SIO1_R` |
| Device role | 4-Mbit (512 KiB) serial NOR flash |
| Identity evidence | GenCAD part explicitly MX25V4035F; older community document reports MX25L4006E. Board population unverified. |
| Firmware / programming | Likely stores Super I/O controller program; no board firmware image or functional dump retained. NOR itself has no independent application CPU. |
| Vendor documentation | [Macronix MX25V4035F manufacturer datasheet](https://www.mxic.com.tw/Lists/Datasheet/Attachments/8984/MX25V4035F%2C%202.5V%2C%204Mb%2C%20v1.3.pdf) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `1` | `SIO_SPI_CS#` | SIO flash chip select |
| `2` | `SIO_SPI_DO` | SIO data-out designation |
| `3` | `SIO_SPI_WP#` | Write protection |
| `4` | `GND` | Ground node |
| `5` | `SIO_SPI_DI` | SIO data-in designation |
| `6` | `SIO_SPI_CLK` | SIO clock |
| `7` | `SIO_SPI_HOLD#` | Hold signal |
| `8` | `+3VSB_A` | SIO standby rail designation |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | Likely stores Super I/O controller program; no board firmware image or functional dump retained. NOR itself has no independent application CPU. |
| Simulator first pass | Separate 512 KiB synthetic external-flash state, independent from main BIOS flash. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Actual program format and Nuvoton boot behavior |
| 2 | Physical component part/JEDEC ID |
| 3 | Programming restrictions, safe backup and recovery path |

## Alternative reported Super I/O flash: retain both records

| GenCAD source | Community source | Manufacturer-level difference |
|---|---|---|
| `MX25V4035FM2I` at `SIO1_R` | `MX25L4006E`, 512 KiB | Both are 4 Mbit serial NOR families, but not identical |
| Boardview reports `+3VSB_A` net | Community reports Super I/O program storage | Neither source establishes measured rail voltage or actual program contents |
| MX25V4035F: 2.3–3.6 V family | MX25L4006E: 2.7–3.6 V family | Modes, erase blocks, software reset and command timing differ (Macronix AN0854 Rev 3) |

See [separate MX25L4006E community dossier](macronix-mx25l4006e-community.md) and [full conflict matrix](VARIANTS.md). A vendor statement of basic command compatibility is **not** permission to swap, program or run the chips under arbitrary conditions.

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [Macronix comparison of 4-Mbit SPI variants](https://www.macronix.com/Lists/ApplicationNote/Attachments/2130/AN0854V3-Comparison%20of%20Macronix%20MX25V40066%20MX25V4035F%20%20MX25V4006E%20and%20MX25L4006E.pdf)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
