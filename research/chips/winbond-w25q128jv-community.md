# Winbond 25Q128JV — possible community BIOS flash variant

> **Alternative, not verified installed hardware.** The community document literally says **`25Q168JVSQ`**, not `25Q128JVSQ`. Do not silently correct or substitute the part. Winbond documents `25Q128JVSQ` as a marking for its W25Q128JVSIQ family; that makes the interpretation plausible, not proven.

## Identity and evidence

| Field | Community representation | GenCAD representation |
|---|---|---|
| Board component | `BIOS_A1` | `BIOS_A1` |
| Raw device string | `Winbond 25Q168JVSQ` | `FLASH MXIC MX25L12872FM2I-10G 128MB/SPI/3V/SOP-8(200MIL)` |
| Size described | 16 MiB | Manufacturer MX25L12872F family is 128 Mbit / 16 MiB |
| Potential identification | W25Q128JV family **only a hypothesis** due to likely literal typo | Macronix MX25L12872F family specified by GenCAD |
| Physical marking / JEDEC ID | Unknown | Unknown |
| Voltage | Winbond W25Q128JV family: 2.7–3.6 V (manufacturer spec, not board measurement) | `+3.3V_SB` boardview net (not measured) |
| Firmware | May hold board BIOS; **no image retrieved** | Same function, but chip-specific protection/configuration unknown |
| Status | Source claimed, unverified | GenCAD-described, unverified physically |

## Firmware, register and modeling comparison

| Question | Winbond source/part alternative | Consequence |
|---|---|---|
| Family documentation | [Winbond W25Q-JV product](https://www.winbond.com/hq/product/code-storage-flash/qspi-nor/w25q-jv/?__locale=en&partNo=W25Q128JVSIQG) | Use only for family behavior, not an asserted installed part |
| Manufacturer datasheet search | [Official Winbond documents](https://www.winbond.com/hq/support/documentation/?__locale=en&category=%2F.categories%2Fresources%2Fdatasheet%2F&family=%2Fproduct%2Fcode-storage-flash-memory%2Fserial-nor-flash%2Findex.html&line=%2Fproduct%2Fcode-storage-flash-memory%2Findex.html&pno=W25Q128JV) | Verify model suffix and ID when the device can be identified safely |
| Storage model | Synthetic 16 MiB NOR; preserve manufacturer-specific status/ID variants | Do not assume read/erase/protection and JEDEC identity are interchangeable |
| Board signals | The **GenCAD** connects `BIOS_A1` to `SB_RSPI_CS#`, `SB_SPI_CLK`, `SB_SPI_DI`, `SB_SPI_DO`, and `+3.3V_SB` | Those are boardview connections for the **GenCAD-described design**, not proof for all revisions |
| Firmware possession | No firmware contents downloaded, copied or released | Firmware image rights must be assessed separately |

## Resolution

| Required evidence | State |
|---|---|
| Clear actual-board package marking | Missing |
| Confirm whether `25Q168JVSQ` was a transcription error | Missing |
| Read-only chip identity/version through an independently safe procedure | Not authorized or executed |
| Official schematic / assembly BOM linking board revision to installed part | Not obtained |

**Both alternatives remain valid research records.** See [Macronix GenCAD variant](macronix-mx25l12872f.md), [variant register](VARIANTS.md) and [community hardware source](https://github.com/mothenjoyer69/bc250-documentation/blob/main/hardware.md). No wiring or programming operations are authorized.
