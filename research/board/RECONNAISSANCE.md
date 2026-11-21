# BC-250 board connectivity reconnaissance

**Date:** 2026-11-21  
**Scope:** Source inspection and engineering model design only. No physical wiring or flash instructions are approved. Source IDs refer to [sources.json](sources.json).

## Online boardview inspection (separate evidence; must be reconciled with uploaded partial file)

- File begins with `$HEADER`, `GENCAD 1.4`, and `REVISION "NA"`; filename says `r1.00`. These are different metadata fields, not proof that the model matches a future purchased board.
- The top-level board outline is a rectangle; `$PADS`, `$COMPONENTS`, `$SHAPES`, `$DEVICES`, and `$SIGNALS` sections are present.
- Components `BIOS_A1`, `J1000`, `J2000`, `J2001`, `J4003`, `J4004`, and `J2` appear in `$COMPONENTS`. `J2` is listed on `BOTTOM`; major power connectors and SPI header are listed on `TOP`.
- `$SIGNALS` includes `+VDDCR_S5_PG` with `AUTO_PWRON1` pin 1 and a separate unnamed net for `AUTO_PWRON1` pin 2 and `UIO1` pin 4. This is evidence of net affiliation, **not** a complete power-sequencing specification.
- `GND` includes `BIOS_A1` pin 4, consistent with a conventional 8-pin SPI flash package; actual programming pin orientation/voltage remain unverified.
- Device names for power-domain testpoints include VCORE, VGFX, MEMIO, MEMVPP, SOC and other rails. These labels do not establish normal voltage, current limit or safe measurement locations.

## User-uploaded GenCAD analysis (verified for this exact file)

The uploaded `ASRock AMD BC-250_ISL_X5R r1.00.cad.txt` was saved to the private **BC250 Research** Library along with a machine-readable inspection report. Exact SHA-256: `abbf5760362b17639883afaa5d9dc27833a1e1eb743c7f08b72226a893e13132`.

| Data | Observed |
|---|---:|
| Bytes | 1,627,673 |
| Lines | 65,478 |
| Components | 2,163 |
| Shapes | 2,163 |
| Shape pins | 9,617 |
| Device entries before truncation | 29 |
| Signals / nodes | **0 / 0** |

The file **ends inside `$DEVICES`**, omits `$SIGNALS`, and lacks the final `$END` marker. Therefore it cannot support any electrical connectivity proof; the preceding online boardview observations may refer to a different/complete export and should not be presented as established findings from the upload.

The board's component/footprint inventory is useful for modeling placement. Pin quantities reported by the parser include footprint/mechanical pins; they are not validated connector contact counts.

## Community source material (unverified on our board)

`HARDWARE-001` identifies J4003 as a fan/backplane connector and J4004 as main BIOS SPI. These are separate connectors and not a designator conflict. It distinguishes J1000 primary PCIe-style power and J2000/J2001 backplane connectors; it warns that J2001 PGD must not be treated as ground.

The report also identifies the Nuvoton NCT6686D Super I/O, separate BIOS and Super I/O SPI flash parts, Renesas/Intersil voltage regulators, Realtek NIC, NXP PCIe mux and AMD FCH. Chip identity is source-claimed until PCB markings or compatible board revision are inspected.

`FIRMWARE-001` reports that IOMMU and P-states were tested on a particular modified BIOS/kernel combination and describes a board-specific SMU mailbox. Those findings are not universal to stock firmware or our reference board. It also warns some mailbox probes can hang the SMU.

## Proposed model boundaries

1. **Topological graph:** components, pads, signal names and connections. Exact data imported from a validated GenCAD parser; preserve anonymous net identifiers and coordinate units.
2. **Board control model:** fan PWM/tach, Super I/O, supply rails, PGD, startup jumpers, reset and flash. Start with synthetic state machines and explicit uncertainty.
3. **Firmware/OS interfaces:** ACPI table fixtures, PCI config identities, SMU mailbox mock, fault/timeouts; original firmware is never required by the simulator.
4. **Physical calibration:** when hardware arrives, record exact board/silkscreen and BIOS revisions and read-only observations; check simulated vs real traces.

