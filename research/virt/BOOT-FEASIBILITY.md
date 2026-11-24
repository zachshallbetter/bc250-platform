# BC-250 authentic boot: dependency graph and offline feasibility (P3.00)

**Status:** offline analysis. Ticket: [VIRT-004](https://github.com/zachshallbetter/bc250-platform/issues/101). Data: [`boot-feasibility.json`](boot-feasibility.json), validated by [`schemas/boot-feasibility.schema.json`](../../schemas/boot-feasibility.schema.json). Tests: [`tests/test_boot_feasibility.py`](../../tests/test_boot_feasibility.py).

**No ROM is claimed bootable, and no PSP or SMU firmware execution is claimed.** The schema fixes `rom_bootable_claimed`, `whole_boot_runnable` and `psp_or_smu_execution_claimed` to `false`. Two host PEIMs have run in a sandboxed emulator against device models. That is the only execution evidence here, and it says nothing about a whole boot or about hardware.

Full authentic boot remains undemonstrated. The current platform model lacks the early boot interfaces, the memory-training behavior and the APOB handoff needed by the host BIOS. Signed AMD payloads and the current execution policy constrain which stages can run. Whether a future model can reproduce the required inputs, outputs and failure behavior remains an open question.

## Graph

The PSP portion is the CAP-021 [boot-chain graph](../firmware/psp-boot-chain.json), with its stages, edges, unknown edges, artifacts and interfaces. It is referenced by path and SHA-256, not copied, and a test fails if the two drift. This report adds four stages:

| Stage | Parent | Artifact | Interfaces |
|---|---|---|---|
| `pei-nct6686d-init` | `host-agesa-pei` | `NCT6686DPeiInit`, IA-32 TE, SHA-256 `f648720f…5634` | Super I/O ports `0x2E/0x2F`; FCH LPC config `D14F3` `0x44/0x48/0x64` |
| `pei-fantuning` | `host-agesa-pei` | `FanTuningPei`, SHA-256 `7b4c4ccd…2db3`; Setup fixture `732220cb…69ee` | Super I/O ports; EC window at `0x0A20`; ACPI PM timer `0x408` |
| `sio-ec-program` | — | `SIO1_R` program, not acquired | EC pages the BIOS writes (hypothesis) |
| `linux-amdgpu-init` | — | `cyan_skillfish2_*` firmware, not acquired | GPU `1002:13fe`, BARs, IP discovery table (VIRT-002) |

The four new edges are `contains` ×2 (`code_found`), `fantuning-to-ec` (hypothesis) and `dxe-to-amdgpu` (hypothesis). The new explicit unknown edges are:

- the provider of FanTuningPei's notify PPI `9ca93627-…`;
- when the EC program starts relative to the PSP chain;
- the PEIM dispatch order.

These sit alongside CAP-021's five unknown edges.

## Feasibility

| Stage | Class | Reason | Next evidence |
|---|---|---|---|
| `onchip-bootrom` | unsupported | On-die code, not in the image | Physical boot trace only (PLAT-001/FW-001) |
| `psp-bootloader` | unsupported | PSP code; header undecodable; no PSP core model; executing PSP firmware is out of policy | Static header format; verifying key |
| `psp-secure-os` | unsupported | Signed PSP OS; out of policy | Host-side CPU/BIOS-PSP interface behavior from a capture |
| `smu-firmware-load` | unsupported | Signed SMU firmware for a reported Xtensa core; out of policy | Running SMU version and slot; responses only from `smu-model.json` |
| `abl-silicon-init` | unsupported | Current model lacks PSP-side ABL execution and a functional DRAM-training model. APCB evidence covers parsed data | APOB and memory-topology capture; CAP-022 token readers |
| `apob-handoff` | blocked | APOB exists only at run time | APOB capture or documented layout |
| `x86-reset-release` | blocked | Reset image expects PSP-placed, initialized DRAM at `0x9e02000` and AMD devices | VIRT-003 device spike; custom machine; APOB |
| `host-agesa-pei` | blocked | Needs SMU, PSP mailbox, data fabric and APOB models | VIRT-002 device models; notify-PPI provider |
| `host-agesa-dxe` | blocked | Needs a completed PEI; APCB readers are found statically, not executed | Virtual PEI completion, then isolated module runs |
| `pei-nct6686d-init` | **runnable (isolated)** | Exact module returned EFI_SUCCESS in 621 instructions; traces `19af9956…3f48` and `72d0d5e1…4dec` | SIO register read-back under an approved manifest |
| `pei-fantuning` | **runnable (isolated)** | Exact module and its notify callback completed in 19,365 instructions; trace `2ab36057…507b` | Notify-PPI provider; stored NVRAM Setup bytes; EC program |
| `sio-ec-program` | blocked | Image not acquired (FW-001) | OEM-authorized image or approved read-only acquisition |
| `linux-amdgpu-init` | unsupported | No amdgpu-class device in stock QEMU; passthrough excluded by the safety gate | VIRT-003 spike; IP discovery dump and BARs |

Every record carries artifact SHA-256s where the artifact is acquired, legal constraints, and the next evidence. Directory-entry hashes come from the committed reviewed export and are checked against it. No payload bytes are stored.

## Parsed is not executed

- **Evidence basis.** Each record has an `execution_evidence.basis`: `none`, `documented`, `parsed_metadata` or `emulated_instruction_trace`.
  - `instruction_level_proof: true` requires the emulated basis and at least one trace.
  - Any other basis forbids traces.
  - `runnable_isolated` requires proof.
- **Parsed artifacts.** The BIOS profile, menus, defaults and NVRAM (CAP-016), the APCB decode (CAP-022), the setting consumers (CAP-018) and the PSP directory (CAP-017) are listed as `parsed_artifacts` with `executed: false`, and the schema fixes that value.
- **Authentic gate.** A trace must name a project source, the emulator and the SHA-256 of the executed payload. The test's gate also requires that payload to equal an acquired artifact of the same stage.
- **Simulator events are rejected.** The test puts each workbench `boot_stage_modeled` event, a literal synthetic `firmware_ready` event, and a disguised trace built from the simulator's own `trace_sha256` into three stages. All of them are rejected.
- **No PSP/SMU runnable stage.** A test checks that no PSP or SMU stage is runnable or claims proof.

## Acceptance (VIRT-004)

| Criterion | Evidence |
|---|---|
| Dependency graph links each stage to an exact artifact/source and hardware-facing interface, including explicit unknown edges | CAP-021 graph plus 4 extension stages, 4 edges and 3 unknown edges. Tests check that every stage has artifacts and interfaces, that the combined graph is acyclic, and that every edge and unknown edge resolves |
| Offline feasibility report lists runnable, blocked and unsupported stages with reasons, hashes, legal constraints and next evidence | 13 records: 2 runnable (isolated), 5 blocked, 6 unsupported, each with all required fields |
| Parsed ROM/menu/default kept distinct from executed code; synthetic `firmware_ready` cannot pass an authentic gate | Schema rules on basis, proof and traces; `parsed_artifacts.executed: false`; gate tests |
| No ROM bootability or PSP/SMU execution claim without instruction-level proof | Constant `false` flags; PSP/SMU stages unsupported, without proof |

## Limits

- The classifications apply to the P3.00 images only.
- "Runnable (isolated)" means one module against declared models. Device answers are model assumptions (VIRT-011/012).
- Blocked stages name what is missing. They are not promises that the stage becomes runnable once it is supplied.
