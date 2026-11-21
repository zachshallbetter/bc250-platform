# Renesas / Intersil ISL69247

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | Renesas (Intersil) |
| Board part / family | `ISL69247IRAZ-T-C51` |
| GenCAD designator(s) | `PUA1` |
| Device role | Digital multiphase voltage controller |
| Identity evidence | GenCAD DEVICE identifies exact board-specified suffix; settings and register map not confirmed |
| Firmware / programming | Controller configuration/PMBus behavior may depend on programmed vendor settings; no board-specific settings image or firmware obtained. |
| Vendor documentation | [ISL69247 component listing](https://www.digikey.com/en/products/detail/renesas-electronics-corporation/ISL69247IRAZ-T/12745225) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `11` | `CORE_GFX_EN` | Enable-related net |
| `12` | `APU_PWRGD_R` | APU power-good-related net |
| `13` | `VDDCR_CORE_RUN_PG` | Core power-good designation |
| `14` | `VDDCR_GFX_RUN_PG` | Graphics power-good designation |
| `46 / 47` | `CORE_GFX_PMSCL / CORE_GFX_PMSDA` | PMBus clock/data designation |
| `45` | `CORE_GFX_PMALERT` | Alert net |
| `1 / 2 / 3 / 52` | `+VDDCR_GFX_PWM3 / PWM2 / PWM1 / PWM4` | Four GFX PWM signals |
| `48 / 49` | `+VDDCR_CORE_PWM1 / PWM2` | Core PWM signals |
| `37 / 40` | `+VORE_TEMP / +VGFX_TEMP` | Temperature feedback net labels |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | Controller configuration/PMBus behavior may depend on programmed vendor settings; no board-specific settings image or firmware obtained. |
| Simulator first pass | Synthetic multiphase controller commands, enable/PGOOD, alert and rail-fault responses. Never use a mock voltage as justification for a hardware write. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Public full datasheet and specific C51 programming file |
| 2 | Which measured rail corresponds to each controller channel |
| 3 | PMBus addresses, page layout, write protections and safe read methods |

## Controller configuration evidence and gaps

| Topic | GenCAD / public reference | Not yet demonstrated |
|---|---|---|
| Controller identity | `PUA1` lists `ISL69247IRAZ-T-C51` | Physical marking, exact C51 configuration and full register map |
| Command/telemetry signals | `CORE_GFX_PMSCL`, `CORE_GFX_PMSDA`, `CORE_GFX_PMALERT` | PMBus address, readable pages, access through I2C_HEADER1 |
| Enable/power-good | `CORE_GFX_EN`, `VDDCR_CORE_RUN_PG`, `VDDCR_GFX_RUN_PG` | Logic thresholds, rail ordering, real power-on time |
| PWM phase control | Four GFX PWM and two CORE PWM labels | Confirmed actual stage assignment, board-current limits and failure response |
| Firmware/configuration | Digital controller may use programmed settings | No board-specific programming package or authorized binary acquired |

A distributor lists the ISL69247 controller, but we have **not confirmed a complete public C51-specific programming reference**. Do not interpret a pin label or part number as a known safe command. [Renesas controller/role comparison](VARIANTS.md).

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)
- [Linux Renesas multiphase hwmon driver documentation](https://docs.kernel.org/hwmon/isl68137.html)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
