# BC-250 chip and controller reference index

> The following tables document **11 GenCAD-listed chip or controller models (plus 2 separately documented community alternatives)** covering **23 reported PCB component positions** in the complete GenCAD file. These are source-derived part identifiers, not confirmed physical chip markings. Neither named electrical nets nor public datasheets establish safe probing, power sequencing or firmware programming.

## Identified chip models

| Device model | GenCAD designators | Role | Evidence and key uncertainty | Individual reference |
|---|---|---|---|---|
| AMD Robin APU | U25 | CPU / GPU / SMU / PSP | High / opaque internals | [Open](amd-robin-apu.md) |
| Micron MT61K512M32KPA-14:C | U27, U29, U31, U33, U37, U39, U41, U43 | Eight GDDR6 memory devices | High CAD / timing unknown | [Open](micron-gddr6-mt61k512m32kpa-14c.md) |
| Renesas ISL69247 | PUA1 | Multiphase CORE/GFX controller | High CAD / configuration unknown | [Open](renesas-isl69247.md) |
| Renesas ISL95712 | PUIO1 | Memory-I/O regulator | High CAD / configuration unknown | [Open](renesas-isl95712.md) |
| Renesas ISL99360 | PUA11, PUA12, PUA21–PUA24 | Six smart power stages | High CAD / board limits unknown | [Open](renesas-isl99360.md) |
| Nuvoton NCT6686D | UIO1 | Fan / GPIO / monitoring / power control | High CAD / firmware unknown | [Open](nuvoton-nct6686d.md) |
| Macronix MX25L12872F | BIOS_A1 | Main 16 MiB BIOS SPI flash | High CAD / physical substitution possible | [Open](macronix-mx25l12872f.md) |
| Macronix MX25V4035F | SIO1_R | Super I/O 512 KiB SPI flash | High CAD / physical substitution possible | [Open](macronix-mx25v4035f.md) |
| AMD Bolton-D2H | SU1 | Chipset / FCH I/O | High CAD / registers unknown | [Open](amd-bolton-d2h.md) |
| Realtek RTL8111H | U30 | PCIe Gigabit Ethernet | High CAD / board programming unknown | [Open](realtek-rtl8111h.md) |
| NXP CBTL04083B | M2U2 | PCIe/SATA-path mux | High CAD / selector behavior unknown | [Open](nxp-cbtl04083b.md) |

**Two separately documented alternatives:** [Winbond community BIOS flash](winbond-w25q128jv-community.md) and [Macronix community SIO flash](macronix-mx25l4006e-community.md). These are **not additional confirmed PCB positions**.

[**Compare all raw GenCAD and community descriptions**](VARIANTS.md) · [Machine-readable variant records](VARIANTS.json)

Each linked reference has four standardized sections: **part identification**, **selected GenCAD connections**, **firmware and model plan**, and **open questions**, with tables and external documentation links. It is **one file per distinct model**, not one redundant file for every copy of a memory chip or power stage.

## Firmware and documentation acquisition

The [subsystem research registry](../firmware/README.md) records the verified local P3.00 pair, AMD firmware ranges, upstream driver firmware and remaining acquisition gaps. The physical flash variant claims below remain open.

