# NXP CBTL04083B PCIe Mux

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | NXP |
| Board part / family | `CBTL04083BBS` |
| GenCAD designator(s) | `M2U2` |
| Device role | Four differential channel 2:1 PCIe Gen3 mux/demux |
| Identity evidence | GenCAD DEVICE + official NXP data sheet |
| Firmware / programming | Passive control-logic/signal-switch device; no standalone firmware expected. |
| Vendor documentation | [NXP CBTL04083B official product page](https://www.nxp.com/products/interfaces/high-speed-multiplexer/3-3-v-four-differential-channel-2-1-multiplexer-demultiplexer-switch-for-pci-express-gen3%3ACBTL04083A_CBTL04083B) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `30` | `M2_1_CFG` | Configuration/select-related net name |
| `9 / 19 / 21` | `+3.3V_RUN` | Example supply pins |
| `12 / 13` | `GPP_TXN0 / GPP_TXP0` | Differential TX pair designation |
| `14 / 15` | `SW_GPP_RXN0 / SW_GPP_RXP0` | Switched RX designation |
| `2 / 1` | `SW_GPP_TXP1 / SW_GPP_TXN1` | Switched TX designation |
| `24 / 23` | `S_SW_SATA_GPP_RXN3 / RXP3` | Switched SATA/PCIe routing labels |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | Passive control-logic/signal-switch device; no standalone firmware expected. |
| Simulator first pass | Pure topology/selector state machine with no emulated CPU or firmware. Unknown state remains unknown. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Board-specific selector/control truth table and source/sink routing |
| 2 | The effect of populated strap resistors and BIOS/GPIO configuration |
| 3 | Signal integrity, actual supported link speeds, and connector compatibility |

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [NXP CBTL04083A/B datasheet](https://www.nxp.com/docs/en/data-sheet/CBTL04083A_CBTL04083B.pdf)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
