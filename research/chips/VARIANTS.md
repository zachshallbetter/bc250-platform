# BC-250 component and wiring variants — source conflict register

> **Preserve both source claims.** The [full GenCAD](../board/CONNECTIVITY-REPORT.md) is internally consistent, but not a confirmed bill of materials for the reference PCB. The [community hardware notes](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md) are also evidence, not a safety-certified schematic or proof of our board's exact population.
>
> Machine-readable source records and literal statements: [VARIANTS.json](VARIANTS.json). The **raw community source says `25Q168JVSQ`**, which must not silently be rewritten to a presumed W25Q128 family part.

## Side-by-side conflict register

| ID / location | GenCAD claim | Community claim | Status / implications |
|---|---|---|---|
| `FLASH-BIOS-001` · `BIOS_A1` | `MX25L12872FM2I-10G` (Macronix; design file) | `Winbond 25Q168JVSQ`, 16 MiB (literal published string) | **Resolved on one board by package marking: Macronix `MX25L12872F`** (16 MiB, 3.3 V, SOIC-8), matching the design file; the Winbond string does not match this unit. Both source strings kept for other revisions; JEDEC ID still to be read (FW-010) |
| `FLASH-SIO-001` · `SIO1_R` | `MX25V4035FM2I` | `MX25L4006E` | **Unresolved substitution**. Both 4 Mbit; vendor specifications differ in voltage range, modes and timing |
| `CONNECTOR-J2001-004` · J2001 pad 4 | Net `PWR_SW` | `PGD` = `PGOOD`; source claims 5 V when chassis PSU2 attached | **Critical, do not manipulate.** Signal label is not a circuit function; no jumper, grounding or applied voltage without board-revision confirmation |
| `CONNECTOR-J4004-008` · J4004 | Pad 8: `PROGRAM#` | `UNK` on connector sketch; note says tied to ground via 10 kΩ | **Pin numbering/function not reconciled**. Do not infer programming enable or safe probe |
| `REGULATOR-PUIO1-ROLE` · PUIO1 | `ISL95712` with `+VMEMIO`-named signals | `ISL95712` described as *Core supply PMIC* | **Interpretive difference**: IC identity agrees; rail function not established from either description |
| `FAN-NUMBERING` · J4003 | `CPUFAN`, `AUXFAN0–2`, `SYSFAN` tach/PWM nets | F1–F5, with reported BIOS→Linux index mapping `1→2, 2→3, 3→4, 4→5, 5→1` | **Terminology mapping**. Keep both; no inference about a physical fan without validation |

| `CONNECTOR-I2C-001` · I2C_HEADER1 | Pad 1 `SMB0_DA_ISO` (data), pad 2 `SMB0_CL_ISO` (clock), pad 3 `GND` | Sketch `> [ SCL SDA GND ]` with SCL described as lower-board side | **Orientation/numbering unclear.** Physical pin-1 marking and board revision must be independently matched before any bus connection |

## Flash variants with manufacturer references

| Property | GenCAD `BIOS_A1` | Community `BIOS_A1` | GenCAD `SIO1_R` | Community `SIO1_R` |
|---|---|---|---|---|
| Vendor / model | Macronix MX25L12872F | Winbond `25Q168JVSQ` literal; W25Q128JV **possible interpretation** | Macronix MX25V4035F | Macronix MX25L4006E |
| Family density | 128 Mbit / 16 MiB | Community says 16 MiB; W25Q128JV manufacturer family = 128 Mbit | 4 Mbit / 512 KiB | 4 Mbit / 512 KiB |
| Electrical reference | Boardview net `+3.3V_SB` (not measured) | Winbond W25Q128JV family 2.7–3.6 V; applicability uncertain | Macronix 2.3–3.6 V | Macronix 2.7–3.6 V |
| Source level | GenCAD `DEVICE/PART` | Community text and a possible vendor interpretation | GenCAD `DEVICE/PART` + Macronix AN0854 | Community text + Macronix AN0854 |
| Firmware contents | Not acquired | Not acquired | Not acquired | Not acquired |
| Per-model document | [Macronix BIOS](macronix-mx25l12872f.md) | [Winbond community variant](winbond-w25q128jv-community.md) | [Macronix GenCAD SIO](macronix-mx25v4035f.md) | [Macronix community SIO](macronix-mx25l4006e-community.md) |

