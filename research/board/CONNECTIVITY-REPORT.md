# BC-250 complete GenCAD — connection integrity and source analysis

This is a read-only, source-derived boardview analysis, **not** a verified electrical schematic, pinout, measurement protocol, or approval to connect hardware.

## Source identity and completeness

| Property | Observed |
|---|---:|
| Source filename | `bc250-complete.cad` |
| SHA-256 | `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8` |
| Bytes | 1,923,019 |
| Logical lines | 80,813 |
| Components | 2,163 |
| Shapes | 2,163 |
| Footprint pins | 9,617 |
| Device definitions | 2,163 |
| Signals | **1,446** |
| Node memberships | **9,617** |
| Parser findings | **0 integrity errors** |

The earlier partial file (`ASRock AMD BC-250_ISL_X5R r1.00.cad.txt`, 1,627,673 bytes) is an exact byte prefix of this file. The additional bytes complete `$DEVICES`, then provide `$SIGNALS` and `$ENDSIGNALS`. A final standalone `$END` marker is absent in the supplied complete export; `$ENDSIGNALS` is the last nonempty line. The parser treats that as a closed final section, not evidence of truncation.

The 9,617 `NODE` memberships match the 9,617 shape pins in total, and all map to declared components and shape pins. No duplicate node memberships or missing component/pin references were detected. This establishes **internal file consistency**, not PCB revision matching or electrical verification.

## Connector and controller net membership

The following tables reproduce **source net names** only. Pin positions, connector orientation, rail levels, pullups and load current are not validated.

### `J1000`

| GenCAD pad | Signal name |
|---|---|
| `1` | `+12VA` |
| `2` | `GND` |
| `3` | `+12VA` |
| `4` | `GND` |
| `5` | `+12VA` |
| `6` | `GND` |
| `7` | `GND` |
| `8` | `GND` |
| `9` | NC *(no-connect group, not a common electrical net)* |
| `10` | NC *(no-connect group, not a common electrical net)* |

### `J2000`

| GenCAD pad | Signal name |
|---|---|
| `1` | `LED_M_G` |
| `2` | `+12VA` |
| `3` | `+12VA` |
| `4` | `+12VA` |
| `5` | `LED_M_R` |
| `6` | `GND` |
| `7` | `GND` |
| `8` | `GND` |
| `9` | NC *(no-connect group, not a common electrical net)* |
| `10` | NC *(no-connect group, not a common electrical net)* |

### `J2001`

| GenCAD pad | Signal name |
|---|---|
| `1` | `+12VA` |
| `2` | `+12VA` |
| `3` | `+12VA` |
| `4` | `PWR_SW` |
| `5` | `GND` |
| `6` | `GND` |
| `7` | `GND` |
| `8` | `GND` |
| `9` | NC *(no-connect group, not a common electrical net)* |
| `10` | NC *(no-connect group, not a common electrical net)* |

### `J4003`

| GenCAD pad | Signal name |
|---|---|
| `1` | `GND` |
| `2` | `GND` |
| `3` | `CPUFANOUT_H` |
| `4` | `CPUFANIN_H` |
| `5` | `AUXFANOUT0_H` |
| `6` | `AUXFANIN0_H` |
| `7` | `AUXFANOUT1_H` |
| `8` | `AUXFANIN1_H` |
| `9` | `AUXFANOUT2_H` |
| `10` | `AUXFANIN2_H` |
| `11` | `SYSFANOUT_H` |
| `12` | `SYSFANIN_H` |
| `13` | `GND` |
| `14` | `FAN_CRTL#` |
| `15` | `GND` |

### `J4004`

| GenCAD pad | Signal name |
|---|---|
| `1` | `+3.3V_SB` |
| `2` | `GND` |
| `3` | `SB_RSPI_CS#` |
| `4` | `SB_SPI_CLK` |
| `5` | `SB_SPI_DI` |
| `6` | `SB_SPI_DO` |
| `8` | `PROGRAM#` |

### `CPU_FAN1`

| GenCAD pad | Signal name |
|---|---|
| `1` | `GND` |
| `2` | `+12V` |
| `3` | `CPUFANIN_H` |
| `4` | `CPUFANOUT_H` |
| `5` | NC *(no-connect group, not a common electrical net)* |

### `I2C_HEADER1`

| GenCAD pad | Signal name |
|---|---|
| `1` | `SMB0_DA_ISO` |
| `2` | `SMB0_CL_ISO` |
| `3` | `GND` |

### `BIOS_A1`

