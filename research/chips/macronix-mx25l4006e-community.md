# Macronix MX25L4006E — community Super I/O flash variant

> **Community-reported alternative**, not proof this device is installed on the reference BC-250. Keep alongside the GenCAD-described `MX25V4035FM2I` variant.

## Identity and source comparison

| Attribute | Community MX25L4006E | GenCAD MX25V4035F |
|---|---|---|
| Designator | `SIO1_R` | `SIO1_R` |
| Raw part claim | `Macronix MX25L4006E` | `FLASH MXIC MX25V4035FM2I 4MB/SPI/3V/SOP-8(200MIL)` |
| Density | 4 Mbit = 512 KiB | 4 Mbit = 512 KiB |
| VCC operating range | 2.7–3.6 V | 2.3–3.6 V |
| Basic READ max frequency | 33 MHz | 50 MHz |
| 4 KiB sector erase | Yes | Yes |
| Typical 32 KiB erase support | Manufacturer comparison lists no 32 KiB mode | Manufacturer comparison lists 32 KiB |
| Program buffer | 256 bytes | 256 bytes |
| Suspend/resume | Not listed | Listed |
| Status | Community-reported, unverified physically | GenCAD-specified, unverified physically |

The voltage and feature figures are from [Macronix AN0854 Rev. 3 comparison](https://www.macronix.com/Lists/ApplicationNote/Attachments/2130/AN0854V3-Comparison%20of%20Macronix%20MX25V40066%20MX25V4035F%20%20MX25V4006E%20and%20MX25L4006E.pdf). They are device **ratings and capabilities**, not measured BC-250 operating conditions.

## Firmware / simulator model

| Item | Research position |
|---|---|
| Controller | Nuvoton NCT6686D board Super I/O (community + GenCAD agree on family) |
| External flash | No community firmware image obtained or redistributed |
| GenCAD interface | `SIO1_R` has `SIO_SPI_CS#`, `SIO_SPI_CLK`, `SIO_SPI_DI`, `SIO_SPI_DO`, `SIO_SPI_WP#`, `SIO_SPI_HOLD#`, `+3VSB_A`; not proven for substituted part |
| Model behavior | Selectable synthetic MX25L4006E or MX25V4035F profile, no production bytes |
| Safety | Physical part ID and rail characteristics required before any programmer or firmware action |

## Open verification questions

| Question | State |
|---|---|
| Actual chip marking and serial-flash variant | Unknown |
| JEDEC ID and protection configuration | Unverified |
| Board firmware image format and Nuvoton boot dependency | Unknown |
| Whether the PCB used both parts across revisions | Unknown |

See [GenCAD variant](macronix-mx25v4035f.md), [source conflict register](VARIANTS.md), and [Macronix product page](https://www.mxic.com.tw/en-us/flash-memory-solutions/automotive/Pages/spec.aspx?m=Automotive&n=PM1626&p=MX25L4006E).
