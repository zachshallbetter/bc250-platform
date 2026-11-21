# Realtek RTL8111H Ethernet

> **Engineering reference, not a wiring or firmware-flashing guide.** All pin/net rows are extracted from an internally consistent GenCAD file; their meanings and electrical characteristics are **not** verified on a physical BC-250. The original CAD is kept privately in the BC250 Research Library.

## Part identification

| Field | Value |
|---|---|
| Manufacturer | Realtek |
| Board part / family | `RTL8111H-CG` |
| GenCAD designator(s) | `U30` |
| Device role | PCI Express 10/100/1000 Ethernet controller |
| Identity evidence | GenCAD DEVICE and Realtek official product page |
| Firmware / programming | Driver-managed NIC; no BC-250-specific on-chip firmware image established. Optional EEPROM/ROM provisioning is not confirmed. |
| Vendor documentation | [Realtek RTL8111H(S)-CG manufacturer page](https://www.realtek.com/Product/Index?cate_id=194&id=3959&menu_id=391) |
| Source revision | Full GenCAD SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Physical board status | **Not visually or electrically verified** |

## Selected GenCAD connections

| Boardview pin / instance | GenCAD net label | Interpretation (source-level only) |
|---|---|---|
| `19` | `PERSTB` | PCIe reset |
| `21` | `LANWAKEB` | Wake signal |
| `12` | `CLKREQB` | Clock request |
| `16 / 15` | `GPP_CLK0N / GPP_CLK0P` | Reference clock pair |
| `14 / 13` | `HSIN / HSIP` | High-speed input pair |
| `18 / 17` | `HSON / HSOP` | High-speed output pair |
| `9 / 10` | `LAN_MDI3P / LAN_MDI3N` | Ethernet PHY differential pair |
| `27` | `LAN_LED_1000#` | 1Gbps LED status line |

This is a **selected subset** of the device's   connections, not a full pinout or validated schematic. `NC` is an unconnected-pin label, not a common conductive net. All net labels are source names; they do not establish levels, direction, current, timing or safety.

## Firmware and model plan

| Aspect | Research position |
|---|---|
| Firmware availability | Driver-managed NIC; no BC-250-specific on-chip firmware image established. Optional EEPROM/ROM provisioning is not confirmed. |
| Simulator first pass | Use an existing virtual NIC in QEMU for network stack tests; only mock BC-250-specific reset/wake signals when evidence warrants. |
| Physical calibration | Observe actual board revision/markings and safe, approved read-only diagnostics before promoting to reproduced evidence. |
| Restricted content policy | Link to vendor/upstream documentation; do not commit proprietary firmware, datasheet files or production programming images without explicit rights. |

## Open questions

| # | Unknown / validation requirement |
|---|---|
| 1 | Board PHY straps and EEPROM/flash presence |
| 2 | Wake-on-LAN behavior through actual power states |
| 3 | Driver/firmware revisions and measured NIC performance |

## References

- [Complete BC-250 GenCAD netlist (private source; report only)](../board/CONNECTIVITY-REPORT.md)
- [Community BC-250 component identification](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md)

See the [chip index](INDEX.md), [complete GenCAD report](../board/CONNECTIVITY-REPORT.md), and [safety policy](../../docs/SAFETY.md).