| GenCAD pad | Signal name |
|---|---|
| `1` | `SB_RSPI_CS#` |
| `2` | `SB_SPI_DI` |
| `3` | `BIOS_ROM_WP#` |
| `4` | `GND` |
| `5` | `SB_SPI_DO` |
| `6` | `SB_SPI_CLK` |
| `7` | `SB_SPI_HOLD#` |
| `8` | `+3.3V_SB` |

### `SIO1_R`

| GenCAD pad | Signal name |
|---|---|
| `1` | `SIO_SPI_CS#` |
| `2` | `SIO_SPI_DO` |
| `3` | `SIO_SPI_WP#` |
| `4` | `GND` |
| `5` | `SIO_SPI_DI` |
| `6` | `SIO_SPI_CLK` |
| `7` | `SIO_SPI_HOLD#` |
| `8` | `+3VSB_A` |

### `AUTO_PWRON1`

| GenCAD pad | Signal name |
|---|---|
| `1` | `+VDDCR_S5_PG` |
| `2` | `N24408739` |
| `3` | `N24409052` |

## High-impact observations

- The named `+12VA` net appears on J1000, J2000, and J2001 nodes. This is file-level common-net membership, **not** confirmation of compatible power-source wiring or current capacity.
- J2001 pad 4 is labelled `PWR_SW` in this GenCAD. Earlier community descriptions associate a similar position with power-good (`PGD`). Treat this as a revision/documentation disagreement; never short or energize that position without independent validation.
- J4003 contains `CPUFANOUT_H`, `CPUFANIN_H`, `AUXFAN...`, `SYSFAN...` and grounds. The source separately identifies J4004 with BIOS SPI nets.
- J4004 and `BIOS_A1` share `SB_RSPI_CS#`, `SB_SPI_CLK`, `SB_SPI_DI`, `SB_SPI_DO`, `+3.3V_SB` and `GND`; J4004 also has a `PROGRAM#` label. That label is **not** an authorization or instruction for in-circuit SPI programming.
- `SIO1_R` has a separate set of `SIO_SPI_*` nets, supporting distinct SPI-flash interfaces at the boardview level. The exact firmware behavior and device population remain to be verified.
- `I2C_HEADER1` shows `SMB0_DA_ISO`, `SMB0_CL_ISO`, and `GND`. The exact bus voltage and safe electrical access remain unknown.
- The `NC` signal label groups 576 otherwise unconnected pins. They must **not** be treated as electrically shorted to one another when constructing the graph.

## Largest named groups

| Source label | Node memberships |
|---|---:|
| `GND` | 2,980 |
| `+VMEMIO` | 714 |
| `NC` | 576 |
| `APU_VDDCR_GFX_RUN` | 323 |
| `APU_VDDCR_CORE_RUN` | 145 |
| `+3.3V_RUN` | 138 |
| `+3.3V_SB` | 120 |
| `+VMEMP` | 110 |
| `+1.1V_PCH` | 74 |
| `+5V` | 63 |
| `L+12V` | 60 |
| `+VDDCR_SOC` | 59 |

## What this does and does not unlock

**Now possible:** typed component-to-pin-to-net search; identifying candidate signal neighborhoods for flash, fan, I²C, LPC/debug and supply domains; detecting upstream pinout disagreements; and building a source-provenance-aware simulation graph.

**Still missing:** component electrical characteristics, voltage/current/clock/rail timing, control logic and state transitions, firmware semantics, board revision crosscheck, real sensor/oscilloscope measurements, and proof that any connector is safe to use.

**Simulation rule:** model each net by name and confidence; do not use the `NC` label as a physical edge; do not auto-generate power-on operations from connectivity; gate invasive tests on physical verification and separately authorized safety policy.

## Source management

The uploaded full GenCAD is archived privately in the **BC250 Research** Library. This report and a compact derived inspection JSON may be committed in the project repository. Do not vendor or redistribute the third-party CAD until the rights and matching PCB revision are assessed.

## Next engineering actions

1. Cross-check GenCAD pin labels with first-hand board revision and manufacturer/community pinouts, documenting discrepancies.
2. Provide a read-only CLI `--component`/`--net` query and unit tests covering missing nodes, duplicate pin membership, and `NC` handling.
3. Define an evidence-graded component/net graph format; preserve boardview-specific hashes and unverified electrical properties.
4. Start a synthetic board controller model; do not infer voltage, timing or real fan-stop behavior from the netlist.
5. Only after attended commissioning, compare verified read-only observations to the graph and mark discrepancies.