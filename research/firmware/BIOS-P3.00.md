# BC-250 BIOS P3.00: offline image findings

**Status:** reproduced offline from two image files with [`tools/bios_profile.py`](../../tools/bios_profile.py) (extractor 0.1; menus, modules and NVRAM unchanged under 0.2). Nothing here has been checked on a physical board: no image was read from or written to a BC-250, and no setting has been observed to change hardware. Ticket: [CAP-016](https://github.com/zachshallbetter/bc250-platform/issues/92). Follow-ups: [CAP-017](https://github.com/zachshallbetter/bc250-platform/issues/93) PSP/SMU/APCB inventory, [CAP-018](https://github.com/zachshallbetter/bc250-platform/issues/94) setting-to-consumer evidence, [CAP-019](https://github.com/zachshallbetter/bc250-platform/issues/95) NCT6686D initialization, [CAP-020](https://github.com/zachshallbetter/bc250-platform/issues/108) SMU behavior model, [CAP-021](https://github.com/zachshallbetter/bc250-platform/issues/109) PSP boot-chain model.

## Sources

| Image | SHA-256 | Size | Origin |
|---|---|---|---|
| `BC250_3.00.ROM` (stock) | `07595ca3aecf8a4caa28a397b5298f3946a1b769f87b16f67adc369c3f69045c` | 16 MiB | Community BIOS collection, described there as a stock P3.00 dump taken after a settings clear |
| `BC250_3.00_CHIPSETMENU.ROM` (modified) | `48fbe5d366e6a56e2fdffdca848426216ba1f083610dab63db89d2f4e6c940b5` | 16 MiB | Same collection; patched from the stock image per its `CHIPSETMENU.md` |

The images came to this project as files from the maintainer; the upstream repository revision they were taken from is **not pinned**. Both hashes match those the community collection publishes. The images and the complete profiles stay in the git-ignored `firmware-dumps/`. Only the reviewed workbench exports in [`apps/bc250-cloud/python/profiles/`](../../apps/bc250-cloud/python/profiles/) are committed ([storage policy](../../docs/CLOUD-WORKBENCH.md#storage-policy)).

## Flash layout

| Region | Offset | Size | Contents |
|---|---|---|---|
| NVRAM volume | `0x000000` | 128 KiB | AMI NVAR store at `0x90`: 49 valid variables, GUID table at the volume end |
| AMD Embedded Firmware Structure | `0x820000` | — | Points to one `$PSP` directory and one `$BHD` directory |
| `$PSP` directory | `0x8E0000` | 19 entries | Types `0x01 0x02 0x08 0x09 0x12 0x13 0x20 0x24 0x28 0x30 0x31 0x32 0x33 0x34 0x44 0x45 0x4F 0x50 0x51` |
| `$BHD` directory | `0xAB0000` | 4 entries | Types `0x60 0x61 0x62 0x63` |
| DXE volume | `0xAE0000` | 3.125 MiB | LZMA-compressed modules |
| PEI / recovery volume | `0xE00000` | 2 MiB | Nested volume with PEIMs and SEC/PEI core |

No level-2 directory pointer (PSP type `0x40` or BIOS type `0x70`) is present. Per-entry hashes, header versions, signing flags and PSPTool's type names (SMU_OFFCHIP_FW for `0x08`, APCB for `0x60`, and so on; source names, unconfirmed here) are in [PSP-DIRECTORY-P3.00.md](PSP-DIRECTORY-P3.00.md) (CAP-017).

## UEFI modules

254 FFS files across the volumes: 126 DXE drivers, 59 PEIMs, 44 SMM modules, 18 freeform, plus cores. Modules relevant to later work (names from their UI sections):

- PSP / SMU: `AmdPspDxeV2`, `AmdPspPeiV2`, `AmdPspSmmV2`, `AmdPspP2CmboxV2`, `PspPlatform`, `AmdNbioSmuV10Dxe`, `AmdNbioSmuV10Pei`
- AGESA / memory: `AmiAgesaPei`, `AmiAgesaDxe`, `AmdMemAm4Pei`, `PlatformMemoryConfigurationPei`, `AmdApcbObrDxe`, `AmiApcbLibInterface`, `MemDetect`
- Super I/O and fans: `NCT6686DPeiInit`, `FanTuningPei`, `FanTuningDxe`, `SioDxeInit`, `GenericSio`, `SioDynamicSetup`
- ACPI / SMBIOS: `ACPI`, `AmdAcpiDxe`, `AcpiS3SaveDxe`, `Smbios`, `SmbiosBoard`, `AmdSmbiosDxe`

The BIOS itself initializes the NCT6686D (`NCT6686DPeiInit`, `FanTuning*`; recovered writes and fan curves in [NCT6686D BIOS initialization](NCT6686D-BIOS-INIT.md)). That is separate from the Super I/O's own program in the `SIO1_R` flash, which is not part of this image and remains unknown (FW-001).

## Setup menus

| Formset | GUID | Forms | Items | Questions |
|---|---|---|---|---|
| AMD CBS (`CbsSetupDxe`) | `b04535e3-3004-4946-9eb7-149428983053` | 71 | 1,345 | 1,193 |
| Setup (`Setup`) | `7b59104a-c00d-4158-87ff-f04d6396a915` | 39 (38 modified) | 467 (463 modified) | 283 |

Setup questions use varstore `Setup` (`ec87d643-…0da9`, 467 bytes); CBS questions use `AmdSetup` (`3a997502-…a247`, 2,229 bytes).

**Decoding check.** Every question default in the menus equals the byte stored in the image's NVRAM: 1,133 `AmdSetup` and 141 `Setup` questions, no mismatches; the same 141 `Setup` questions also match the nested `StdDefaults` store. This shows offsets, widths and defaults were decoded correctly. It does **not** show what any setting does.

**Visibility under the stored values (stock).** 923 items visible, 746 suppressed, 7 grayed out, 136 undetermined. Undetermined items depend on questions with no modeled storage (AMI callback or system variables). Most suppressed items are AMD CBS pages hidden behind conditions such as `suppress_if NOT (Combo CBS == 5)`.

**Why the stock image has no Chipset tab.** AMITSE's top-level page table (32-byte records of formset GUID + form id, at payload offset `0x45290`) lists Main, Advanced, Security, Boot, Save & Exit. The Setup page's own Chipset reference sits under `suppress_if true`.

## Stock → chipset-menu difference

Only two modules differ (`AMITSE`, `Setup`); `CbsSetupDxe` and the NVRAM are unchanged.

- AMITSE: one byte, the third tab's form id `0x2714` (Security) → `0x2713` (Chipset).
- Setup: the Chipset form's "GFX Configuration" reference now targets AMD CBS form `0x7005` "NBIO Common Options" (a cross-formset `REF3`). The GFX Configuration form is gone; North Bridge (`0x285C`) remains.

This matches the patch bytes published in the community `CHIPSETMENU.md` exactly, including its known side effect: Security is no longer reachable from the tab bar.

## NVRAM observations

- The NVRAM store uses AMI NVAR records with update chains; the current value is the last data-only record in a chain.
- Entries inside the nested `StdDefaults` store use GUID indices that do not resolve against the main GUID table (its `Setup` record carries index 0, not the main table's `Setup` index 5). The extractor therefore matches default-store entries by name and exact varstore size and labels them `guid_resolution: name_and_size`. Cause unexplained.
- Workbench exports carry no NVRAM bytes. Each setup variable is rebuilt from menu defaults; the rebuilt `AmdSetup` equals the image byte-for-byte, while `Setup` and `SetupCpuFeatures` differ in 41 and 3 bytes that no menu question owns.

## Community leads not yet reproduced here

Reported by maintainer-supplied research; revisions not pinned and claims not checked by this project:

- An SMU reverse-engineering effort reports extracting `SMU_OFFCHIP_FW` entries from BC-250 BIOS images and identifying Xtensa code, version 88.6.0. Location, version bytes (`0.58.6.0`) and the bytes of entry `0x08` now agree by hash at a pinned revision; the Xtensa claim is still unchecked ([PSP-DIRECTORY-P3.00.md](PSP-DIRECTORY-P3.00.md#smu-cross-check-against-the-community-project), CAP-017).
- A BIOS comparison project reports matching CBS `AmdSetup` offsets for IOMMU, UMA and memory clock against NVRAM read from a real board, which would be an independent check of the decoding above. Pinned and compared in [setting dependencies](SETTING-DEPENDENCIES.md#comparison-with-community-findings): all six reported offsets agree (CAP-018).
- Board notes report that enabling SVM and IOMMU makes AGESA create an IVRS ACPI table and an IOMMU at PCI `00:00.2` (CAP-018, FW-004). Pinned in [setting dependencies](SETTING-DEPENDENCIES.md); still source-claimed.
- P2.00 (`ee6150dfed33…`) and P5.00 (`0d6f136cb120…`) have since been obtained, hash-verified and profiled. Menus, tabs and modules match P3.00; the PSP firmware versions and the APCB's CBS lists differ ([BIOS-VERSIONS.md](BIOS-VERSIONS.md), CAP-017).

## Limits

- Derived from image files; not evidence that either image is installed on any board.
- No firmware is executed or emulated. PSP/SMU entries are located, hashed and their headers read; the profiler does not decode, decompress or signature-check them. A read-only PSPTool run checked signatures; see [PSP-DIRECTORY-P3.00.md](PSP-DIRECTORY-P3.00.md#second-parser-psptool-run).
- The workbench applies menu rules to an ephemeral copy of the variables; which code consumes a stored value is traced for selected questions in [setting dependencies](SETTING-DEPENDENCIES.md) (CAP-018), and the hardware effect stays unmodeled.
