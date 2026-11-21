# Micron GDDR6 MT61K512M32KPA-14:C

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | Micron |
| Board part / family | `MT61K512M32KPA-14:C · 16Gb ×32 GDDR6, 14Gb/s rated family` |
| GenCAD designator(s) | `U27`, `U29`, `U31`, `U33`, `U37`, `U39`, `U41`, `U43` |
| Device role | Volatile graphics memory |
| Identity evidence | All eight GenCAD DEVICE records agree; physical package markings not checked |
| Firmware / programming | No standalone downloadable operating firmware identified for these DRAM devices; memory training belongs to the platform's controllers and firmware. |
| Vendor documentation | [Micron GDDR6 product listing](https://stg-cloud.micron.com/products/memory/graphics-memory/gddr6) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `U27 J1` | `DRAM_RST_A` | Reset group A |
| `U29 J1` | `DRAM_RST_B` | Reset group B |
| `U31 J1` | `DRAM_RST_C` | Reset group C |
| `U33 J1` | `DRAM_RST_D` | Reset group D |
| `U43 J1` | `DRAM_RST_E` | Reset group E |
| `U41 J1` | `DRAM_RST_F` | Reset group F |
| `U39 J1` | `DRAM_RST_G` | Reset group G |
| `U37 J1` | `DRAM_RST_H` | Reset group H |
| `U27 J10 / K10` | `CLKA0 / CLKA0B` | Example differential clock pair; others B–H similarly named |

This is a **selected subset** of the device's installed instances' connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | No standalone downloadable operating firmware identified for these DRAM devices; memory training belongs to the platform's controllers and firmware. |
| Simulator first pass | Represent eight x32 channels/devices, memory capacities, synthetic reset/clock dependencies and independent fault cases; do not infer cycle-accurate GDDR6 timing from boardview labels. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Per-device marking, revision and memory timings/training sequence |
| 2 | Real temperature sensors and thermal measurement mechanism |
| 3 | Verified error-detection counters, retention margins and voltage rails |

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [Micron GDDR6 family](https://stg-cloud.micron.com/products/memory/graphics-memory/gddr6)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
