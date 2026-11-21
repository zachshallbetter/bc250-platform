# AMD BC-250 APU / Robin

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | AMD |
| Board part / family | `100-000000656 · BL5R2 (GenCAD description: AMD ROBIN)` |
| GenCAD designator(s) | `U25` |
| Device role | CPU / GPU system-on-chip |
| Identity evidence | CAD part description; exact silicon and fuses require board confirmation |
| Firmware / programming | Platform-dependent PSP, SMU and GPU firmware; board-specific images not included. No publicly verified full APU schematic or executable chip model. |
| Vendor documentation | No verified public chip-specific datasheet |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `BB25` | `SMB0_CL_ISO` | Boardview SMBus clock membership |
| `BA26` | `SMB0_DA_ISO` | Boardview SMBus data membership |
| `BB28` | `APU_PWRGD` | Power-good-associated signal |
| `BB27` | `APU_PWRGD_S5` | S5 power-good-associated signal |
| `BB30` | `USB_WAKE` | USB wake signal |
| `BC20` | `APU_VDDCR_SOC_RUN_FB_H` | SoC voltage feedback designation |
| `BA27` | `APU_3.3V_SID` | Vendor-named serial control signal |
| `BB26` | `APU_3.3V_SIC` | Vendor-named serial clock signal |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | Platform-dependent PSP, SMU and GPU firmware; board-specific images not included. No publicly verified full APU schematic or executable chip model. |
| Simulator first pass | Black-box PCI/ACPI/SMU response fixtures first; GPU ISA and silicon-accurate timing postponed. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Reference-board silicon stepping, active CPU/GPU resources, fuse/harvest state |
| 2 | SMU/PSP firmware version and which images are legally redistributable |
| 3 | Register semantics, reset dependencies, clocks and power domain timing |

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [BC-250 firmware and ACPI research](https://github.com/lorek123/bc250-notes)
- [SMU reverse-engineering notes](https://github.com/bc250-collective/amd_smu_reverse_engineering)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
