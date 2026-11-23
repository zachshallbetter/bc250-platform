# BC-250 BIOS P3.00: APCB decode and GDDR6 memory-configuration model

**Status:** decoded offline from the two P3.00 image files in [BIOS-P3.00.md](BIOS-P3.00.md#sources) with [`tools/apcb_decode.py`](../../tools/apcb_decode.py) (decoder 0.2). Setup-question links come from a static trace of host code with [`tools/apcb_consumers.py`](../../tools/apcb_consumers.py) (tracer 0.1). Reader sites come from a static search of the PSP ABLs, inflated in memory only, with [`tools/abl_readers.py`](../../tools/abl_readers.py) (searcher 0.1). Ticket: [CAP-022](https://github.com/zachshallbetter/bc250-platform/issues/117). Nothing was executed, emulated or written to any image or board, and no memory training was run or observed. The model is [`memory-config.json`](memory-config.json) ([schema](../../schemas/memory-config.schema.json)).

## Method

- **Location.** The APCB is located through the BIOS directory: type `0x60` at `0xAB1000`, size `0x2000` ([CAP-017 inventory](PSP-DIRECTORY-P3.00.md)).
- **Format.** The layout follows [oxidecomputer/amd-apcb](https://github.com/oxidecomputer/amd-apcb/tree/1ec66d607de2437813cdd9ffa91719a4b163b3cf) at `1ec66d6`:
  - `V2_HEADER` (`src/ondisk.rs` line 313), `GROUP_HEADER` (line 1216) and `ENTRY_HEADER` (line 1628);
  - the parameter-list format `ParameterAttributes` (line 1726): u32 words of time point, 13-bit token and size − 1, ending in token `0x1FFF` and followed by the packed values;
  - the checksum rule, under which all bytes sum to zero (`src/apcb.rs` line 1149).
- **Names.** Group, entry and token names come from the same crate and are stored as `source_name`. Its token names (`src/naples.rs`) were written for Naples-era platforms.
- **Fixed-layout entries.** Five struct entries are checked against the struct of the same name in `src/ondisk.rs`, and decoded only when the payload fits it exactly. Otherwise the reason is recorded.
- **Unrecognized entries.** An entry id the source does not name is decoded as a parameter list only when that reading is exact (`format_basis: structure_only`): the terminator is present, every value fits inside the entry, and at most 3 bytes are left over. Anything else is recorded as UNKNOWN with a reason.

Reproduce (writes into the git-ignored `firmware-dumps/`, since the output contains configuration values copied from the image):

```bash
python3 tools/apcb_decode.py firmware-dumps/roms/BC250_3.00.ROM --output firmware-dumps/apcb/stock-p3.00-apcb.json
```

```bash
python3 tools/apcb_consumers.py firmware-dumps/roms/BC250_3.00.ROM --output firmware-dumps/apcb/stock-p3.00-consumers.json
```

```bash
BC250_FIRMWARE_DUMPS=firmware-dumps python3 -m unittest tests.test_apcb_memory
```

The last command also runs `test_model_matches_private_decode`. It re-decodes and re-traces both ROMs and checks every published value, offset, hash and setup link in the model against them. Without the variable that test is skipped, which is how CI runs it.

## Layout

The header is version `0x20`, `0x20` bytes long, APCB size `0xB64` (2,916 bytes), unique instance `0x220E`, and the checksum is valid. The stock and CHIPSETMENU APCBs are byte-identical (SHA-256 `42e37b5ad8dd18ca…`, full value in `images`). There is no `TOKN` (`0x3000`) token group: every configuration value sits in parameter lists. The group walk ends exactly at `0xB64` and matches the six groups PR #96 reports (registry id `apcb-primary`).

| Group | Entry | APCB offset | Bytes | Format | Parameters | Published |
|---|---|---|---|---|---|---|
| `UNKN` `0x0b07` | `0xffff` (no name) | `0x030` | 108 | UNKNOWN: group id and context type 3 are not defined by the source | 0 | header and hash only |
| `PSPG` `0x1701` | `0x02` Parameters | `0x0ac` | 40 | parameters | 2 | values |
| `PSPG` `0x1701` | `0x60` BoardIdGettingMethod | `0x0d4` | 32 | UNKNOWN: access method 1 (SMBus in the source), but the 16-byte payload does not fit the source's 13-byte SMBus layout | 0 | header and hash only |
| `DFG` `0x1703` | `0x05` DefaultParameters, `0x06` Parameters | `0x104`, `0x140` | 60 each | parameters | 7 each | values |
| `MEMG` `0x1704` | `0x07` DefaultParameters, `0x08` Parameters | `0x18c`, `0x238` | 172 each | parameters | 26 each | values |
| `MEMG` `0x1704` | `0x31` DimmInfoSmbus | `0x2e4` | 48 | struct, 4 × `DimmInfoSmbusElement` (line 2105) | — | fields |
| `MEMG` `0x1704` | `0x50` ConsoleOutControl | `0x314` | 36 | struct, `NaplesConsoleOutControl` (lines 2410–2466, chosen by the source's byte-4 rule) | — | fields |
| `MEMG` `0x1704` | `0x52` ErrorOutControl | `0x338` | 124 | UNKNOWN: 108-byte payload; the source defines 112- and 116-byte layouts only (lines 4740–4741) | 0 | header and hash only |
| `MEMG` `0x1704` | `0x53` ExtVoltageControl | `0x3b4` | 48 | struct, `ExtVoltageControl` (line 2553) | — | fields |
| `FCHG` `0x1706` | `0x0b` DefaultParameters, `0x0c` Parameters | `0x3f4`, `0x414` | 32 each | parameters | 2 each | values |
| `CBSG` `0x1707` | `0x0d` DefaultParameters | `0x444` | 56 | parameters | 5 | values |
| `CBSG` `0x1707` | `0x0f` (parameter type `0xF` in the host library) | `0x47c` | 1,768 | parameters (structure only) | 233 | token, size, offset, setup link; **values withheld** |

In the DF, MEM and FCH groups the Default and current lists hold identical values. All 310 parameters use time point 1.

Decoded struct fields:
- **ExtVoltageControl:** enabled 1, input port `0x84`, output port `0x80`, both 4 bytes wide and of type 6 (FCH in the source).
- **ConsoleOutControl:** ABL console port `0x80`, with memory-flow and set-register logging on, console logging off and breakpoints off.
- **DimmInfoSmbus:** four elements, all marked slot-present, on channels 0–1 and DIMMs 0–1 at SMBus addresses `0xA0`/`0xA4`/`0xA2`/`0xA6`. This reads as a socketed-memory template on a board whose GDDR6 is soldered. Whether the ABL uses it is unknown.

The ErrorOutControl payload contains a recognizable beep-code table (error types `0x3fff`…`0xffff`, peak map `0x5555`), but no source layout fits its size, so no fields are asserted.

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
- **Timings are setup questions, left on Auto.** CBS type `0xD` carries the GDDR6 timing questions, under the same names the community block uses:
  - Tcl, Tras, Trcdrd, Trcdwr, TrpAb, TrpPb, TrcAb, TrcPb, TrrdL, TrrdS, Trtp and TFaw are tokens `0x08`–`0x13`, written only when not Auto.
  - Tref, TrfcPb and Trfc are tokens `0x15`, `0x17` and `0x19`. They are always written, but their *Control* questions (tokens `0x14`, `0x16`, `0x18`) are written only when not Auto.

  In the image every timing and control question equals its Auto value, so firmware chooses the timings. The timing *values* stay UNKNOWN.

## Writers and setup links

The APCB library driver AmdApcbObrDxe installs a protocol (GUID `7189e04e-6284-4953-a543-a31f89a1a7bf`, BootServices `+0x80`). Only CbsSetupDxe locates it (`+0x140`). CbsSetupDxe calls interface member `+0x10` twice, with r9b = 0 and r9b = 1. The member computes entry type `0x0D + 2 × flag` for group `0x1707`, so flag 0 writes CBS type `0xD` and flag 1 writes type `0xF`. Before each call CbsSetupDxe runs two builders:
- an **attribute builder**, which emits one attribute word per setting. A word is either always emitted or gated by a compare of the AmdSetup byte against its Auto value.
- a **value builder**, which copies the same AmdSetup fields in the same order.

| Writer | Tokens | Always | Only when not Auto | Image check |
|---|---|---|---|---|
| CBS type `0xD` (flag 0) | 30 | 5: the image's CBS `0x0d` list, same tokens and sizes | 25, none present in the image | 5 of 5 values equal AmdSetup at their offsets |
| CBS type `0xF` (flag 1) | 338 | 233: the image's CBS `0x0f` list, same order and sizes | 105, none present in the image | 233 of 233 values equal AmdSetup at their offsets |

Every token resolves to a CBS setup question in the AmdSetup varstore. Every gated word is gated on the same offset its value is copied from. Of the 130 gated settings, 127 store their Auto value in the image; the Auto value of the other 3 (type `0xF` tokens `0x23`, `0x24`, `0x65`) is a register the tracer does not resolve.

The library's parameter-type switch maps types 1–2 to PSP, 3–4 to CCX, 5–6 to DF (first token `0x301`, last defined `0x309`), 7–8 to MEM (`0x701`–`0x71c`), 9–A to GNB, B–C to FCH (`0x1c01`–`0x1c03`), and `0xD` and `0xF` to CBS (last tokens `0x1f` and `0x162`). It rejects type `0xE`. Every token in the image falls inside its type's range.

| Parameters | Consumer status | Basis |
|---|---|---|
| CBS `0x0d` (5) | `code_found`: NumEncryptedGuests (AmdSetup 9), SEV-ES ASID Space Limit (13), Tref (804), TrfcPb (807), Trfc (810) | Written always by the type-`0xD` builder; values equal AmdSetup |
| CBS `0x0f` (233, values withheld) | `code_found`: one CBS question per token (`cbs_parameter_lists`) | Written always by the type-`0xF` builder; values equal AmdSetup |
| MEM `0x070b`, `0x0717` (1750) | `inferred`: *Memory Clock Speed* (AmdSetup 790) | Code-found: that question writes CBS `0xD` token `0x07` when not Auto, and the image stores Auto (255). That the ABL lets it override these MEM tokens is inferred |
| MEM `0x0712` (8192) | `inferred`: *UMA Frame buffer Size* (AmdSetup 607) | Code-found: it writes CBS `0xD` token `0x06` when not Auto, and the image stores Auto (`0xFFFFFFFF`). The link to `0x0712` is by value only |
| Other MEM (46), DF (14), FCH (4), PSP (2) | UNKNOWN on the writer side, with a recorded reason | No host writer: CbsSetupDxe, the only protocol caller, writes CBS types only. Their readers are in the ABLs (next section) |

Earlier negative results still hold: neither the MEM `0x07` nor the CBS `0x0f` attribute list appears verbatim in any module, and no module holds a table of their attribute words. The CBS lists are assembled by code, not copied from a table.

CAP-018 left the *Memory Clock Speed* APCB update path "not traced". This trace supplies that path (CBS `0xD` token `0x07`), so the two agree.

## Readers in the ABLs

The five ABL entries (PSP types `0x30`–`0x34`) carry header version `21.11.26.0`. All five are signed (SHA256, key id `663ca522…`), none is encrypted, and all are zlib-compressed. Each was inflated in memory, bounded by its header's uncompressed size, and every result matched that size. Only sizes and hashes of the plaintext are recorded; no ABL byte is stored or published. No decryption or key recovery was needed or attempted.

| ABL | Plaintext | APCB getter | Getter evidence | Token sites |
|---|---|---|---|---|
| ABL0 (`0x30`) | 3,856 bytes | none | — | 0: a small loader stub that logs "APCB fail to load!" |
| ABL1 (`0x31`) | 94,608 | `0x47c0`, 24 calls | callee `0x495c` holds `0x1701`–`0x1707` and `0x1fff`; the getter holds `0x1ffe` | 26 |
| ABL2 (`0x32`) | 30,336 | `0x1d60`, 1 call | callee `0x1efc`, same immediates | 2 |
| ABL3 (`0x33`) | 85,200 | `0x4d70`, 12 calls | callee `0x4f0c`, same immediates | 13 |
| ABL4 (`0x34`) | 88,000 | `0x767c`, 2 calls | callee `0x7818`, same immediates | 3 |

The plaintext is Thumb-2 code with APCB log strings: "Get config parameter: token %04x, timepoint %04x", "APCB Config parameter %04x mapped to CBS token %04x", "[MEM_CONF] Override Apcb.UmaSize". `tools/abl_readers.py` finds every `movw r0, #token` (or `movs r0, #token` below `0x100`) followed within 24 bytes by a `bl`. Under the ARM calling convention `r0` is the first argument.
- **Getter:** the most frequent `bl` target among the `movw` sites, accepted only if it or a function it calls holds all APCB group ids and the `0x1FFF` terminator as immediates. That makes it the ABL-side counterpart of the host library's switch.
- **Grading:** a site is `code_found` when every instruction between the load and the call is recognized and none writes `r0`. Otherwise it is `inferred`, and always `inferred` for tokens below `0x100`, which collide with CBS numbers.

| Parameters | Reader status | Where |
|---|---|---|
| MEM `0x0701`–`0x0703`, `0x0706`–`0x0719` (23 tokens, 46 parameters) | `code_found` | ABL1, plus ABL3 for `0x0711`, `0x0712`, `0x0715`, `0x0716` |
| DF `0x0301`–`0x0306`, `0x0308` (7 tokens, 14 parameters) | `code_found` | ABL3, plus ABL4 for `0x0301` |
| FCH `0x1c02` (2 parameters) | `code_found` | ABL1, ABL2, ABL3, ABL4 |
| PSP `0x0001`, `0x0002` | `inferred` | small immediates only |
| MEM `0x0704` (MemUserTimingMode), `0x0705` (MemClockValue), `0x071a` (MemScrubL3Rate); FCH `0x1c01` | UNKNOWN | No immediate load before a getter call in any ABL. They may be read through a table, a computed token or another getter |
| CBS `0x0d` (5) | UNKNOWN (reader side) | Not searched: CBS numbers overlap PSP tokens. The ABLs' config-to-CBS mapping table was not decoded |

So the memory-clock tokens `0x070b`/`0x0717` (1750) and the UMA-size token `0x0712` (8192) are requested by ABL1 (and ABL3 for `0x0712`). What each ABL does with a value is not examined.

## Memory-configuration model

[`memory-config.json`](memory-config.json) holds:
- `images`: both P3.00 images with their APCB hash and checksum;
- `apcb_layout`: every group and entry, with its hash, format and status;
- `parameters`: the 77 published parameters, each with a decoded claim, its source name, a `name_fit` judgement and a consumer record;
- `cbs_parameter_lists`: CBS `0x0f`'s token, size, offset and setup question for each parameter, with values withheld;
- `apcb_writers`: the two CbsSetupDxe writers, with token counts and image checks;
- `setup_only_tokens`: the 130 tokens written only when a setting is not Auto, each with its question, Auto value and whether the image stores Auto;
- `abl_inventory`: the five ABLs with header, signing, encryption, body status, plaintext size and hash, getter and site count;
- each parameter's `reader`: `code_found`, `inferred` or UNKNOWN (with a reason), and its ABL sites as offsets in the plaintext;
- `memory`: 33 topology, configuration and training fields;
- `disagreements`: the four conflicts above, plus `cbs-0x0f-0x07-value` from the cross-version comparison ([BIOS-VERSIONS.md](BIOS-VERSIONS.md)).

Grades follow [SMU-MODEL.md](SMU-MODEL.md), with `decoded` added for values read from the image and `code_found` for writer paths found in host code:

| Grade | Meaning | Allowed source kind |
|---|---|---|
| `decoded` | Read from the image by `tools/apcb_decode.py` at the cited offset: bytes and layout, not meaning | `project_tool` |
| `code_found` | Found in firmware code by `tools/apcb_consumers.py` (which setting writes which token) or `tools/abl_readers.py` (which ABL requests which token) at the cited offset, not what is done with the value | `project_tool` |
| `documented` | Stated in pinned public code or documentation, or in this project's pinned record | `public_code`, `public_documentation`, `project_record` |
| `source_claimed` | Reported by an external author, including one-board observations | `community_*`, `project_record` (PR #96) |
| `hypothesis` | Inferred by this model | `this-model` only |

Consumer records use `code_found`, `inferred` (linked by value, name or an indirect path) or UNKNOWN; an UNKNOWN consumer must state its reason. The current model has 94 `decoded`, 106 `code_found`, 146 `documented`, 29 `source_claimed` and 41 `hypothesis` claims. Fields known only by hypothesis are labelled so in their claims: total capacity 16 GiB and bus width 256 bit (from eight x32, 16 Gbit devices in the CAD). Data rate, channel organization, all 15 timings and the training outcome are UNKNOWN. `training_outcome_observed` is fixed `false` by the schema.

## How the synthetic memory_training event would cite this model (not implemented)

`apps/bc250-cloud/python/server.py` currently emits a fictional `GDDR6 training_fixture_completed` at tick 4 and offers a `memory_training_failure` scenario. [PSP-BOOT-CHAIN.md](PSP-BOOT-CHAIN.md#how-the-synthetic-boot-model-would-cite-this-graph-not-implemented) already places that event at stage `abl-silicon-init`. A follow-up change, not made here, would:

1. At startup, load `research/firmware/memory-config.json`, validate it against `schemas/memory-config.schema.json`, and refuse to start if validation fails or `training_outcome_observed` is not `false`.
2. Replace `training_fixture_completed` with `{"tick": n, "component": "GDDR6", "event": "memory_config_cited", "stage": "abl-silicon-init", "config": {"clock": {"value": 1750, "units": "MHz", "grades": ["decoded", "source_claimed", "hypothesis"]}, "uma_size": {...}, "device_count": {...}}, "unknown": ["memory.data_rate", "memory.channel_organization", "memory.timing.*", "memory.training.outcome"], "outcome": "not_modeled"}`. Each cited field carries its model id and the grades of its claims, so a client can show "decoded value, community-claimed meaning".
3. Never emit a `*_completed`, `trained`, `passed` or similar success word for training. `outcome` stays `not_modeled`. The `memory_training_failure` scenario stays a labelled synthetic fault injected at `abl-silicon-init`, with `"synthetic": true` and no reference to a decoded value as its cause.
4. Add `"memory_config_model": {"path": "research/firmware/memory-config.json", "sha256": "<file hash>", "issue": "CAP-022"}` to the response's `source_reference`, and the limitation "Memory configuration is decoded from the P3.00 image and source-qualified; no training was observed on a board."
5. A test would assert that no response field reads as a training outcome and that every cited value equals the model's.

This PR changes no workbench behavior and does not edit `server.py`.

## Not done

- ErrorOutControl, BoardIdGettingMethod and the `UNKN` group are not decoded; the reasons are recorded above.
- Reader sites show which ABL requests a token, not how the value is used. No ABL control flow beyond the load-and-call pattern was decoded.
- Four non-CBS tokens (`0x0704`, `0x0705`, `0x071a`, `0x1c01`) have no reader site, the two PSP tokens only weak ones, and CBS readers were not searched.
- No second parser was run: Oxide's crate was not built. The cross-checks are its pinned source, coreboot's pinned documentation, PR #96's independent group walk, and value matches with the community sources.
- P2.00 and P5.00 are compared in [BIOS-VERSIONS.md](BIOS-VERSIONS.md). Their MEM, DF and FCH lists, struct fields and reader sites match P3.00. Their CBS lists are a 2 + 2 build-time set (UMA Mode = UMA_SPECIFIED, UMA Frame buffer Size = 8G, DRAM Timing User Controls = Manual, and token `0xF:0x07` = 255) instead of P3.00's setup-written 5 + 233 tokens. This model's values remain P3.00's.

## Limits

- Derived from image files; not evidence that either image is installed on any board.
- Decoded values establish bytes and layout only. Meanings come from sources written for other platforms or from community claims.
- No memory training, timing or clock was observed. Any change to memory configuration needs board evidence under a separate L3 ticket.
