# BC-250 setup settings: stored value to firmware consumer (P3.00)

**Status:** static analysis of two image files with [`tools/setting_deps.py`](../../tools/setting_deps.py) 0.1, on top of the [P3.00 profile](BIOS-P3.00.md). No firmware was executed or emulated, nothing was read from or written to a board, and no setting has been observed to change hardware. Ticket: [CAP-018](https://github.com/zachshallbetter/bc250-platform/issues/94). Every effect below is graded `hypothesis` or `source_claimed`. None is `measured`.

## What the chain means

Each question gets up to four links. Each link has its own grade ([schema](../../schemas/setting-dependency.schema.json)):

1. **Storage.** The IFR question gives the varstore and the byte offset. Grade `code_found`: it is decoded from the image, and every default matches the stored NVRAM ([decoding check](BIOS-P3.00.md#setup-menus)).
2. **Read.** An instruction in a firmware module loads that byte range. Grade `code_found`, with the module, its payload SHA-256, the payload offset and the virtual address.
3. **Hand-off.** What the code does with the value: it may compare it, store it into a local structure, or pass it to a PCD setter. A DXE module may later read the same PCD token. Grade `code_found` where the instruction is in the image.
4. **Platform effect.** What the setting does to hardware. Grade `documented` needs a pinned specification. `source_claimed` means another project reports it. `measured` means this project observed it on a fingerprinted board. Everything else is `hypothesis`.

A `code_found` read proves only that firmware consumes the stored value. It does not show what the value does to the board.

## Method

- **Decoder.** A standard-library IA32/x64 instruction-length decoder, written for the tool.
  - IA32 PEIMs (TE images): GetVariable-shaped calls on the `AmdSetup` or `Setup` GUID seed a flow-insensitive data-flow pass. The pass follows the buffer through frame slots, registers and direct calls, to depth 4.
  - Functions that write the AMD IDS NV table signature `$INV` are traced with argument 0 taken as the `AmdSetup` buffer. That seed is corroborated below.
  - Two PCD calls are recognized by their EDK2 GUIDs and member order ([edk2-stable202405](https://github.com/tianocore/edk2/tree/3e722403cd16388a0e4044e705a2b34c841d76ca), `MdePkg/Include/Ppi/Pcd.h`, `Protocol/Pcd.h`): PCD_PPI setter thunks in PEI, and PCD_PROTOCOL `Get*` calls in x64 DXE.
- **Cross-check.** llvm-objdump (Homebrew LLVM 23.1.5) re-disassembled every reported instruction at its address. All 84 instructions in the selected records agreed in both images.
- **Reproduce:**

  ```bash
  python3 tools/setting_deps.py firmware-dumps/roms/BC250_3.00.ROM --claims research/firmware/setting-claims.json --objdump llvm-objdump --output firmware-dumps/setting-deps/stock-p3.00.json
  ```

  `--all` traces every `AmdSetup` and `Setup` question. Generated records stay in git-ignored `firmware-dumps/setting-deps/` until reviewed. Only this summary and the curated [claims file](setting-claims.json) are committed.

| Image | SHA-256 | Result |
|---|---|---|
| `BC250_3.00.ROM` | `07595ca3…69045c` | 10 selected records, 84 consumer instructions |
| `BC250_3.00_CHIPSETMENU.ROM` | `48fbe5d3…c940b5` | Identical consumers. The menu patch touches only `AMITSE` and `Setup`, which are x64 and not traced |

## How CBS settings reach AGESA in this build

- **IDS NV tables.** Seven IA32 PEIMs each contain the same CBS hook library: `CbsBasePei`, `AmdFabricAriPei`, `AmdNbioGfxARIPei`, `AmdNbioBaseARIPei`, `AmdNbioPcieARIPei`, `AmdNbioSmuV10Pei` and `AmdSocBl5AriPei`.
  - Each module reads `AmdSetup` (2,229 bytes) itself and builds an IDS NV table: `$INV` header, then `{u16 id, u8 size code, value}` entries.
  - Each builder copies **1,122** `AmdSetup` fields, from id `0x1000` upward.
  - **1,121** entries land on an IFR question of exactly that offset and width. All 1,122 size codes match the load width. This corroborates the argument-0 seed.
  - The only question with no IDS NV entry is `Combo CBS` (offset 0).
- **PCD setters.** The same library also calls a PCD setter for **94** CBS questions. The setter is PCD_PPI `Set8`, `Set16` or `SetBool` with a fixed dynamic token. Most calls are skipped when the value equals a fixed constant, usually the question's Auto value (`0xF` or `0xFF`).
  - DXE reads **13** of those tokens back through PCD_PROTOCOL: IOMMU, Core Performance Boost, Global C-state Control, Local APIC Mode, Integrated Graphics Controller, TctlMax Core/Gfx, and CPU/GFX DC BTC with its voltage and offset fields.
  - The readers are `AmdNbioIOMMUARIDxe`, `AmdSocBl5AriDxe`, `AmdCcxVhAriDxe` and `AmdNbioSmuV10Dxe`.
  - Voltage-related entries are listed for traceability only. Changing them is outside this ticket and governed by [SAFETY.md](../../docs/SAFETY.md).
- **IDS NV lookups.** Lookups by IDS NV id were found only in `AmdFabricAriPei`, for ids `0x10FF` and `0x1104` (DF sync-flood options). Two more matches, in `AmdCcxVhAriDxe` and `AmdFabricAriPei`, are `hypothesis`: the constants `0x1000` and `0x1001` that appear next to a call are not shown to be ids.
- **x64 modules not traced.** They are listed in each record's unknowns. `CbsBaseDxe` and `CbsSetupDxe` reference `AmdSetup`. Fourteen x64 modules reference `Setup`, including `CpuDxe`, `NbDxe`, `SbDxe`, `AmdSocBl5AriDxe` and `ACPI`.

## Selected questions

Image locations are virtual addresses under each module's own image base. PEIMs execute in place at their flash-mapped base. DXE images have base 0, so the address is the RVA.

| Question (varstore @ offset, width) | Stored | Read (code_found) | Hand-off (code_found) | Effect claim (grade) |
|---|---|---|---|---|
| AMD CBS › NB › **IOMMU** (`AmdSetup` @ 612, 1) | 15 Auto | `CbsBasePei` `0x9ECCEAB`, same hook in 6 other PEIMs. IDS NV id `0x1140` in all 7 builders | Skipped if 15. Otherwise PCD_PPI `SetBool(token 0xD3, value)`. DXE reads token 0xD3 with `GetBool` in `AmdNbioIOMMUARIDxe` `0x6D3` and `AmdSocBl5AriDxe` `0x1446` | `AmdNbioIOMMUARIDxe`, the only module containing the `IVRS` signature, skips a registration when 0xD3 is FALSE. That 0xD3 gates IOMMU init and IVRS is a **hypothesis** |
| AMD CBS › NB › **IOMMU Page Table Format** (`AmdSetup` @ 613, 1) | 15 | `CbsBasePei` `0x9ECCEC3` (+6) | Skipped if 15. Otherwise `Set8(token 0x70)`. No DXE reader found | none |
| AMD CBS › GFX › **UMA Mode** (`AmdSetup` @ 606, 1) | 15 | IDS NV builders only (id `0x113D`, `CbsBasePei` `0x9EC1667`) | No lookup found in IA32 code | Selects how the UMA size is chosen (**hypothesis**, from option text) |
| AMD CBS › GFX › **UMA Frame buffer Size** (`AmdSetup` @ 607, 4) | `0xFFFFFFFF` Auto | IDS NV builders only (id `0x113E`, `CbsBasePei` `0x9EC169C`) | No lookup found in IA32 code | GPU carve-out size in MiB (**hypothesis**). Auto is `0xFFFFFFFF` and values are MB (**source_claimed**, MTSistemi `cards/en.json:8`) |
| AMD CBS › **Memory Clock Speed** (`AmdSetup` @ 790, 1) | 255 Auto | IDS NV builders only (id `0x11ED`, `CbsBasePei` `0x9EC38E3`) | No lookup found in IA32 code | Timings come from the APCB at flash `0xAB1000`; stock is 1750 MHz (**source_claimed**, MTSistemi `cards/en.json:11`) |
| AMD CBS › **Core Performance Boost** (`AmdSetup` @ 4, 1) | 1 | `CbsBasePei` `0x9ECCDE6` (+6) | Skipped if 1. Otherwise `Set8(token 0xDC)`. DXE reads 0xDC with `Get8` in `AmdCcxVhAriDxe` `0x105B` | none |
| AMD CBS › **Downcore control** (`AmdSetup` @ 7, 1) | 0 | `CbsBasePei` `0x9ECCE0D` (+6) | Always `Set8(token 0x93)`. No DXE reader found | none |
| Advanced › CPU Configuration › **SVM Mode** (`Setup` @ 176, 1) | 0 Disabled | `CpuPei` `0x9E0E8BD`, `CpuSetAgesaPcd` `0x9E1025C` | Copied to field +5 of a module-local CPU setup structure. That field's consumer is not traced | With IOMMU, enables KVM and IVRS (**source_claimed**, lorek123) |
| Advanced › CPU Configuration › **IOMMU** (`Setup` @ 210, 1) | 0 Disabled | `AmdSocBl5AriPei` `0x9EA3B99` | Copied to field +0x21 of a module-local setup structure. Consumer not traced | Enabling it, together with SVM, gives a 208-byte rev-2 IVRS and an IOMMU at PCI `00:00.2` `1022:13e1`. With it disabled, AGESA never initializes the IOMMU (**source_claimed**, lorek123 `iommu-result.md:39-40, 83-90`) |
| Advanced › Memory Configuration › **Memory Clock** (`Setup` @ 215, 1) | 0 Auto | `PeiRamBootPei` `0x9EF457D` | Copied to field +4 of a local structure | Decides whether saved memory training is reused (**hypothesis**, from the module name) |

The `+6` in the table means the identical CBS hook function in each of the other six PEIMs listed above. Each copy is a separate record.

## Comparison with community findings

- **MTSistemi/bc250-bios-compare** at [`82d9a62`](https://github.com/MTSistemi/bc250-bios-compare/tree/82d9a62cca5f7e26ff9cc50aa83f88bbc350cd91), `README.md:256-261`, reports these `AmdSetup` offsets: CPB `0x004`, Downcore `0x007`, UMA `0x25F` (4 bytes), IOMMU `0x264`, IOMMU Page Table Format `0x265` and MemClock `0x316`. The decoded offsets agree on all six, with no disagreement.
  - The same lines report the values read from a running development board's efivarfs variable: CPB=1, Downcore=0, UMA=`0xFFFFFFFF`, IOMMU=`0xF`, MemClock=`0xFF`. They equal the values stored in this image.
  - Those are Auto or default values. Agreement shows that the layouts match. It does not show which image the board runs.
  - That project reports no `Setup`-varstore offsets.
  - It states its own limit: whether writing the variable has any effect is not verified.
- **lorek123/bc250-notes** at [`84ebdf7`](https://github.com/lorek123/bc250-notes/tree/84ebdf732e7215a1d7a7c847aa12a8a7842618cc) toggled **SVM Mode** and **IOMMU** together under Advanced › CPU Configuration on a modded P3.00 (`iommu-result.md:23-26`, `README.md:71`).
  - Those prompts are the `Setup` varstore questions at offsets 176 and 210. They are not the AMD CBS IOMMU at `AmdSetup` 612, whose stored value is Auto.
  - The report observes an IVRS table and an IOMMU at `00:00.2` (`iommu-result.md:83-90`). It never separates the two toggles.
  - Kept as `source_claimed`. This project has not reproduced it.

## Unknowns and negative results

- **Which IOMMU question takes effect.**
  - The CBS question feeds PCD token 0xD3 only when it is not Auto.
  - The `Setup` question reaches AGESA through a module-local structure whose consumers were not traced.
  - It is not established which of the two, or what combination, decides IVRS creation. Also unknown: the build default of token 0xD3, and the role of token 0x104, which the same DXE code checks.
- **UMA and memory clock.**
  - No IA32 code reads offsets 606, 607 or 790, except to copy them into IDS NV tables.
  - Their consumers are likely in x64 code (`CbsBaseDxe`, APCB update) or reached through indirect calls. Both are outside this method.
  - The memory-clock option labels (125 to 750 MHz) are not decoded as data rates.
- **PCD token names.** Tokens are numbers from this build's PCD database. Names such as an AGESA IOMMU PCD are not recovered.
- **Not found is not absent.** Data flow is flow-insensitive and follows direct calls only. Indirect calls (the hook tables, the AMI setup-data callback lists), esp-relative frames and x64 code are not followed.

## Workbench

Nothing in this ticket changes workbench behavior. Every record carries `workbench.may_change_simulated_state: false`, and the schema rejects `true` unless the effect is `measured`. A later integration needs four things:

1. Reviewed per-image records committed beside the bundled workbench profiles. They hold metadata only and no instruction bytes.
2. A UI that shows each question's chain and grades. A "consumed by firmware" badge must stay distinct from "effect on hardware".
3. A rule that simulated hardware state changes only from a `measured` record. Each `measured` record names a board fingerprint and its log artifacts, as in [EVIDENCE-CONTRACT.md](../../docs/EVIDENCE-CONTRACT.md).
4. The owning hardware tickets supply those measurements. For example, FW-004 covers IOMMU: IVRS present or absent, and `00:00.2` present or absent, with each IOMMU question toggled alone.

## Limits

- Derived from image files. This is not evidence that either image is installed on any board.
- The analysis is static only. No firmware was flashed, executed or emulated, and no SPI, SMU or PSP access was made. No vendor code or disassembly is committed. The synthetic tests in [`tests/test_setting_deps.py`](../../tests/test_setting_deps.py) use hand-assembled snippets.
- No rollback is needed: no device or image was modified.
