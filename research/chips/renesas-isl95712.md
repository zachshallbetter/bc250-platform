# Renesas / Intersil ISL95712

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | Renesas (Intersil) |
| Board part / family | `ISL95712HRZ-T` |
| GenCAD designator(s) | `PUIO1` |
| Device role | SVI2/PMBus voltage regulator controller |
| Identity evidence | GenCAD DEVICE + manufacturer product documentation; exact board configuration unverified |
| Firmware / programming | SVI2/PMBus-controlled regulator; programmable settings are not equivalent to a publicly available standalone firmware image. |
| Vendor documentation | [Renesas ISL95712 official product page](https://www.renesas.com/en/products/isl95712) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `9` | `+VMEMIO_ENABLE` | Memory I/O rail enable designation |
| `10` | `+VMEMIO_PWROK` | Power-good-related input designation |
| `23` | `+VMEMIO_PGOOD` | Output PGOOD designation |
| `42 / 43` | `ISL95712_I2CLK / ISL95712_I2DATA` | I²C/PMBus-named lines |
| `4 / 6 / 8` | `ISL95712_SVC / SVD / SVT` | AMD SVI2 bus-related labels |
| `11` | `+VMEMIO_IMON` | Current monitor designation |
| `31 / 33` | `+VMEMIO_UGATE2 / +VMEMIO_LGATE2` | Phase driver gate nets |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | SVI2/PMBus-controlled regulator; programmable settings are not equivalent to a publicly available standalone firmware image. |
| Simulator first pass | Synthetic control rail for memory-I/O voltage, with enable, power-good, monitored telemetry and synthetic fault response. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Which PMBus capabilities are physically accessible through I2C_HEADER1 |
| 2 | Actual output voltage and power-good thresholds |
| 3 | Board-programmed rail sequencing and watchdog behavior |

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