## Data/parser design requirements

- Parse and validate `$HEADER`, `$BOARD`, `$PADS`, `$SHAPES`, `$COMPONENTS`, `$DEVICES`, `$SIGNALS`, and closing sections.
- Build a component-to-pin, signal-to-node graph with no unverified inferred edges. Preserve model coordinates, layer, rotation and provenance for every parsed node.
- Handle large shared ground nets without materializing an unbounded pairwise connection graph.
- Validate whether every `NODE component pad` resolves to a declared component/pin; report orphans and duplicates rather than silently discarding them.
- Store parsed **derived** JSON only after source license/redistribution evaluation; avoid publishing a reconstructed netlist if it is a substantive unlicensed copy of restricted design data.
- Prepare fixture-only tests that do not need the real GenCAD file to run publicly.
- Simulations must report **modeled**, **source-claimed**, **reproduced on hardware**, or **verified**; they must never present a simulated success as hardware validation.

## Prioritized tracing questions

1. J1000 vs J2000/J2001 supply/ground and power-good topology.
2. BIOS_A1/SIO1_R SPI buses, controller ownership and reset/power sequencing.
3. UIO1 fan PWM/tach inputs and J4003/CPU_FAN1 wiring.
4. I2C_HEADER1 paths to PMBus and power controllers.
5. ACPI/BIOS startup dependencies and timing between rails.
6. Super I/O watchdog, button input, external recovery feasibility.
7. Candidate VCN/SMU subsystem boundaries (cannot derive internal APU nets from the boardview).

## Open limitations

- A separate **user-uploaded partial GenCAD** was archived in the private Research Library and SHA-256 hashed. It lacks signal nets and cannot be used for topology extraction. A complete net-bearing source remains a requirement.
- Manufacturer datasheet PDFs were identified but not inspected in full here.
- Boardview is not a full schematic, and nets do not reveal every component's internal truth table or rail sequencing.
- Third-party source licensing is not yet resolved. The repository preserves metadata and our research notes; it does not vendor copyrighted board files or firmware.
- No first-party board-specific simulator exists yet; next decision is choosing a stable schema and fixture-first parser strategy before QEMU device emulation.


## Complete uploaded file — 2026-11-21

The user supplied `bc250-complete.cad`, an exact bytewise extension of the earlier partial upload. SHA-256: `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8`; 1,923,019 bytes, 80,813 logical lines, 2,163 components/shapes, 9,617 shape pins, 2,163 devices, 1,446 signals and 9,617 node memberships. `$SIGNALS` and `$ENDSIGNALS` are present. The file ends with `$ENDSIGNALS`, without a standalone `$END`, which the analyzer accepts as a closed final section.

The complete file passes internal integrity checks: every node resolves to a component and shape pin, with zero duplicate node memberships or unresolved pins. This **supersedes the earlier missing-netlist blocker for this new file**, but not the need for physical board/revision verification, supply characteristics, pin orientation or power sequencing. The original CAD stays in the private Library; see [full connectivity findings](CONNECTIVITY-REPORT.md) and [source metadata](sources.json).

**Critical discrepancy:** the complete GenCAD labels J2001 pin 4 `PWR_SW`; an earlier community account describes this position as a power-good/PGD signal. Do not assert these labels are equivalent, and do not connect or short this position until separately verified. The `NC` signal groups unconnected pins and is not a shared physical electrical net.


## Part-level follow-up

See the [chip dossiers](../chips/INDEX.md) for **one file per distinct chip model**, with selected GenCAD nets, public documentation, firmware status, model plan and specific unresolved questions. Exact manufacturer part numbers are read from the completed GenCAD `DEVICE/PART` records, not independently verified chip markings. The main BIOS and eSIO SPI-flash identifications conflict with earlier community notes; inspect the actual assembled board before any assumptions about device programming.