**Do not equate pin-compatible or partially command-compatible flash devices with firmware, reset, JEDEC ID or voltage compatibility.** The GenCAD `PART` text uses `128MB` and `4MB`; the manufacturer families use **Mbit**, resulting in 16 MiB and 512 KiB respectively. Both raw and interpreted units are recorded in [VARIANTS.json](VARIANTS.json).

## Focused Nuvoton + Renesas research

| Subsystem | Manufacturer-level fact / known design | Unknown in this BC-250 |
|---|---|---|
| Nuvoton `NCT6686D(B)` / `UIO1` | Public Nuvoton hardware document describes an 8051-family embedded controller executing from external SPI NOR, watchdog, SMBus and up to 8 fan PWM/tach channels | Board-specific controller program and startup code; which functions actually work and are wired |
| Nuvoton `SIO1_R` flash | Netlist has a dedicated `SIO_SPI_*` connection and standby supply label | Installed Macronix variant, actual firmware contents, safe independent recovery mechanism |
| Renesas `ISL69247` / `PUA1` | GenCAD shows `CORE_GFX_EN`, core/GFX PWM, PG, PMBus clock/data and alert nets | Complete public programming reference, PMBus addresses, C51 configuration and rail thresholds |
| Renesas `ISL95712` / `PUIO1` | Renesas documents SVI2 and PMBus dual-output controller; GenCAD labels memory-I/O enable, PWROK, PGOOD and I²C nets | Correct board rail ownership, settings, PMBus path to `I2C_HEADER1`, measured voltage and sequencing |
| Six `ISL99360` smart power stages | PWM-driven current/power stages; six instances recorded in GenCAD | Actual rail phase allocations, protection behavior and thermals |

### What to collect and how to store it

| Data class | Acquisition target | Storage policy |
|---|---|---|
| Public datasheet and application notes | Official vendor URLs, revisions, feature summaries, specific pin/command tables | Link and cite in per-chip records; avoid copying entire copyrighted PDFs into repository |
| Community hardware and fan maps | Exact source text and Git blob SHA | Preserve literal wording alongside source-specific interpretation |
| Firmware binaries / programming configurations | Record official distribution URL/version and rights; only lawful, authorized firmware inspection | Store **metadata and hashes** first; do not auto-download, publish or flash proprietary blobs |
| Physical installed components | High-resolution board photographs and later safe board fingerprinting | Separate model/board-revision evidence; do not overwrite source claim |
| Regulator telemetry | Manufacturer protocol behavior, then authorized read-only board logs | No register writes, PMBus scans, live frequency/voltage tuning or automated control in this research phase |

## Evidence model for the simulator

A simulated component should have a **variant set**, not a single asserted part. Each candidate carries: `designator`, `part`, `source_id`, `raw_source_text`, `source_revision`, `verification_grade`, `electrical_characteristics_source`, `model_fidelity` and `resolution_state`. A model run must record which variant profile was selected and use only verified or explicitly synthetic semantics. Unresolved electrical differences must default to unknown—not a power-on or programming action.

## Next resolution gates

1. Obtain clear photos of the actual BIOS and SIO flash package markings and the PCB silkscreen/revision.
2. Reconcile J2001's `PWR_SW` label vs `PGD` functional report using an independent circuit review. **Do not apply power or alter the signal** based on either source.
3. Confirm exact Nuvoton firmware identity/version through an authorized, board-safe, read-only process; do not assume a flash chip identity reveals its program.
4. Determine which Renesas control/telemetry commands are observable without risky probing, with documented approval gates.
5. Update the simulator's two flash profiles and board controller mocks only with source-graded behavior.

## Source anchors

- [Complete GenCAD connectivity and SHA-256](../board/CONNECTIVITY-REPORT.md)
- [Original community hardware notes](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md) (Git blob SHA `f4815845a768ed259693cc75282d6dca4660ba78`)
- [Macronix AN0854 Rev. 3 variant comparison](https://www.macronix.com/Lists/ApplicationNote/Attachments/2130/AN0854V3-Comparison%20of%20Macronix%20MX25V40066%20MX25V4035F%20%20MX25V4006E%20and%20MX25L4006E.pdf)
- [Winbond W25Q128JV family](https://www.winbond.com/hq/product/code-storage-flash/qspi-nor/w25q-jv/?__locale=en&partNo=W25Q128JVSIQG)
- [Nuvoton NCT6686D external-architecture datasheet](https://www.nuvoton.com/resource-files/NCT6686D_HW_Datasheet_V0_5.pdf)
- [Renesas ISL95712](https://www.renesas.com/en/products/isl95712)

All claims remain source-derived unless physically verified; no firmware content has been obtained for these chips.
