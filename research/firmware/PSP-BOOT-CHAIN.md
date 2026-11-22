# BC-250 PSP boot chain: source-qualified stage graph

**Status:** model built offline from P3.00 image metadata and pinned public sources. Ticket: [CAP-021](https://github.com/zachshallbetter/bc250-platform/issues/109). Data: [`psp-boot-chain.json`](psp-boot-chain.json), validated by [`schemas/psp-boot-chain.schema.json`](../../schemas/psp-boot-chain.schema.json) and [`tests/test_psp_boot_chain.py`](../../tests/test_psp_boot_chain.py).

**This boot order has not been observed on a BC-250.** Every stage has status `modeled_unverified`. The document fixes `ordering_observed_on_board` and `board_physically_validated` to `false`, and the schema rejects any other value. Board observation belongs to PLAT-001 and FW-001. No firmware was executed, decoded, decrypted or signature-checked for this model. It stores no entry bytes, keys or key ids.

## Inputs and grades

| Source id | What it contributes | Pin |
|---|---|---|
| `coreboot-psp-doc` | AMD PSP integration guide: entry roles and the few order statements used here | coreboot `962344e`, `Documentation/soc/amd/psp_integration.md`, sha256 `914fbdd5…` |
| `coreboot-psp-types` | Numeric type names (`enum amd_fw_type`) | coreboot `962344e`, `psp_directory.h`, sha256 `2053a745…` (same as PR #96 `amd-psp-types`) |
| `psptool-file` | PSPTool type labels | PSPTool `bf7f6bd`, `psptool/file.py`, sha256 `fd23624b…` |
| `bios-p3-findings` | EFS, directory offsets, entry types, volumes, module names | [BIOS-P3.00.md](BIOS-P3.00.md) at `c96f7ab` |
| `cap017-directory` | Per-entry offsets, sizes, header flags and versions, plus a PSPTool run | [CAP-017 / PR #97](https://github.com/zachshallbetter/bc250-platform/pull/97) at `8d4cd77`, unmerged |
| `pr96-registry`, `pr96-consumer-trace` | Artifact and edge ids; APCB reader disassembly traces | [PR #96](https://github.com/zachshallbetter/bc250-platform/pull/96) at `8e0513e`, draft, cited by id and not edited |
| `core-unlock-pei` | Community report of a PEI SMU-service dependency | via PR #96 edge `pei-reset-enumeration` |
| `uefi-pi-spec` | Generic SEC → PEI → DXE order | PI 1.8, not re-read in this pass |

Each edge and each stage-to-entry attachment carries one grade:

- `code_found`: static analysis found code in the image that performs the step.
- `documented`: a pinned public document states it, usually for AMD families in general.
- `source_claimed`: only a tool's type table or a community report states it.
- `hypothesis`: this model infers it from names or structure.

Entry roles are always recorded as `role_claim` with `kind: source_claim`. Nothing here confirms them for the Robin APU.

## Stages

| Stage | Entries used (grade) | Predecessors → successors |
|---|---|---|
| `onchip-bootrom` | none (on-die). Reads the EFS at `0x820000` and `$PSP` at `0x8e0000` | — → `psp-bootloader` |
| `psp-bootloader` | `0x01` (documented, header UNKNOWN); `0x50` key DB (hypothesis) | `onchip-bootrom` → `psp-secure-os`, `smu-firmware-load`, `abl-silicon-init` |
| `psp-secure-os` | `0x02`, `0x28` (documented); `0x45`, `0x51`, `0x24` (hypothesis) | `psp-bootloader` → `host-agesa-pei` |
| `smu-firmware-load` | `0x08`, `0x12` (documented as SMU firmware; loader and timing UNKNOWN) | `psp-bootloader` → `host-agesa-pei` |
| `abl-silicon-init` | `0x30`–`0x34` (documented); `0x63` APOB NV (documented, erased); `0x4f` UMC (hypothesis); `$BHD 0x60` APCB (hypothesis) | `psp-bootloader` → `apob-handoff`, `x86-reset-release` |
| `apob-handoff` | `$BHD 0x61` (documented; no flash location) | `abl-silicon-init` → `host-agesa-pei` |
| `x86-reset-release` | `$BHD 0x62` (documented) | `abl-silicon-init` → `host-agesa-pei` |
| `host-agesa-pei` | host PEIMs `AmiAgesaPei`, `AmdPspPeiV2`, `AmdMemAm4Pei`, `AmdNbioSmuV10Pei`, `CbsBasePei` | four predecessors → `host-agesa-dxe` |
| `host-agesa-dxe` | `$BHD 0x60` (code_found: PR #96 traces `apcb-dxe`, `apcb-smm`, `apcb-ami`) and DXE/SMM PSP, SMU and AGESA modules | `host-agesa-pei` → — |

Four entries are deliberately left out of every stage, each with a reason: `0x09` and `0x13` (secure debug), `0x20` (name only) and `0x44` (role unknown).

Each stage also records:

- `artifacts`: the exact thing behind the stage. That is a directory entry id, a UEFI module name, the on-die ROM or the run-time APOB buffer, with `in_image` saying whether it is in the flash image.
- `interfaces`: the hardware-facing interfaces it uses, each graded separately. Examples are SPI reads at the EFS probe addresses, PSP SRAM, the CPU/BIOS-PSP registers, the APU memory interface, the APOB buffer in DRAM and x86 reset release. Only the host APCB read through the BHD lookup is `code_found`. The SMU load path and the host-side PSP and SMU interfaces are `hypothesis`.
- `authentic_gate`: what would prove the stage ran on real silicon. PSP and SMU stages require an `instruction_level_trace`; x86 stages also accept a `board_boot_log`. Every gate in this file has `satisfied: false`, no observations, and `current_basis: parsed_image_metadata_and_documentation`. The schema accepts an observation only with `origin: physical_observation`, a board revision, the firmware image sha256 and a log sha256. A gate marked satisfied must have at least one observation.

`unknown_edges` lists, outside the ordered graph, the links no source settles:

- secure OS vs ABL, secure OS vs SMU load, and SMU load vs ABL (all `boot-order-siblings`);
- which SMU entry is loaded (`smu-pair`);
- which key verifies the boot loader (`bootloader-key`).

Unknown edges never imply an order.

## Edges

| Edge | Grade | Basis |
|---|---|---|
| `rom-to-bootloader` | documented | Guide lines 24–32, 144–145. `0xff820000` is a listed EFS probe address, matching the image's EFS at flash `0x820000` |
| `bootloader-to-secure-os` | documented | The secure OS overwrites the boot loader in SRAM (lines 147–149) |
| `bootloader-to-smu-load` | hypothesis | SMU firmware is in the PSP directory. No pinned source names its loader or timing |
| `bootloader-to-abl` | hypothesis | The PSP runs the ABLs (lines 201–205). Which PSP stage dispatches them is not stated |
| `abl-to-apob` | hypothesis | Inferred from the name "AGESA PSP Output Block" and the documented ABL replay of the NV copy |
| `abl-to-reset-release` | documented | ABLs run before the main cores leave reset. The PSP places the reset image where the x86 starts (lines 201–205, 383–384) |
| `reset-to-pei` | documented | PI SEC → PEI. The `0x62` range (`0xe02000`, `0x1fe000` bytes) lies inside the PEI/recovery volume at `0xe00000` |
| `apob-to-pei` | hypothesis | Host AGESA PEI reading the APOB is inferred from module names. No read site is traced |
| `secure-os-to-host-psp` | hypothesis | Guide line 153 documents the CPU/BIOS-PSP interface. Host modules using it is inferred from their names |
| `smu-to-pei` | source_claimed | A community author reports a PEI dependency on a ready SMU service, on their modified board only |
| `pei-to-dxe` | documented | PI PEI → DXE. The image has separate PEI and DXE volumes |

The only `code_found` evidence is the host APCB reader code from PR #96. Every PSP-side step is `documented` at best, and the guide covers AMD families in general.

## UNKNOWN entries and discrepancies

All 19 `$PSP` payloads have `content_status: UNKNOWN`. 17 carry a signed header flag, five ABLs are flagged compressed, none is flagged encrypted, and type `0x01` has no parseable header. These are header flags, not checks this project performed. CAP-017's PSPTool run reports 15 signatures verified against keys found in the image, which is not a factory trust anchor. The schema enforces both rules: an entry with a signed flag, or with an UNKNOWN header, must have `content_status: UNKNOWN`.

| Discrepancy | Claims | Effect on the model |
|---|---|---|
| `bootloader-header` | Extractor 0.2 keeps `0x01` and rejects its header (size `0xd1fea445`). PSPTool drops the entry for the same reason, in CAP-017's run and in PR #96's | Stage kept; image version, signing and format UNKNOWN |
| `bootloader-key` | The guide says type `0x00` verifies the boot loader. P3.00 has no `0x00` | Verifying key UNKNOWN; `0x50` is a name-only candidate |
| `boot-order-siblings` | The guide orders secure OS after the boot loader and ABLs before x86 release. It does not order secure OS, SMU load and ABLs against each other | The three stages have no edges among them; a test enforces this |
| `smu-pair` | `0x08` and `0x12` share version `0.58.6.0` and key id but differ in bytes; `0x12` is mostly zero | Running SMU image UNKNOWN (CAP-020) |
| `type-0x24-name` | Guide: security policy. coreboot header and PSPTool: `SEC_GASKET` | Secure-OS attachment is a hypothesis |
| `type-0x44-slot` | PSPTool: one 528-byte wrapper. CAP-017: three signed files filling the 26,128-byte slot. coreboot names it `USB_PHY`, PSPTool `FW_XHCI` | Unassigned |
| `type-0x63-name` | Guide and PSPTool: APOB NV copy (APCB backup is `0x68`). PR #96 artifact `apcb-backup` calls `0x63` an APCB backup | Model follows the guide. PR #96's label is left for its owner |

## How the synthetic boot model cites this graph

`simulate()` in `apps/bc250-cloud/python/server.py` reads a copy of this file at `apps/bc250-cloud/python/data/psp-boot-chain.json`, because the Docker image only contains that folder. `tests/test_psp_boot_chain.py` keeps the copy byte-identical to the research file. The fictional `firmware_fixture_ready`, `sio_fixture_ready`, `training_fixture_completed` and `apu_ready` events are gone.

1. **Load and fail closed.** At import, `load_boot_chain()` runs stdlib-only checks; full schema validation runs in the repository tests. The server refuses to start in any of these cases:
   - `ordering_observed_on_board` or `board_physically_validated` is not `false`;
   - a stage status is not `modeled_unverified`;
   - any authentic gate is satisfied;
   - an edge cites an unknown stage, has an unsupported grade or has no source;
   - the graph has a cycle;
   - the fixed tick plan would contradict an edge.
2. **Report stages by tick.** Once modeled power-good is reached, stages are reported in topological order, with ties broken by tick and then stage id:
   - tick 2: `onchip-bootrom`, `psp-bootloader`, `psp-secure-os`, `smu-firmware-load`;
   - tick 4: `abl-silicon-init`, after the fan model at tick 3;
   - tick 5: `apob-handoff`, `x86-reset-release`, `host-agesa-pei`, `host-agesa-dxe`.

   Each is a `U25 boot_stage_modeled` event. Ticks remain a fictional sequence counter.
3. **What each event carries.** The `boot_chain` object holds:
   - `stage`, `status: modeled_unverified` and the graded `entries`, `artifacts` and `interfaces`;
   - `incoming_edges`, each with grade and sources, plus `weakest_incoming_grade`;
   - `unknown_edges` and `unknown_entries`, the entries with UNKNOWN content or header;
   - `authentic_gate_satisfied: false` and `authentic_gate_requires`.
4. **Arbitrary order.** `psp-secure-os`, `smu-firmware-load` and `abl-silicon-init` add `order_among_siblings: arbitrary`. Their placement at ticks 2 and 4 is one order the graph allows, not a finding.
5. **Fault injection.** `memory_training_failure` emits `training_failed` citing `abl-silicon-init` with `status: synthetic_fault_injected`, and no later stage is reported.
6. **Outside the graph.** The Super I/O program is not part of this graph and is reported as `sio_program_not_modeled`. Flash identity, power-good, fan, watchdog and `io_fixture_enumerated` keep their earlier events. CAP-020 owns SMU behavior after load.
7. **Response provenance.** `source_reference.boot_chain_model` records the copy's path, its SHA-256, `CAP-021` and `ordering_observed_on_board: false`. `model_version` is `python-control-v0.2`, which marks this event vocabulary. A new limitation says stage order is modeled, never observed.

A simulator event can never satisfy an `authentic_gate`. `tests/test_psp_boot_chain.py` places every `boot_stage_modeled` event from `simulate({"scenario": "nominal_boot"})`, a literal synthetic `firmware_ready` event and relabelled variants into every stage's gate, and the schema rejects them all. A second test checks that no scenario emits an event claiming a satisfied gate.

## Use by VIRT-004

[VIRT-004](https://github.com/zachshallbetter/bc250-platform/issues/101) should consume this file directly as the PSP portion of its boot-dependency graph: the same stage ids, schema and grades, not a second format. This file does not edit VIRT-004.

| VIRT-004 acceptance item | Covered here | Left to VIRT-004 |
|---|---|---|
| Each boot stage linked to an exact artifact/source and hardware-facing interface, with explicit unknown edges | PSP, SMU-load, ABL, APOB and reset-release stages, plus host PEI/DXE at module level: `artifacts`, `interfaces`, `unknown_edges` | Stages beyond this graph: x86 microcode and CPU init detail, VBIOS/GOP, Super I/O (CAP-019), SMU runtime (CAP-020), and the Robin device contract from VIRT-002 |
| Offline feasibility report: runnable, blocked and unsupported stages, with reasons, hashes, legal constraints and next evidence | Inputs only: per-stage `authentic_gate.required_evidence`, UNKNOWN entries and discrepancies | The runnable/blocked/unsupported classification, the QEMU feasibility analysis, legal and reproduction constraints, and the report itself |
| Parsed ROM/menu/default distinguished from execution; synthetic `firmware_ready` cannot pass an authentic-boot gate | For the PSP chain: `current_basis` is fixed to parsed metadata and documentation, the gate tests above, and simulator events that carry `authentic_gate_satisfied: false` | The same distinction for BIOS menus and defaults (PR #91) and for any QEMU run |
| No claim of ROM bootability or PSP/SMU execution without instruction-level proof | `ordering_observed_on_board: false`, every gate unsatisfied, and PSP/SMU gates require `instruction_level_trace` | Keeping that rule in VIRT-004's own report and any emulator output |

## Reproduce

1. Fetch the three pinned public files at the URLs in `sources` and compare their sha256. Check each cited line range against the claim text.
2. Compare entry offsets, sizes and header fields with CAP-017's table (`PSP-DIRECTORY-P3.00.md` at `8d4cd77`). Once CAP-017 lands, compare them with `amd_layout` in a profile from `tools/bios_profile.py`, extractor 0.2.
3. Run `python -m unittest discover -s tests` with `requirements-dev.txt` installed. The CAP-021 tests use only the committed JSON and a synthetic fixture. They check:

- schema validity, acyclicity with a single root, and a source and grade on every edge;
- stage neighbours against edges, and per-stage artifacts and interfaces;
- explicit unknown edges for every unordered pair;
- coverage of every P3.00 directory entry, and UNKNOWN status for undecoded payloads;
- that no simulator or parsed-metadata event can satisfy an authentic-boot gate;
- the absence of byte or key material.

## Limits and follow-ups

- Only the P3.00 pair is covered. The model is not evidence that either image is installed on any board.
- Roles and order come from AMD-family documentation and tool tables, not from Robin-specific documentation or execution traces.
- When CAP-017 merges, re-derive the entry metadata from the profiler output instead of the pinned document. The JSON's `header.source` field marks every value that will need it.
- The PSP-side APCB reader, the APOB read sites in host PEI, the SMU loader and the boot loader header format are all open. Static work could close some of them. Order needs a physical boot trace (PLAT-001/FW-001).
