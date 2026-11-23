# VIRT-008: virtual board peripherals, firmware-generated ACPI and power/SIO boundaries

**Status:** offline research map, 2026-11-22. Nothing was observed on a physical BC-250, and no firmware was executed or downloaded for this work. Machine-readable map: [`peripheral-map.json`](peripheral-map.json) ([schema](../../schemas/peripheral-map.schema.json)). Checks and fixture runner: [`tools/virt_peripherals.py`](../../tools/virt_peripherals.py). Ticket: [VIRT-008](https://github.com/zachshallbetter/bc250-platform/issues/105). Builds on [VIRT-002](ROBIN-DEVICE-CONTRACT.md) and [VIRT-004](BOOT-FEASIBILITY.md).

**Scope.** This specifies which peripherals a virtual BC-250 would need, where each one's identity and interface come from, and what stands in for it. It separates generic QEMU devices from the BC-250-specific Nuvoton, Renesas, GDDR6, FCH and firmware-generated interfaces. It does not build any device model beyond one source-only fixture, and it does not resolve any hardware disagreement.

## Sources

All in-repo sources are pinned to main at `1bbb259`:
- the GenCAD connectivity report and connector notes (CAD SHA-256 `decef01f…65d8`);
- the committed chip dossiers, which tabulate selected GenCAD nets per part;
- the [variant register](../chips/VARIANTS.json);
- the VIRT-002 contract and VIRT-004 feasibility report;
- [CAP-019](../firmware/NCT6686D-BIOS-INIT.md), [VIRT-011](../firmware/VIRT-011-NCT6686D-EXEC.md), [VIRT-012](../firmware/VIRT-012-FANTUNING-EXEC.md), [BIOS P3.00](../firmware/BIOS-P3.00.md) and [setting dependencies](../firmware/SETTING-DEPENDENCIES.md).

The subsystem firmware [registry](../firmware/registry.json), merged from [PR #96](https://github.com/zachshallbetter/bc250-platform/pull/96), is cited at `378e0e3` and not edited. Every registry id the map cites was re-checked at that revision. QEMU model presence follows VIRT-002's pinned tree listing (`8f66cb7`). Devices that listing does not cover are marked "not checked" rather than given a QEMU model.

The private GenCAD file itself was not re-queried. Net memberships come from the committed tables, which list selected pins, not every pin.

## Device matrix

Each device in the map records:
- **expected ID:** every claim kept with its evidence level;
- **software interfaces;**
- **firmware or configuration requirements;**
- **virtual substitute:** its status, any QEMU model and any project fixture;
- **physical unknowns and non-goals.**

| Device | Designators | Expected ID (strongest claim) | Interface highlights | Virtual substitute |
|---|---|---|---|---|
| Robin APU | U25 | `100-000000656` / `BL5R2` (CAD); PCI functions per VIRT-002 (community) | PCI config, IOMMU MMIO, SMB0 pins, SMU mailbox | custom device required (VIRT-002) |
| Bolton-D2H FCH | SU1 | `218-0844029` (CAD) | LPC bridge decode via ECAM `0xE00A3000` (reproduced), ACPI PM timer `0x408`, BIOS SPI, SMBus | stock model differs (Intel ICH9 LPC) |
| NCT6686D eSIO | UIO1 | `NCT6686D(B)` (CAD); chip ID `0xD440` (upstream, unpinned) | 0x2E/0x2F config protocol, LDN 0x0B EC window at 0x0A20, LDN 0x05 KBC at 0x60/0x64 IRQ 1 (all reproduced) | fixture only ([source-only fixture](fixtures/nct6686d-source-only.json)) |
| SIO program flash | SIO1_R, SIO1_R_1 | `MX25V4035FM2I` (CAD) vs `MX25L4006E` (community) | SPI to UIO1 through ORN3 | not emulated (no image) |
| Host BIOS flash | BIOS_A1 | `MX25L12872FM2I-10G` (CAD) vs `25Q168JVSQ` raw string (community) | SPI shared with SU1 and J4004 | stock model differs (no PSP stage) |
| ISL69247 | PUA1 | `ISL69247IRAZ-T-C51` (CAD) | PMBus / alert labels | not emulated |
| ISL95712 | PUIO1 | `ISL95712HRZ-T` (CAD) | SVI2 and I²C labels | not emulated (role disputed) |
| ISL99360 stages | PUA11–PUA24 | `ISL99360FRZ-T` (CAD) | PWM / fault / temperature labels only | not emulated |
| GDDR6 | U27–U43 | `MT61K512M32KPA-14:C` (CAD) | per-device reset and clock label families | not emulated (training cannot be emulated) |
| RTL8111H | U30 | `RTL8111H-CG` (CAD); `10ec:8168` family (upstream) | PCIe GPP lane, PERSTB, wake | generic substitute for service tests |
| CBTL04083B mux | M2U2 | `CBTL04083BBS` (CAD) | select on `M2_1_CFG` | not emulated (route must be stated) |
| ACPI tables | — | DSDT/SSDT1/SSDT2, IVRS with IOMMU (community) | built by `ACPI`, `AmdAcpiDxe`, `AcpiS3SaveDxe` | stock model differs (QEMU tables) |
| SMBIOS | — | unknown | built by `Smbios`, `SmbiosBoard`, `AmdSmbiosDxe` | stock model differs |
| Connectors | J2001, I2C_HEADER1, J4003, TPMS1, AUTO_PWRON1 | — | net labels only | not emulated |

Every device lists physical-probing and firmware-writing operations among its non-goals, per the VIRT safety gate.

## Dependency graph

The graph has 57 edges: 4 ACPI generation, 5 reset, 5 interrupt, 20 bus and 23 power. The nodes are the 18 devices, plus 40 net-label nodes, 5 firmware-module nodes and 2 Setup-setting nodes.

- **GenCAD edges are label membership, not behavior.** A GenCAD-derived edge connects a device to a *net-label node*, for example `bolton-fch` → `SLP_S4_S5#` on pin W2 and `nct6686d` → `SLP_S4_S5#` on pin 84. Its direction is always `unknown`, it carries no level, timing or pull, and the schema refuses any other direction for a `cad_source_claim` edge. Two devices on one label are linked only through that label node.
- **Reproduced edges state what code does.** Examples:
  - the BIOS programs LPC decode for the Super I/O window (`bus.lpc-config`);
  - the fan modules write EC pages through 0x0A20 (`bus.ec-window`);
  - LDN 0x05's IRQ select is set to 1 (`irq.kbc-irq1`);
  - the Setup fan questions select the curve (`power.fan-curve-select`).
- **ACPI generation edges** are reproduced only as far as module presence. The tables themselves exist at run time, and the DXE phase is blocked offline (VIRT-004). IVRS depending on SVM/IOMMU, and the IOMMU base it reports, are community claims.
- **Every edge is `measured: false`.** The schema allows no other value.

**Open questions recorded as unknown edges:**
- which devices share the SMB0, CORE_GFX PMBus and ISL95712 I²C buses;
- the physical LPC/eSPI link between SU1 and UIO1, and whether TPMS1 is on it;
- which controller the APU's SVI2 drives;
- power-on order and the driver of each PWROK/PGOOD/SLP net;
- everything the EC program does.

## Conflicts kept unresolved

| Conflict | Variant record | Claims | Virtual handling |
|---|---|---|---|
| `j2001-pin4` | `CONNECTOR-J2001-004` | GenCAD `PWR_SW` vs community `PGD` | No virtual signal on this pad; PWR_SW and PGD never treated as one function |
| `sio-flash-identity` | `FLASH-SIO-001` | GenCAD `MX25V4035FM2I` vs community `MX25L4006E`; second footprint `SIO1_R_1` population unverified ([registry](../firmware/registry.json)) | No virtual flash; the fixture does not model the MCU program |
| `i2c-orientation` | `CONNECTOR-I2C-001` | GenCAD pad 1 data / pad 2 clock vs community `[ SCL SDA GND ]` | Pads map to labels only; no SMBus endpoint on a numbered pin |
| `puio1-role` | `REGULATOR-PUIO1-ROLE` | GenCAD `+VMEMIO_*` labels vs community "core supply PMIC" | Not emulated; no rail assigned |

Each conflict lists the devices and edges it touches, and each of those carries the conflict id back. `check_map` reports a conflict that is resolved, missing, or not carried by what it affects. It also confirms that the cited variant records are still `unresolved` in `VARIANTS.json`. `FLASH-BIOS-001`, `CONNECTOR-J4004-008` and `FAN-NUMBERING` stay listed as related open records.

## Source-only peripheral fixture

[`fixtures/nct6686d-source-only.json`](fixtures/nct6686d-source-only.json) ([schema](../../schemas/peripheral-fixture.schema.json)) declares only cited facts:
- the 0x2E/0x2F configuration protocol (enter `0x87 0x87`, exit `0xAA`, LDN select at 0x07) and the EC page/index/data window with its `0xFF` framing, from CAP-019;
- the chip ID bytes `0xD4`/`0x40`, from the Linux `nct6683` constant as recorded by VIRT-011. That driver revision is not pinned, so these carry `upstream_source`.

`SourceOnlySio` runs it:
- **Reads:** a read returns a declared value or a value written earlier in the same run, together with its provenance. Any other read raises `UnmodeledAccess`. This differs deliberately from VIRT-011's execution model, which answers undeclared reads with a configurable default.
- **EC window:** it appears only after a run programs LDN 0x0B's base and activation, as the BIOS init table does. `tests/test_virt_peripherals.py` replays the unmasked init-table writes, gets base 0x0A20, and round-trips an EC write. It also shows a masked init-table entry cannot be evaluated, because the register's prior value is unknown.
- **Labels:** the schema and the constructor both refuse the fixture if it is labelled calibrated or physical, or if its label does not start with "Source-only fixture".

The fixture is not a device model. It has no fan, watchdog, power or reset behavior, and it says nothing about the EC program.

## Firmware registry cross-reference

| Registry id | Where it appears here |
|---|---|
| `sio` subsystem, `sio-flash`, `sio-fans` edges | `nct6686d`, `sio-flash`, `bus.sio-flash-uio1`, `power.fan-curve-select` |
| `sio-oem-image` artifact, `sio-image` gap | `sio-flash` substitute (not emulated) and `unknown.ec-program` |
| `fch-flash`, `mux-select`, `PUA11`–`PUA24`, `smu-vrm`, `iommu` edges | `bios-flash`, `cbtl04083b`, `isl99360`, `power.smu-vrm`, `acpi.ivrs` |
| `renesas-c51`, `smart-stages`, `stock-acpi-smbios`, `mux-selector` artifacts | firmware/config requirements and substitutes of PUA1, the stages, SMBIOS and M2U2 |

## Limits

- Nothing here was observed on a board. The map is `derived_analysis` / `unverified` / L0.
- The net tables are selected pins from the dossiers, not a full netlist query. A label absent here may still exist in the CAD.
- QEMU presence beyond VIRT-002's listing was not checked. The fixture is the only executable artifact, and it is source-only.
- No conflict is resolved, and no GenCAD label is turned into a direction, level, timing or behavior.
