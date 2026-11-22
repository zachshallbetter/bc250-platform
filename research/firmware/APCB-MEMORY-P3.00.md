# BC-250 BIOS P3.00: APCB decode and GDDR6 memory-configuration model

**Status:** decoded offline from the two P3.00 image files in [BIOS-P3.00.md](BIOS-P3.00.md#sources) with [`tools/apcb_decode.py`](../../tools/apcb_decode.py) (decoder 0.1). Ticket: [CAP-022](https://github.com/zachshallbetter/bc250-platform/issues/117). Nothing was executed, emulated or written to any image or board, and no memory training was run or observed. The model is [`memory-config.json`](memory-config.json) ([schema](../../schemas/memory-config.schema.json)).

## Method

- **Location.** The APCB is located through the BIOS directory: type `0x60` at `0xAB1000`, size `0x2000` ([CAP-017 inventory](PSP-DIRECTORY-P3.00.md)).
- **Format.** The layout follows [oxidecomputer/amd-apcb](https://github.com/oxidecomputer/amd-apcb/tree/1ec66d607de2437813cdd9ffa91719a4b163b3cf) at `1ec66d6`:
  - `V2_HEADER` (`src/ondisk.rs` line 313), `GROUP_HEADER` (line 1216) and `ENTRY_HEADER` (line 1628);
  - the parameter-list format `ParameterAttributes` (line 1726): u32 words of time point, 13-bit token and size − 1, ending in token `0x1FFF` and followed by the packed values;
  - the checksum rule, under which all bytes sum to zero (`src/apcb.rs` line 1149).
- **Names.** Group, entry and token names come from the same crate and are stored as `source_name`. Its token names (`src/naples.rs`) were written for Naples-era platforms.
- **Unrecognized entries.** An entry id the source does not name is decoded as a parameter list only when that reading is exact (`format_basis: structure_only`): the terminator is present, every value fits inside the entry, and at most 3 bytes are left over. Anything else is recorded as UNKNOWN with a reason.

Reproduce (writes into the git-ignored `firmware-dumps/`, since the output contains configuration values copied from the image):

```bash
python3 tools/apcb_decode.py firmware-dumps/roms/BC250_3.00.ROM --output firmware-dumps/apcb/stock-p3.00-apcb.json
```

```bash
BC250_FIRMWARE_DUMPS=firmware-dumps python3 -m unittest tests.test_apcb_memory
```

The second command also runs `test_model_matches_private_decode`, which re-decodes both ROMs and checks every published value, offset and hash in the model against them. Without the variable that test is skipped, which is how CI runs it.

## Layout

The header is version `0x20`, `0x20` bytes long, APCB size `0xB64` (2,916 bytes), unique instance `0x220E`, and the checksum is valid. The stock and CHIPSETMENU APCBs are byte-identical (SHA-256 `42e37b5ad8dd18ca…`, full value in `images`). There is no `TOKN` (`0x3000`) token group: every configuration value sits in parameter lists. The group walk ends exactly at `0xB64` and matches the six groups PR #96 reports (registry id `apcb-primary`).

| Group | Entry | APCB offset | Bytes | Format | Parameters | Published |
|---|---|---|---|---|---|---|
| `UNKN` `0x0b07` | `0xffff` (no name) | `0x030` | 108 | UNKNOWN (context type 3) | 0 | header and hash only |
| `PSPG` `0x1701` | `0x02` Parameters | `0x0ac` | 40 | parameters | 2 | values |
| `PSPG` `0x1701` | `0x60` BoardIdGettingMethod | `0x0d4` | 32 | UNKNOWN (struct not decoded) | 0 | header and hash only |
| `DFG` `0x1703` | `0x05` DefaultParameters, `0x06` Parameters | `0x104`, `0x140` | 60 each | parameters | 7 each | values |
| `MEMG` `0x1704` | `0x07` DefaultParameters, `0x08` Parameters | `0x18c`, `0x238` | 172 each | parameters | 26 each | values |
| `MEMG` `0x1704` | `0x31` DimmInfoSmbus, `0x50` ConsoleOutControl, `0x52` ErrorOutControl, `0x53` ExtVoltageControl | `0x2e4`–`0x3b4` | 48, 36, 124, 48 | UNKNOWN (structs not decoded) | 0 | header and hash only |
| `FCHG` `0x1706` | `0x0b` DefaultParameters, `0x0c` Parameters | `0x3f4`, `0x414` | 32 each | parameters | 2 each | values |
| `CBSG` `0x1707` | `0x0d` DefaultParameters | `0x444` | 56 | parameters | 5 | values |
| `CBSG` `0x1707` | `0x0f` (no name) | `0x47c` | 1,768 | parameters (structure only) | 233 | token, size, offset; **values withheld** |

In the DF, MEM and FCH groups the Default and current lists hold identical values. All 310 parameters use time point 1.

CBS entry `0x0f` holds 233 parameters (193 four-byte, 36 one-byte, 4 two-byte; tokens up to `0x160`), which make up most of the APCB. Its values stay in the private decode so that the public model does not reproduce the block.

### Memory parameters (`MEMG` `0x08`)

| Token | Source name | Bytes | Value | Image offset | Name fit |
|---|---|---|---|---|---|
| `0x0701` | MemBottomIo | 2 | `0x80` | `0xab12b4` | unchecked |
| `0x0702` | MemHoleRemapping | 2 | `0xffff` | `0xab12b6` | unchecked |
| `0x0703` | MemLimitToBelow1TiB | 2 | `0x3` | `0xab12b8` | unchecked |
| `0x0704` | MemUserTimingMode | 1 | `0x0` | `0xab12ba` | unchecked |
| `0x0705` | MemClockValue | 1 | `0x0` | `0xab12bb` | unchecked |
| `0x0706`–`0x0709` | ChipSelect/Channel interleaving, EccFeature, PowerDown | 1 each | `0x1` each | `0xab12bc`– | unchecked |
| `0x070a` | MemEnableParity | 4 | `0x0` | `0xab12c0` | unchecked |
| `0x070b` | MemEnableBankSwizzle | 4 | **`0x6d6` (1750)** | `0xab12c4` | **conflicts** |
| `0x070c` | MemEnableClearing | 1 | `0x0` | `0xab12c8` | unchecked |
| `0x070d` | MemUmaMode | 1 | `0x1` | `0xab12c9` | unchecked |
| `0x070e` | MemUmaSize | 1 | `0x0` | `0xab12ca` | unchecked |
| `0x070f` | MemRestoreControl | 1 | `0x1` | `0xab12cb` | unchecked |
| `0x0710` | MemSaveMemContextControl | 1 | `0x0` | `0xab12cc` | unchecked |
| `0x0711` | MemIsCapsuleMode | 1 | `0x1` | `0xab12cd` | unchecked |
| `0x0712` | MemForceTraining | 4 | **`0x2000` (8192)** | `0xab12ce` | **conflicts** |
| `0x0713`–`0x0715` | DimmTypeMixedConfig, EnableAmp, DramDoubleRefreshRate | 1 each | `0x0`, `0x1`, `0x1` | `0xab12d2`– | unchecked |
| `0x0716` | MemPmuTrainingMode | 4 | `0xfff100` | `0xab12d5` | unchecked |
| `0x0717` | MemEccRedirection | 4 | **`0x6d6` (1750)** | `0xab12d9` | **conflicts** |
| `0x0718`–`0x071a` | ScrubDramRate, ScrubL2Rate, ScrubL3Rate | 4, 1, 1 | `0x0`, `0x2`, `0x1` | `0xab12dd`– | unchecked |

The DF list holds `DfGmiEncrypt` 3, `DfXgmiEncrypt` `0x80`, `DfSaveRestoreMemEncrypt` 7, `DfSysStorageAtTopOfMem` 7, `DfProbeFilter` 3, `DfBottomIo` `0x10000000` and `DfMemInterleavingSize` `0xffff`. The FCH list holds console-out enable 0 and serial port 0. The PSP list has two tokens with no source name: `0x0001` = `0x42435041` (the bytes `APCB`) and `0x0002` = `0x21112600`. The second equals the `21.11.26.0` header version of the five ABL entries in CAP-017; that they are related is a hypothesis.

## Findings

- **Memory clock 1750.** Tokens `0x070b` and `0x0717` both hold 1750, in both MEM lists. This matches two community claims:
  - MTSistemi says the stock memory clock corresponds to 1750 MHz and that the APCB block at `0xAB1000` is what applies (`bc250-bios-compare@82d9a62`, `cards/en.json` line 11).
  - SkillFishOS's `skillfish-memcfg` reports `ClockSpeed 1750`, matched against `dmidecode -t 17` on their board (`@fafa656`, lines 22–24).

  Which of the two tokens the firmware uses is not determined. The unit (MHz) is the community's.
- **UMA size 8192.** Token `0x0712` holds 8192. That is the stock 8 GB UMA split according to elektricM (`amd-bc250-docs@954b706`, `docs/bios/vram.md` line 13) and SkillFishOS. That the token *is* the UMA size rests only on the matching value.
- **Naples names do not carry over.** Oxide names `0x070b`, `0x0712` and `0x0717` MemEnableBankSwizzle, MemForceTraining and MemEccRedirection, which are switches, but they hold a clock and a size. The model keeps every name as a source name, marks these three `name_fit: conflicts`, and asserts no meaning from any name.
- **No saved training output.** BIOS type `0x63` is erased in both images. Coreboot (`962344e`, `Documentation/soc/amd/psp_integration.md` lines 356–359) describes it as the APOB NV copy that host firmware writes and the ABLs replay on S3 and some S5 boots. PR #96 labels it the APCB backup; coreboot puts the APCB backup at type `0x68`, which these images do not have (disagreement `bios-0x63-role`).
- **Runtime override is a different block.** The community UMA tools write an extended-CMOS request block (ports `0x72`/`0x73`, `0x90`–`0xAB`), not the flash APCB (elektricM `vram.md` lines 51–52; `skillfish-memcfg` lines 53–72). That block names the GDDR6 timings `tCL`, `tRAS`, `tRCDRD`, `tRCDWR`, `tRCAb`, `tRCPb`, `tRPAb`, `tRPPb`, `tRRDS`, `tRRDL`, `tRTP`, `tFAW`, `tREF`, `RFCPb` and `tRFC`. MTSistemi's own cards say the tool works on the flash APCB; its source says otherwise (disagreement `memcfg-target`).
- **Timings: UNKNOWN.** No published APCB parameter is identified as a GDDR6 timing, and CBS entry `0x0f` is not mapped to names. Every timing field in the model is UNKNOWN with the community field name as its only claim.

## Consumers

| Parameter | Consumer status | Basis |
|---|---|---|
| `0x070b`, `0x0717` (1750) | `source_claimed`: setup question *Memory Clock Speed* (AmdSetup offset 790) | MTSistemi card. CAP-018 found no code path from that question to the APCB |
| `0x0712` (8192) | `hypothesis`: *UMA Frame buffer Size* (AmdSetup offset 607) | Value match only |
| Other MEM and DF parameters | UNKNOWN; candidate: PSP ABL entries `0x30`–`0x34` | Coreboot lines 201–205: ABLs initialize the memory interface before x86 reset release. No reader was traced |
| CBS `0x0d`, `0x0f`, FCH, PSP | UNKNOWN | Candidates by module name only: `CbsSetupDxe`, `CbsBaseDxe`, `AmiApcbLibInterface`, `AmdApcbObrDxe`/`Smm` |

Negative results:
- Neither the MEM `0x07` nor the CBS `0x0f` attribute list appears verbatim in any decompressed module.
- No module contains a table of the CBS or MEM attribute words.
- So no host-side producer or consumer table was found by these searches. The ABLs are compressed PSP binaries and were not examined.

## Memory-configuration model

[`memory-config.json`](memory-config.json) holds:
- `images`: both P3.00 images with their APCB hash and checksum;
- `apcb_layout`: every group and entry, with its hash, format and status;
- `parameters`: the 77 published parameters, each with a decoded claim, its source name, a `name_fit` judgement and a consumer record;
- `cbs_parameter_lists`: CBS `0x0f`'s token, size and offset for each parameter, with values withheld;
- `memory`: 33 topology, configuration and training fields;
- `disagreements`: the four conflicts above.

Grades follow [SMU-MODEL.md](SMU-MODEL.md), with `decoded` added for values this project read from the image:

| Grade | Meaning | Allowed source kind |
|---|---|---|
| `decoded` | Read from the image by `tools/apcb_decode.py` at the cited offset: bytes and layout, not meaning | `project_tool` |
| `documented` | Stated in pinned public code or documentation, or in this project's pinned record | `public_code`, `public_documentation`, `project_record` |
| `source_claimed` | Reported by an external author, including one-board observations | `community_*`, `project_record` (PR #96) |
| `hypothesis` | Inferred by this model | `this-model` only |

The current model has 88 `decoded`, 145 `documented`, 29 `source_claimed` and 40 `hypothesis` claims. Fields known only by hypothesis are labelled so in their claims: total capacity 16 GiB and bus width 256 bit (from eight x32, 16 Gbit devices in the CAD). Data rate, channel organization, all 15 timings and the training outcome are UNKNOWN. `training_outcome_observed` is fixed `false` by the schema.

## How the synthetic memory_training event would cite this model (not implemented)

`apps/bc250-cloud/python/server.py` currently emits a fictional `GDDR6 training_fixture_completed` at tick 4 and offers a `memory_training_failure` scenario. [PSP-BOOT-CHAIN.md](PSP-BOOT-CHAIN.md#how-the-synthetic-boot-model-would-cite-this-graph-not-implemented) already places that event at stage `abl-silicon-init`. A follow-up change, not made here, would:

1. At startup, load `research/firmware/memory-config.json`, validate it against `schemas/memory-config.schema.json`, and refuse to start if validation fails or `training_outcome_observed` is not `false`.
2. Replace `training_fixture_completed` with `{"tick": n, "component": "GDDR6", "event": "memory_config_cited", "stage": "abl-silicon-init", "config": {"clock": {"value": 1750, "units": "MHz", "grades": ["decoded", "source_claimed", "hypothesis"]}, "uma_size": {...}, "device_count": {...}}, "unknown": ["memory.data_rate", "memory.channel_organization", "memory.timing.*", "memory.training.outcome"], "outcome": "not_modeled"}`. Each cited field carries its model id and the grades of its claims, so a client can show "decoded value, community-claimed meaning".
3. Never emit a `*_completed`, `trained`, `passed` or similar success word for training. `outcome` stays `not_modeled`. The `memory_training_failure` scenario stays a labelled synthetic fault injected at `abl-silicon-init`, with `"synthetic": true` and no reference to a decoded value as its cause.
4. Add `"memory_config_model": {"path": "research/firmware/memory-config.json", "sha256": "<file hash>", "issue": "CAP-022"}` to the response's `source_reference`, and the limitation "Memory configuration is decoded from the P3.00 image and source-qualified; no training was observed on a board."
5. A test would assert that no response field reads as a training outcome and that every cited value equals the model's.

This PR changes no workbench behavior and does not edit `server.py`.

## Not done

- APCB struct entries (BoardIdGettingMethod, DimmInfoSmbus, ConsoleOutControl, ErrorOutControl, ExtVoltageControl) and the `UNKN` group: hashed, not decoded.
- No reader of any APCB parameter was traced. The ABLs (PSP `0x30`–`0x34`) are compressed and signed and were not decompressed or examined.
- No second parser was run: Oxide's crate was not built. The cross-checks are its pinned source, coreboot's pinned documentation, PR #96's independent group walk, and value matches with the community sources.
- P2.00 and P5.00 are not available (as in CAP-017).

## Limits

- Derived from image files; not evidence that either image is installed on any board.
- Decoded values establish bytes and layout only. Meanings come from sources written for other platforms or from community claims.
- No memory training, timing or clock was observed. Any change to memory configuration needs board evidence under a separate L3 ticket.
