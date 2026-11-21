# Renesas ISL99360 Smart Power Stage

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | Renesas (Intersil) |
| Board part / family | `ISL99360FRZ-T` |
| GenCAD designator(s) | `PUA11`, `PUA12`, `PUA21`, `PUA22`, `PUA23`, `PUA24` |
| Device role | Smart MOSFET power stage (60 A family) |
| Identity evidence | Six matching GenCAD DEVICE records; current rating is chip family claim, not safe board rail capacity |
| Firmware / programming | No standalone MCU firmware known; driven by associated multiphase controller PWM and hardware protection. |
| Vendor documentation | [Renesas ISL99360 official product page](https://www.renesas.com/en/products/isl99360?partno=ISL99360BFRZ-T) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `PUA11 28` | `+VDDCR_CORE_PWM1` | Example core PWM path |
| `PUA11 26` | `+VCORE_FAULT#` | Example fault signal |
| `PUA11 32` | `+VORE_TEMP` | Example temperature reporting designation |
| `PUA11 21 / 27 / 34` | `L+12V` | Input supply net membership |
| `PUA11 31` | `+VCORE_CS1` | Current-sense designation |
| `PUA11 9` | `CORE_SW1` | Switch node designation |

This is a **selected subset** of the device's installed instances' connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | No standalone MCU firmware known; driven by associated multiphase controller PWM and hardware protection. |
| Simulator first pass | Abstract each installed stage independently with modeled PWM enable, current/thermal alert and synthetic fault. No inferred actual rail current/heat. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Exact routing and stage allocation across core vs graphics rails |
| 2 | Thermal characteristics and physical cooling on the assembled board |
| 3 | Dynamic current sharing and measurements under stock workload |

## Power-stage profile and provenance

| Subject | GenCAD / manufacturer-level description | Unverified |
|---|---|---|
| Installed instances in design | `PUA11`, `PUA12`, `PUA21`, `PUA22`, `PUA23`, `PUA24` | Board population and power-stage revision |
| Function | PWM-driven smart power stages rather than standalone software CPUs | Real current sharing, protection thresholds and thermal margin |
| Supply/control | Boardview names `L+12V`, PWM, fault and temperature signals | Full enable conditions, sequencing and measured voltage |
| Firmware | No separate stage MCU image identified | No stage firmware should be invented or downloaded speculatively |
| Synthetic model | Per-stage fault/overtemperature/driver-ready flags | Cannot certify real thermal limits, rail currents or a safe PSU design |

Related [Renesas controller interpretation](VARIANTS.md). The numeric part-family current rating is **not** an allowable current budget for the assembled board.

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [Renesas ISL99360 short-form datasheet](https://www.renesas.com/en/document/sds/isl99360-isl99360b-short-form-datasheet)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
