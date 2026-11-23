# BC-250 BIOS P2.00, P3.00 and P5.00: cross-version comparison

**Status:** offline comparison of three stock images, using the extractor tools at this commit: [`bios_profile.py`](../../tools/bios_profile.py) 0.2, [`apcb_decode.py`](../../tools/apcb_decode.py) 0.2, [`apcb_consumers.py`](../../tools/apcb_consumers.py) 0.1 and [`abl_readers.py`](../../tools/abl_readers.py) 0.1. Ticket: [CAP-017](https://github.com/zachshallbetter/bc250-platform/issues/93). Nothing was executed, emulated or flashed, and nothing here was observed on a board. The images and full profiles stay in the git-ignored `firmware-dumps/`; this note carries only metadata, hashes and decoded configuration values.

## Sources

| Image | SHA-256 | Size | Where it came from |
|---|---|---|---|
| `BC250_2.00.bin` (stock P2.00) | `ee6150dfed33bd05ea46063a352549416fdf3f45fa0e5edac2a68ef78d71083c` | 16 MiB | [kenavru/BC-250](https://github.com/kenavru/BC-250/blob/73dd0bbaaeb16c53acd75995771aeb38253f124d/BC250_2.00.bin) at `73dd0bb`, git blob `785032cd…` |
| `BC250_3.00.ROM` (stock P3.00) | `07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c` | 16 MiB | As in [BIOS-P3.00.md](BIOS-P3.00.md#sources); TuxThePenguin0/bc250-bios, described there as a dump taken after a settings clear |
| `Robin5.00` (stock P5.00) | `0d6f136cb120cf3b2de26d5c4d7f255604fdbf4b9442af5ba55419b95b89aa82` | 16 MiB | [forgenam/BC250-Bios-Update-Guide](https://github.com/forgenam/BC250-Bios-Update-Guide/blob/58fb73ad70993fec91992cc336ef50f0053b9891/Robin5.00) at `58fb73a`, git blob `a151c2f1…`; [MrrZed0/bc-250-bios](https://github.com/MrrZed0/bc-250-bios/tree/f00670c57a8997918227d1404031983e3d35fd0b) at `f00670c` carries the same blob |

Both new hashes match, in full, the published table in elektricM/amd-bc250-docs `docs/bios/flashing.md` lines 116–118 at [`954b706`](https://github.com/elektricM/amd-bc250-docs/blob/954b706f0f2a426385229507c1acba00cc812f66/docs/bios/flashing.md). TuxThePenguin0's GitLab collection, which supplied the P3.00 pair, holds no P2.00 or P5.00 image (`309a13b`). The images were downloaded with the maintainer's approval and verified before use.

## Layout and modules

All three images share the same layout:
- the EFS at `0x820000`, a 19-entry `$PSP` at `0x8E0000` and a 4-entry `$BHD` at `0xAB0000`;
- the same three firmware volumes and 254 modules, with none added or removed;
- no level-2 directory.

Module payloads that change (compared by decompressed payload hash):
- **P2.00 → P3.00 (9):** `AmdVersionDxe`, `AmdVersionPei`, `FsRecovery`, `HardwareSignatureEntry`, `Setup` and four unnamed modules.
- **P3.00 → P5.00 (14):** the same nine (with `Setup` changing again) plus `AMITSE`, `AMITSESetupData`, `AmdNbioSmuV10Dxe`, `Bds` and one unnamed module.

## Setup menus

The CbsSetupDxe and Setup formsets are the same in all three: 71 + 39 forms, 1,337 questions, and the same AMITSE top-level tabs (Main, Advanced, Security, Boot, Save & Exit). No question is added or removed. One default changes: *Network Stack* (`NetworkStackVar` offset 0) defaults to 0 in P2.00 and P3.00 and to 1 in P5.00.

NVRAM differs by image:
- **P2.00:** a populated store (48 variables, including boot entries). Its AmdSetup and Setup bytes agree with the menu defaults (1,133 and 141 matches), as in P3.00.
- **P5.00:** only the `StdDefaults` store and no current variables. It is a clean image, so no stored-setting check is possible for it.

## PSP and BIOS directory entries

| Entry | P2.00 | P3.00 | P5.00 |
|---|---|---|---|
| `0x01` PSP_FW_BOOT_LOADER | UNKNOWN (header size `0xd1fea445`) | same bytes as P2.00 | changed (`0xb600` bytes); same UNKNOWN reason |
| `0x02` PSP_FW_TRUSTED_OS | `0.1C.0.2` | same bytes | `0.1C.0.3` |
| `0x08` SMU_OFFCHIP_FW | `0.58.6.0` | same bytes | **`0.58.7.1`** |
| `0x12` SMU_OFF_CHIP_FW_2 | `0.58.6.0` | same bytes | `0.58.7.1` |
| `0x13` DEBUG_UNLOCK | `29.1C.0.1` | same bytes | `29.1C.0.3` |
| `0x28` DRIVER_ENTRIES | `0.1C.0.2` | same bytes | `0.1C.0.3` |
| `0x30`–`0x34` ABL0–ABL4 | `21.11.9.0` | **`21.11.26.0`** | **`22.4.6.0`** |
| `0x09`, `0x20`, `0x24`, `0x44`, `0x45`, `0x4F`, `0x50`, `0x51` | identical bytes in all three (P5.00 at shifted offsets) | | |
| `$BHD` `0x60` APCB | changed | changed | changed (see below) |
| `$BHD` `0x62` BIOS | changed | changed | changed |
| `$BHD` `0x63` APOB NV copy | erased in all three | | |

All signing key ids are unchanged across versions, and no entry is encrypted in any image. P2.00 and P3.00 differ in the PSP directory only in the ABLs; the ABL0, ABL1 and ABL3 plaintexts are even byte-identical between them despite the different header versions.

**SMU cross-check** against [bc250-collective/amd_smu_reverse_engineering](https://github.com/bc250-collective/amd_smu_reverse_engineering/tree/3f47768eace8ad8ad86c480a55637d14467cffcd) `3f47768`:
- P2.00 entry `0x08` after its header has the same git blob id as their `smu_fw_robin_1` (`697e7553…`), as P3.00 does.
- P5.00 entry `0x08` matches their `smu_fw_robin_5` (`7999990b…`). Their README gives it version `0.58.7.1`, which the P5.00 header also reads.
- Entry `0x12` matches no published file in any version.

## APCB

| | P2.00 | P3.00 | P5.00 |
|---|---|---|---|
| APCB size | 1,160 bytes | 2,916 | 1,160 |
| Checksum | valid | valid | valid |
| Groups (offsets) | same six groups at the same offsets | same | same |
| MEM, DF, FCH lists | identical values in all three, including the clock tokens `0x070b`/`0x0717` = 1750 and the UMA token `0x0712` = 8192 | | |
| Struct entries | identical decoded fields (ExtVoltageControl, ConsoleOutControl, DimmInfoSmbus) | | |
| PSP token `0x0002` | `0x21110900` | `0x21112600` | `0x22040600` |
| CBS `0x0d` | 2 tokens: `0x05` = 1, `0x06` = 8192 | 5 tokens (NumEncryptedGuests, SEV-ES ASID Space Limit, Tref, TrfcPb, Trfc) | 2 tokens, as P2.00 |
| CBS `0x0f` | 2 tokens: `0x20` = 1, `0x07` = 255 | 233 tokens (values withheld) | 2 tokens, as P2.00 |

Findings:
- **The release images carry build-time CBS overrides that the P3.00 dump lacks.** CbsSetupDxe's own map links the P2.00 and P5.00 CBS tokens to setup questions:
  - type `0xD` token `0x05` is *UMA Mode*, set to 1, whose option text is "UMA_SPECIFIED";
  - type `0xD` token `0x06` is *UMA Frame buffer Size*, set to 8192, whose option text is "8G";
  - type `0xF` token `0x20` is *DRAM Timing User Controls*, set to 1, "Manual";
  - type `0xF` token `0x07` is *Stop on SPF error detect*, set to 255, which is **not** one of that question's options (0, 1, 3). That link or that value is suspect, so the model records it as a conflict.
- **The P3.00 APCB has been rewritten by CbsSetupDxe.** Its CBS lists are exactly what CbsSetupDxe writes from an all-Auto AmdSetup: the 5 + 233 always-written tokens, and none of the gated ones. A settings clear followed by a save would produce this, which fits the image's description. Rewriting dropped the release image's UMA overrides. MEM `0x0712` = 8192 is unchanged everywhere, so the stock 8 GB split has two sources in a release image and one in the dump. Which one the ABL uses is not traced.
- **PSP token `0x0002` equals the ABL header version in every image.** That makes it, by evidence across three versions, a record of the ABL version; it is still not traced in code.
- **Clock 1750 holds in all three versions.** The ABL readers of the clock and UMA tokens exist in every version (next section).

## ABL readers

All 15 ABLs (five per image) are signed, unencrypted and zlib-compressed, and each inflates in memory to its header's size. ABL1–ABL4 in every image have a verified APCB getter, at the same offsets in P2.00 and P3.00 and shifted in P5.00 (`0x4830`, `0x1d9c`, `0x4dc8`, `0x76dc`). Reader coverage is identical in all three: 31 of 37 published non-CBS tokens `code_found`, PSP `0x0001`/`0x0002` inferred, and MEM `0x0704`, `0x0705`, `0x071a` and FCH `0x1c01` without a site. ABL0 grows from 3,856 to 7,952 bytes in P5.00 and still has no token site.

## What holds, changes or breaks from the P3.00 findings

| P3.00 finding | P2.00 | P5.00 |
|---|---|---|
| Layout, 254 modules, menus and tabs ([BIOS-P3.00.md](BIOS-P3.00.md)) | holds | holds (one default changes: Network Stack) |
| PSP entry inventory and header fields ([PSP-DIRECTORY-P3.00.md](PSP-DIRECTORY-P3.00.md)) | holds, except the ABL versions | changes: SMU `0.58.7.1`, trusted OS, driver and debug unlock `.3`, ABL `22.4.6.0`, shifted offsets |
| Type `0x01` header UNKNOWN for a size overflow | holds (same bytes) | holds (new bytes, same reason) |
| xHCI slot holds three packed files | holds (same bytes) | holds (same bytes) |
| SMU `0x08` = community `robin_1` | holds | changes: = community `robin_5`, as the community reports |
| APCB layout, MEM/DF/FCH values, structs ([APCB-MEMORY-P3.00.md](APCB-MEMORY-P3.00.md)) | holds | holds |
| CBS lists (5 + 233 setup-written tokens) | **breaks**: a 2 + 2 build-time list instead | **breaks**: as P2.00 |
| Type `0x63` erased (no saved training output) | holds | holds |
| CbsSetupDxe writers and setup links | holds (same 30 + 338 tokens) | holds |
| ABL getters and reader sites | holds (same offsets) | holds (shifted offsets, same coverage) |

## Not done

- No workbench exports were made for P2.00 or P5.00.
- `smu-model.json` and `psp-boot-chain.json` describe P3.00 only. Their P5.00 counterparts (SMU `0.58.7.1`, ABL `22.4.6.0`) are listed here, not modeled there.
- The conflict between CBS `0xF` token `0x07`'s value (255) and its setup question's options is unresolved.

## Limits

- Derived from image files. That an image came from a repository says nothing about any particular board.
- The P2.00 and P5.00 provenance rests on hashes published by community sources, not on a vendor manifest.
- The same tool limits apply as in the P3.00 notes. Nothing was observed on a board.
