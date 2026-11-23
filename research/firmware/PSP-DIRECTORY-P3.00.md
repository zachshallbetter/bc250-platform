# BC-250 BIOS P3.00: PSP and BIOS directory entries

**Status:** reproduced offline from the two P3.00 image files listed in [BIOS-P3.00.md](BIOS-P3.00.md#sources) with [`tools/bios_profile.py`](../../tools/bios_profile.py) (extractor 0.2). Ticket: [CAP-017](https://github.com/zachshallbetter/bc250-platform/issues/93). The profiler executes, emulates, decompresses, decrypts and signature-checks nothing. The PSPTool cross-check (below) parsed the images and checked signatures in memory only. No entry was extracted to a file, and nothing was read from or written to a board.

## Method

For every entry of every AMD PSP (`$PSP`) and BIOS (`$BHD`) directory reachable from the Embedded Firmware Structure, the profile records type, flags, subprogram, instance, size, flash offset, address mode, SHA-256 of the entry's bytes (only when they lie inside the image), and, for entries expected to start with an AMD firmware header, these header fields: magic, version, signed size, header size, signed/encrypted/compressed flags, signature type and the signing key id. Header IVs, wrapped keys and body bytes are never copied into a profile.

The header layout, the decision which entry types carry a header, and the type names come from **PSPTool** (`psptool/file.py`, `psptool/header_file.py`, `psptool/entry.py`) at commit [`bf7f6bde711f51d1c2d4716bb6de10ad83bc865f`](https://github.com/PSPReverse/PSPTool/tree/bf7f6bde711f51d1c2d4716bb6de10ad83bc865f). Names are recorded as `source_name`: PSPTool's labels, not confirmed by this project. A type PSPTool does not name is recorded as `UNKNOWN`. A header that fails PSPTool's own consistency checks (signed field not 0, 1 or `0xffff0000`; unknown signature type; both checksum bits set; header size past the image) is recorded with status `UNKNOWN` and the reason; it is never dropped. The `version` string is PSPTool's readable form: header bytes `0x60..0x63`, most significant first, each printed in hex.

Reproduce (private outputs stay in git-ignored `firmware-dumps/`):

```bash
python3 tools/bios_profile.py firmware-dumps/roms/BC250_3.00.ROM --label stock-p3.00 --output firmware-dumps/profiles/extractor-0.2/stock-p3.00.json
```

```bash
python3 tools/bios_profile.py firmware-dumps/roms/BC250_3.00_CHIPSETMENU.ROM --label chipset-menu-p3.00 --base firmware-dumps/roms/BC250_3.00.ROM --base-label stock-p3.00 --output firmware-dumps/profiles/extractor-0.2/chipset-menu-p3.00.json
```

The committed workbench exports in [`apps/bc250-cloud/python/profiles/`](../../apps/bc250-cloud/python/profiles/) carry the same `amd_layout` (metadata only). A scan of 1,053 non-blank 16-byte windows of the hashed entries found none of them, and no header IV or wrapped key, in either export.

## Entries

Identical in the stock and the CHIPSETMENU image: every entry has the same offset, size, header fields and SHA-256. The menu patch changes the DXE volume at `0xAE0000`, which no directory entry covers.

| Dir | Type | Source name (PSPTool) | Offset | Size | SHA-256 | Header version | Signing / flags | Key id |
|---|---|---|---|---|---|---|---|---|
| $PSP | `0x01` | PSP_FW_BOOT_LOADER | `0x8e0400` | `0xa800` | `9c428e418aed…` | UNKNOWN | header size `0xd1fea445` runs past the image | — |
| $PSP | `0x02` | PSP_FW_TRUSTED_OS | `0x8eac00` | `0x14350` | `fc6459ae7833…` | `0.1C.0.2` | SHA256 | `5a3587b5…` |
| $PSP | `0x08` | SMU_OFFCHIP_FW | `0x8ff000` | `0x40200` | `6a3da1ef6024…` | `0.58.6.0` | SHA256 | `8b8df41e…` |
| $PSP | `0x09` | SEC_DBG_PUBLIC_KEY | `0x93f200` | `0x440` | `347eb437947a…` | no header expected (public key) | — | — |
| $PSP | `0x12` | SMU_OFF_CHIP_FW_2 | `0x93f700` | `0x40200` | `dbd60a215446…` | `0.58.6.0` | SHA256 | `8b8df41e…` |
| $PSP | `0x13` | DEBUG_UNLOCK | `0x97f900` | `0x2000` | `13c2b04a9013…` | `29.1C.0.1` | SHA256 | `9f0d3830…` |
| $PSP | `0x20` | HARDWARE_IP_CONFIG | `0x981900` | `0x650` | `d64943c12565…` | `0.0.0.1` | SHA256 | `537b4c2e…` |
| $PSP | `0x24` | SEC_GASKET | `0x982000` | `0x2e50` | `b365d5b135da…` | `B.51.0.16` | SHA256 | `96ea7cfe…` |
| $PSP | `0x28` | DRIVER_ENTRIES | `0x984f00` | `0x1a770` | `ebd9a7d279c5…` | `0.1C.0.2` | SHA256 | `5a3587b5…` |
| $PSP | `0x30` | ABL0 | `0x99f700` | `0x440` | `8591b9e8429f…` | `21.11.26.0` | SHA256, compressed | `663ca522…` |
| $PSP | `0x31` | ABL1 | `0x99fc00` | `0xbed0` | `a13925644a95…` | `21.11.26.0` | SHA256, compressed | `663ca522…` |
| $PSP | `0x32` | ABL2 | `0x9abb00` | `0x3f70` | `7bec60035bd5…` | `21.11.26.0` | SHA256, compressed | `663ca522…` |
| $PSP | `0x33` | ABL3 | `0x9afb00` | `0xa160` | `a29f61ad3c67…` | `21.11.26.0` | SHA256, compressed | `663ca522…` |
| $PSP | `0x34` | ABL4 | `0x9b9d00` | `0x9fe0` | `8ae6efffc2d1…` | `21.11.26.0` | SHA256, compressed | `663ca522…` |
| $PSP | `0x44` | FW_XHCI | `0x9c3d00` | `0x6610` | `4d8b8d271acc…` | `0.0.0.1`, then `3.29.83.13`, `3.19.58.37` | SHA256 (all three) | `9ace85d9…` |
| $PSP | `0x45` | TOS_SECURITY_POLICY | `0x9ca400` | `0x6e0` | `272514c082e6…` | `B.51.1.16` | SHA256 | `96ea7cfe…` |
| $PSP | `0x4f` | UMC_FW | `0x9cab00` | `0x10200` | `4435c945ce91…` | `81.2.12.0` | SHA256 | `39bfc192…` |
| $PSP | `0x50` | BL_PUBLIC_KEY | `0x9dad00` | `0xdd0` | `78c3fe9b99ca…` | `30.1C.0.1` | SHA384 | `ffc8acd4…` |
| $PSP | `0x51` | TOS_PUBLIC_KEY | `0x9dbb00` | `0x740` | `1ca4d22f6eb8…` | `30.1C.0.1` | SHA384 | `ffc8acd4…` |
| $BHD | `0x60` | APCB | `0xab1000` | `0x2000` | `616e91875758…` | no header expected | — | — |
| $BHD | `0x61` | APOB | — | `0x0` | no flash location (destination only) | no header expected | — | — |
| $BHD | `0x62` | BIOS | `0xe02000` | `0x1fe000` | `5aea760ba5d9…` | no header expected | — | — |
| $BHD | `0x63` | APOB_NV_COPY | `0xab3000` | `0x2000` | `7d2c7ac4888b…` | no header expected | — | — |

Full hashes and key ids are in the exports. Every location is a physical (`0xFF……`) address; no level-2 directory exists. All 17 parsed headers carry the `signed` flag; none is marked encrypted; the five ABL entries are marked compressed. Signed is a header flag here, not a checked signature.

Observations:

- The type `0x01` entry does not fit the header layout. It has no `$PS1` magic at `0x10`, its declared header size (`0xd1fea445`) is far larger than the 16 MiB image, and its signed field (`0xad8b47bd`) is out of range. The header checks run in PSPTool's order, so the recorded reason is the size overflow PSPTool also reports. The bytes may be encrypted or use a different header format; the cause is unknown, so the header is recorded as UNKNOWN. The entry's hash is kept.
- Both SMU entries (`0x08`, `0x12`) read version `0.58.6.0` and name the same signing key id, but their bytes differ.
- The `FW_XHCI` slot (`0x44`, `0x6610` bytes) holds three `$PS1`-headed files back to back, with header sizes `0x210`, `0x3200` and `0x3200`. Together they fill the slot exactly (`bytes_after_headers: 0`). All three are signed with the same key id and are uncompressed and unencrypted. The first wraps a `0x10`-byte signed body (version `0.0.0.1`); the other two each sign `0x3000` bytes (versions `3.29.83.13` and `3.19.58.37`). The profile records the second and third as `following_headers`. What reads each file at runtime is unknown.
- The second SMU entry (`0x12`) has 343 nonzero bytes, 264 of them after its header; the rest is zero.
- `UMC_FW` (`0x4f`) has zero magic where the other headers carry `$PS1`, yet its remaining fields parse consistently.

## Second parser: PSPTool run

PSPTool at commit `bf7f6bde711f51d1c2d4716bb6de10ad83bc865f` was installed from that commit's source archive (sha256 `24fa51fa8b8bb7a423f7836e9df17cc029debd4afd979c049ac8b36a0ab133b1`). The git install fails because the repository's test-fixture submodule uses an SSH URL; the archive leaves that submodule out. The run used `psptool -E -j` on each image, read-only, with no extraction (`-X`) or replacement (`-R`). Its JSON output stays private alongside the profiles. The output is identical for the stock and CHIPSETMENU images.

| Check | Result |
|---|---|
| Directories | Same two (`$PSP` at `0x8e0000`, `$BHD` at `0xab0000`). Neither parser finds a secondary directory |
| Entries | PSPTool lists 18 PSP entries and 4 BIOS entries; the profiler lists 19 and 4. The only difference is type `0x01`, which PSPTool drops with the warning quoted below |
| Type, offset, size | Equal for every shared entry except `0x44`, where PSPTool reports the size of the first packed file (`0x210`), not the directory size (`0x6610`) |
| Type names | Equal (PSPTool's `sectionType` labels) |
| Header version | Equal for all 15 header-bearing files. For `0x09`, `0x50` and `0x51` PSPTool prints `1`: its public-key and key-store classes report their own version field (for key stores, a fixed `1` in `key_store_file.py`), not header bytes `0x60..0x63`. The profiler's `30.1C.0.1` for `0x50`/`0x51` is those raw header bytes, and their meaning for key stores is unknown |
| Signing key id | The first two bytes PSPTool prints (`signed(XXXX)`) equal the start of the profiler's `signature_key_id` for every signed entry |
| Signed and header sizes | PSPTool's `sizes.signed` and `sizes.packed` equal the profiler's `size_signed` and `rom_size` for every header-bearing entry |
| Compressed | The same five ABL entries in both |
| Signatures | PSPTool reports `verified` for 15 entries (`0x02 0x08 0x12 0x13 0x20 0x24 0x28 0x30–0x34 0x44 0x45 0x4f`) and `no_key` for `0x09`, `0x50`, `0x51` |
| xHCI packed files | PSPTool lists only the first file in the `0x44` slot. The second and third, which the profiler records as `following_headers`, are not listed by PSPTool |
| BIOS entries | Same offsets, sizes and BIOS destination (`0x9e02000`). APOB has no address in either parser |

Warning from PSPTool for type `0x01`, in both images: `ParseError ... Header size 0xd1fea445 overflows the parent buffer, likely not a PSP header`.

## Reconciliation with PR #96 (subsystem inventory)

Draft [PR #96](https://github.com/zachshallbetter/bc250-platform/pull/96) (branch `research/bc250-subsystem-inventory`, commit `e6bc26e`) is a separate research pass over the same two images. Its `research/firmware/registry.json` hashes eight ranges using extractor 0.1 offsets, and it ran PSPTool at the same pinned commit `bf7f6bd`. This section cross-checks the two passes; PR #96's files are cited, not edited. The PSPTool results below come from this project's own run of PSPTool (next section), not only from PR #96's record.

| PR #96 registry `artifact_id` | Entry here | Offset / size | SHA-256 | Header |
|---|---|---|---|---|
| `psp-bootloader` | `$PSP 0x01` | agree | **equal** | Here: UNKNOWN (header size overflow). PSPTool: same rejection, entry omitted |
| `psp-trusted-os` | `$PSP 0x02` | agree | **equal** | `0.1C.0.2` both |
| `smu-offchip-1` | `$PSP 0x08` | agree | **equal** | `0.58.6.0` both |
| `smu-offchip-2` | `$PSP 0x12` | agree | **equal** | `0.58.6.0` both; PR #96's 343 nonzero bytes reproduced |
| `fch-xhci-slot` | `$PSP 0x44` | agree | **equal** | `0.0.0.1` both for the first header; this pass also reads two more (below) |
| `apcb-primary` | `$BHD 0x60` | agree | **equal** | no header expected; PR #96's APCB group walk is not repeated here |
| `bios-reset` | `$BHD 0x62` | agree | **equal** | no header expected |
| `apcb-backup` | `$BHD 0x63` | agree | **equal** | no header expected; PR #96's "erased" result agrees with the all-`FF` range |

Both passes also agree that every entry is identical in the stock and modified images, and that `$BHD 0x61` has no flash location.

Discrepancies PR #96 flagged:

- **Type `0x01` bootloader.** PSPTool reads the header size at `0x6c` before it checks the signed field. Here that size is `0xd1fea445`, so PSPTool stops with "Header size 0xd1fea445 overflows the parent buffer, likely not a PSP header" and leaves the entry out. PR #96 and this project's PSPTool run both count 18 PSP entries. Extractor 0.2 now runs the checks in the same order and records the same reason, while keeping the entry and its hash. The two parsers agree; the open question is the format of these bytes.
- **xHCI slot (26,128 bytes) versus the 528-byte wrapper.** PSPTool sizes the file by its first header (`rom_size` `0x210` = `0x100` header + `0x10` body + `0x100` signature), so it reports only that one. The slot actually holds two more signed files of `0x3200` bytes each, which together account for every byte of the slot. That resolves the size difference; the roles of the three files remain open.

Registry entries that should change once both PRs land (left for PR #96's owner):

- `fch-xhci-slot`: replace the "remaining slot bytes need explanation" limitation with the three-header layout (`0x210` + `0x3200` + `0x3200`, versions `0.0.0.1`, `3.29.83.13`, `3.19.58.37`, one shared key id), and keep the runtime-use question.
- `psp-bootloader` and `local_observations` (PSPTool, `bootloader_warning`): record that extractor 0.2 reaches PSPTool's rejection for the same reason (header size `0xd1fea445`) and keeps the entry as UNKNOWN.
- `local_observations` (PSPTool, `signature_scope`): this project's PSPTool run reports 15 entries `verified`, not three; list them (see "Second parser: PSPTool run").
- `sources.bios-profile` and each artifact's `extraction_method`: once this PR merges, point them at extractor 0.2, which records these hashes and header fields directly.
- The PR #96 checklist item that asks for both discrepancies to be resolved: the xHCI half is answered here; the bootloader header format is still open.

## SMU cross-check against the community project

Source: [bc250-collective/amd_smu_reverse_engineering](https://github.com/bc250-collective/amd_smu_reverse_engineering) at commit [`3f47768eace8ad8ad86c480a55637d14467cffcd`](https://github.com/bc250-collective/amd_smu_reverse_engineering/tree/3f47768eace8ad8ad86c480a55637d14467cffcd). Only its README files and git tree metadata were read. It redistributes BIOS images and SMU firmware; this project did not download them.

| Claim (source) | This project | Result |
|---|---|---|
| SMU firmware is in `SMU_OFFCHIP_FW` entries, extracted with PSPTool, "usually there are 2" (`README.md`) | Two entries, types `0x08` and `0x12`, both named SMU_OFFCHIP_FW / SMU_OFF_CHIP_FW_2 by PSPTool | **Agrees** on location and count. That they hold SMU code is still the source's claim |
| `smu_fw_robin_1` is version `0.58.6.0`; Robin 3 "uses the same version as v1" (`smu_fw/README.md`). The CAP-017 brief quotes this as 88.6.0: `0x58` is 88 decimal | Both SMU headers in P3.00 read `0.58.6.0` | **Agrees** on the version bytes. What the field means is PSPTool's and the source's reading |
| `smu_fw_robin_1` is the extracted firmware with its 0x100-byte header removed (`smu_fw/README.md`) | The git blob SHA-1 of P3.00 entry `0x08`'s bytes after its 0x100-byte header (`0x40100` bytes) is `697e7553b5ab9451b2c476892fac2a88ea700754`, equal to the tree entry for `smu_fw/smu_fw_robin_1` (262,400 bytes) at the pinned commit | **Byte-identical** to entry `0x08`, established by hash only. Their Robin 1 file is the same as P3.00 entry `0x08`, which fits their note that v3 uses v1's version |
| Entry `0x12` | Its post-header blob hash is `a7478f32a4cf78aacf145dc69c3922eff964e343`, matching neither published file (`smu_fw_robin_1`, `smu_fw_robin_5`) | No published counterpart; unchecked |
| The SMU is an Xtensa core and the firmware is Xtensa code (`README.md`, `SMU_FIRMWARE_OVERVIEW.md`) | Not examined: no disassembly or emulation | **Source claim only** |

None of this is verified on a board, and none of it decodes SMU messages.

## Not done

- P2.00 and P5.00: obtained, hash-verified and inventoried; see [BIOS-VERSIONS.md](BIOS-VERSIONS.md). P2.00 shares every PSP entry with P3.00 except the ABLs (`21.11.9.0`). P5.00 brings SMU `0.58.7.1` (byte-identical to the community's `smu_fw_robin_5`), trusted OS, driver and debug unlock `.3`, and ABL `22.4.6.0`.
- APCB (`0x60`) and BIOS (`0x62`) contents are hashed, not decoded. Decoding APCB memory parameters is out of CAP-017's scope.
- The profiler verifies no signature, so its signed flags and key ids show only what the headers claim. In the PSPTool run, 15 entries are reported `verified` against keys found inside the image itself. That is not a check against a factory trust anchor.

## Limits

- Derived from image files; not evidence that either image is installed on any board.
- Header semantics, entry classes and names follow PSPTool at the pinned commit, not AMD documentation.
- Entries in relative-to-directory or relative-to-slot address mode would be recorded with `content_status: UNKNOWN`; none occur in these images.
