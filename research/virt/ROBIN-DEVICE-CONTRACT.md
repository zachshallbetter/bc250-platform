# BC-250 Robin APU (U25): provenance-graded virtual-device contract

[VIRT-007 acquisition evidence](ROBIN-ACQUISITION.md) provides later community observations and an offline ROM comparison. The contract below retains its v0.1.0 provenance and commissioned-board validation scope.

**Status:** contract v0.1.0, offline research only. Ticket: [VIRT-002](https://github.com/zachshallbetter/bc250-platform/issues/99). Data: [`robin-device-contract.json`](robin-device-contract.json), validated by [`schemas/virtual-device-contract.schema.json`](../../schemas/virtual-device-contract.schema.json). Sample fixture: [`fixtures/virtual-device-contract.example.json`](../../fixtures/virtual-device-contract.example.json). Tests: [`tests/test_virtual_device_contract.py`](../../tests/test_virtual_device_contract.py).

**No field has been observed on a board by this project.** The schema fixes `physical_silicon_verified`, `bios_version_verified` and `fuse_state_verified` to `false`, and the classification to `unverified` / `not_assessed` / L0. The contract defines no PCI, CPUID or register behavior beyond what its cited sources state.

## How a field is recorded

Each of the 30 fields carries:

- `value`, which is null when the status is `unknown` or `conflict`;
- `claims`: every claim, each with source id, locator (line or record), evidence level and applicability (`scope` plus an explicit `condition`);
- `status`: `single_source`, `agreeing_sources`, `conflict` or `unknown`;
- `missing_observation`: the physical capture that would confirm the field. It is required for every field that lacks a project observation, which today is all of them.

Evidence levels:

| Level | Meaning |
|---|---|
| `project_physical_observation` | Seen by this project on a fingerprinted board. None yet |
| `project_reproduced` | Reproduced offline from this project's images or CAD |
| `upstream_source` | Pinned upstream code or docs. Applies only under its stated condition |
| `community_observation` | Reported from one community board; not reproduced and not tied to this project's board |
| `cad_source_claim` | GenCAD statement |
| `inferred` | Derived by this contract from other claims |
| `unknown` | No usable claim |

**Conflict rule.** Every claim is kept. A value is set only when the claims agree or a single claim applies. A physical observation never deletes a CAD or community claim. An upstream claim counts only once its condition is shown to hold for this board. The display precedence never selects between disagreeing claims.

**IDs and addresses.** A field marked `is_identifier` with a non-null value must cite at least one claim, or be `synthetic_test_only`. An identifier with no known value (for example the GPU BARs) stays null and lists the capture that would supply it. Synthetic test values are allowed only in a document with `synthetic_fixture: true`. A test also checks that every hex value in a field appears in one of its claims.

## Sources (pinned)

- **Linux** `torvalds/linux@4843f68`: `amdgpu_drv.c`, `amdgpu_device.c`, `amdgpu_discovery.c`, `gfx_v10_0.c`, `sdma_v5_0.c`, `hwmon/k10temp.c` and `include/linux/pci_ids.h`. Each is recorded with its SHA-256 and byte count. These are the same pin and hashes PR #96 uses where they overlap.
- **QEMU** `qemu/qemu@8f66cb7`: `target/i386/cpu.c`, `hw/i386/amd_iommu.c`, `hw/display/ati_int.h`, plus the full tree listing (12,449 paths, not truncated), used to show which device models exist.
- **Community:** `lorek123/bc250-notes@84ebdf7`, `README.md` and `iommu-result.md`. This is one board, with IOMMU enabled in BIOS for the PCI listing.
- **Project:** the [Robin dossier](../chips/amd-robin-apu.md), the [PSP boot chain](../firmware/psp-boot-chain.json) (CAP-021), the [SMU model](../firmware/smu-model.json) (CAP-020), the [PSP directory](../firmware/PSP-DIRECTORY-P3.00.md) (CAP-017), and PR #96's registry at `afce839`, cited by id and not edited.

## Findings that shape the model

- **IP versions are not in the Linux source for this part.** For device `0x13fe`/`0x143f` (`AMD_APU_IS_CYAN_SKILLFISH2`, `amdgpu_device.c:1548-1551`), amdgpu reads IP versions from the device's discovery table at run time (`amdgpu_discovery.c:3660-3669`). The hard-coded GC 10.1.3, UVD 2.0.3 and MP1 11.0.8 list (lines 3671-3689) applies only to non-Skillfish2 parts.
  - The contract keeps those values as claims with a non-applicable condition.
  - It sets GC 10.1.3 from the community's "gfx1013" statement.
  - It leaves UVD and MP1 as unknown until a discovery dump exists.
- **CPU family and model are inferred, not observed.** Linux labels family `0x17` model `0x47` "Cyan Skillfish" (`k10temp.c:479-489`), and the community note calls the board Cyan Skillfish. No CPUID dump is pinned.
- **The PCI topology comes from one community listing.** It reports:
  - GPU `01:00.0 1002:13fe`, GPU audio `01:00.1 1002:13ff`, CCP/PSP `01:00.2 1022:143e`;
  - IOMMU `00:00.2 1022:13e1`, present only with IOMMU enabled;
  - root-complex bridges and data-fabric functions by BDF, without numeric IDs.

  The data-fabric ID `0x13f3` is only a candidate, inferred from a macro name (`17H_M40H_DF_F3`), and is not adopted as a value.
- **Conflicts are preserved.** The community note gives both "RDNA 1.5-class" and "PS5 Oberon … RDNA 2". The CAD says "AMD ROBIN". The die identity therefore has status `conflict`. Fuse and harvest statements ("cores masked, not fused") are kept as claims, but the value stays null.

## QEMU reconciliation matrix

| Surface | Fields | Stock QEMU at `8f66cb7` | Status | Physical capture needed |
|---|---|---|---|---|
| x86 CPU | `cpu.*` (incl. microcode) | `EPYC-Rome` is family 23, model 49, stepping 0 (`cpu.c:6764-6769`). Family/model/stepping are overridable properties (`cpu.c:11012-11018`) | stock model differs | CPUID dump |
| Root complex, data fabric | `pci.host_bridges`, `pci.data_fabric` | Only Intel MCH/ICH9 machines (`hw/pci-host/q35.c`) | custom device | Config-space capture |
| IOMMU | `pci.iommu`, `iommu.*` | `amd-iommu` exists with device ID `0x1419` (`amd_iommu.c:2848-2861`); the community reports `0x13e1` | stock model differs | lspci and native IVRS |
| GPU and IP blocks | `pci.gpu`, `gpu.*` | No amdgpu-class device. The only ATI models are Rage128 Pro `0x5046` and Radeon RV100 `0x5159` (`ati_int.h:29-32`) | custom device | lspci -vv, BARs, discovery dump, firmware-load log |
| GPU audio | `pci.gpu_audio` | No matching model | custom device | lspci |
| PSP/CCP and boot chain | `pci.ccp_psp`, `firmware.psp_boot_chain` | No PSP/CCP model. QEMU starts x86 from a firmware image with no PSP stage | custom device | lspci; boot trace (PLAT-001/FW-001) |
| SMU mailbox | `gpu.mp1_smu_version`, `firmware.smu_image_version` | No SMU model | custom device | Discovery dump, driver-reported SMU version |
| ACPI | `acpi.table_set`, `iommu.mmio_base` | QEMU generates its own tables (`hw/i386/acpi-build.c`) | stock model differs | Native table dump with BIOS hash |
| Silicon identity, stepping, fuses, installed BIOS | `silicon.*`, `firmware.bios_version_installed` | Not an emulation question | physical capture | Marking photo, CPUID, vendor data |
| FCH (SU1) | `pci.fch_functions` | Generic or Intel models (`lpc_ich9.c`, `ahci.c`, `hcd-xhci-pci.c`) | out of scope (needs an SU1 contract) | lspci |

No surface is `stock_model_matches`. VFIO passthrough exists in QEMU (`hw/vfio/pci.c`) but is excluded by the VIRT safety gate. LLVM's gfx1013 target says nothing about emulation.

## Minimum viable device surface

These are the fields a virtual Robin must define, or must explicitly mark absent, before any firmware or driver path can be exercised:

- `cpu.family_model`
- `pci.gpu`
- `gpu.ip_discovery_table`
- `gpu.bars`
- `pci.ccp_psp`
- `gpu.mp1_smu_version`
- `pci.iommu`, only for the IOMMU-enabled configuration
- `acpi.table_set`

Of these, `gpu.ip_discovery_table`, `gpu.bars` and `gpu.mp1_smu_version` are entirely unknown today. VIRT-004 consumes this contract together with the CAP-021 boot-chain graph.

## Acceptance (VIRT-002)

| Criterion | Evidence |
|---|---|
| Versioned contract with per-field value, source URI/revision, evidence level, applicability and missing observation | `contract_version` 0.1.0; the schema requires each element; tests validate the contract |
| All IDs/addresses cited or marked synthetic test-only; sample fixture validates | The `is_identifier` rule in the schema; the hex-in-claims test; the fixture uses `0xffff`/`0xfffe` under `synthetic_fixture: true` |
| Reconciliation matrix: stock QEMU, custom devices, physical captures | `qemu_reconciliation` (10 rows, every field covered) and the table above |
| Silicon, BIOS-version and fuse claims stay unverified | Constant `false` flags; null values with `unknown`/`conflict` status for stepping, fuses, installed BIOS and die identity |

## Limits

- Community data comes from one board with a modded P3.00 BIOS whose image hash isn't given, so it can't be matched to this project's P3.00 images.
- The QEMU column describes the pinned source tree, not a configured or running machine.
- The FCH (SU1) and memory (GDDR6/UMA) surfaces need their own contracts.