| Category | What to obtain | Where / method | Availability or restriction |
|---|---|---|---|
| Main BIOS flash | Chip datasheet, physical marking/JEDEC ID, legally acquired platform firmware reference | [Macronix file](macronix-mx25l12872f.md), BIOS vendor or original machine backup via separately approved read-only method | Board contents not archived in this repository; community P3.00 images are profiled offline in [BIOS P3.00 findings](../firmware/BIOS-P3.00.md), which says nothing about what a given board holds |
| Super I/O flash | Serial NOR documentation, Nuvoton controller specification and version evidence | [Macronix SIO flash](macronix-mx25v4035f.md) and [Nuvoton controller](nuvoton-nct6686d.md) | Executable firmware and controller programming remain unknown |
| APU SMU / PSP | Revision-matched driver/firmware tables, independent disassembly notes and safe traces | [BC-250 research](https://github.com/lorek123/bc250-notes), [SMU reverse engineering](https://github.com/bc250-collective/amd_smu_reverse_engineering) | No authorized redistribution of proprietary blobs |
| Power controllers | Datasheets, read-only telemetry capabilities, board-specific programmed defaults | [ISL69247](renesas-isl69247.md), [ISL95712](renesas-isl95712.md) and [ISL99360](renesas-isl99360.md) | PMBus access, calibration and write restrictions unverified |
| GDDR6 | Exact part data sheet and vendor memory organization/thermal specifications | [Micron GDDR6](micron-gddr6-mt61k512m32kpa-14c.md) | Timing/training and per-die temperature access unverified |
| FCH / NIC / PCIe mux | Product manuals, drivers, model-relevant PCI interfaces | [Bolton-D2H](amd-bolton-d2h.md), [RTL8111H](realtek-rtl8111h.md), [CBTL04083B](nxp-cbtl04083b.md) | Full chip register maps and board strap configurations may be unavailable |

## Source-specific variants (no automatic winner)

The [variant ledger](VARIANTS.md) preserves raw strings for **seven open disagreements or terminology differences**, including a literal Winbond `25Q168JVSQ` that must not be silently interpreted as a real `25Q128JVSQ` product marking. It also documents why the two different Macronix 4-Mbit flash families cannot be assumed identical, and how the Nuvoton / Renesas chip documentation maps to actual board-named nets.

## Highest-impact discrepancies

| Designator | Complete GenCAD | Earlier community documentation | Disposition |
|---|---|---|---|
| `BIOS_A1` | Macronix **MX25L12872FM2I-10G** | Literal `25Q168JVSQ` (possibly typo for `25Q128JVSQ`, not verified) | Unknown installed model; preserve both records and inspect actual package |
| `SIO1_R` | Macronix **MX25V4035FM2I** | Macronix **MX25L4006E** | Possible substitution; compare JEDEC IDs only with an approved non-invasive approach |
| `J2001` pin 4 | `PWR_SW` net name | `PGD` power-good label | **Critical electrical discrepancy** — no jumper, short or connection without board-level verification |

### Other unresolved comparisons

| Location | GenCAD source | Community source | Reference |
|---|---|---|---|
| `J4004` | Pin 8 `PROGRAM#` net | `UNK` descriptor / possible grounding via resistor | [Variant register](VARIANTS.md) |
| `PUIO1` | `+VMEMIO`-named regulator nets | ISL95712 described as core supply PMIC | [Variant register](VARIANTS.md) |
| `J4003` | CPU, AUX and SYS fan signal names | F1–F5 and BIOS↔Linux numbering map | [Variant register](VARIANTS.md) |
| `I2C_HEADER1` | Pad 1 is data, pad 2 is clock | Illustration orders SCL, SDA, GND | [Variant register](VARIANTS.md) |

## Engineering priorities

1. **SIO and firmware ownership:** confirm Nuvoton external-flash contract, controller initialization and power-button/fan behavior from permitted documentation.
2. **Power sequencing:** assemble a source-graded relation between ISL69247, ISL95712, six ISL99360 stages and their PG/enable/alert net families. Never treat topology as a voltage or sequencing specification.
3. **GDDR6:** obtain exact Micron organization and reset/clock details, model a purely synthetic memory training failure and thermal alarm.
4. **APU/SMU:** separate publicly documented AMD driver-level semantics from community reverse-engineered SMU firmware claims.
5. **Peripheral compatibility:** defer low-value per-chip NIC/PCIe simulation where mature QEMU virtual devices can exercise the software stack.

## Provenance and safety

- GenCAD uploaded source: `bc250-complete.cad`; SHA-256 `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8`; privately archived.
- Source integrity: 2,163 components, 1,446 signals, 9,617 node memberships; **zero structural pin/node conflicts**.
- [Complete connectivity analysis](../board/CONNECTIVITY-REPORT.md) · [source manifest](../board/sources.json) · [safety policy](../../docs/SAFETY.md)
- Official datasheet availability varies. An external source link is **not** proof that every document has been downloaded, read in full or licensed for redistribution.
- No board firmware dumps, vendor PDF files, game binaries, keys or proprietary SDKs have been copied into these Markdown references.
