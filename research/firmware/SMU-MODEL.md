# BC-250 SMU behavior model: sources, findings and disagreements

**Status:** source analysis only. Nothing here was sent to, read from or measured on a BC-250. No SMU message, mailbox register, SMN address or firmware image was accessed or executed by this project for this work. Every record in [`smu-model.json`](smu-model.json) is `origin: derived_analysis`, `verification: unverified`, and the file declares `hardware_access: none` and `power_behavior_verified: false`; [`schemas/smu-model.schema.json`](../../schemas/smu-model.schema.json) rejects any other value. Ticket: [CAP-020](https://github.com/zachshallbetter/bc250-platform/issues/108). Depends on [CAP-017](https://github.com/zachshallbetter/bc250-platform/issues/93) for the entry inventory.

## What the model holds

| Section | Records | What each record carries |
|---|---|---|
| `firmware_entries` | 2 | P3.00 PSP entries `0x08` and `0x12`: offset, size, entry SHA-256, header version, PR #96 registry `artifact_id` |
| `interfaces` | 9 | amdgpu MP1 mailbox, community queues 0 to 6, PSP-to-SMU boot interface |
| `messages` | 333 | Queue, id, names per source, kernel mapping, argument and response shape, effect and its basis, hazards, whether a synthetic response may be modeled |
| `response_codes` | 6 | `0x01`, `0xFF`, `0xFE`, `0xFD`, `0xFC` from the kernel header, and `0x00` (no answer yet) |
| `features` | 37 | Named SMU 11.8 feature bits; state always `unknown` |
| `clock_domains` | 9 | Units, driver-enforced range where one exists, messages that touch it |
| `power_states` | 6 | CPU `_PSS`, SMU core P-state messages, GFX driver levels, SoC DPM reads, DF P-states, S3 |
| `limits` | 9 | Driver ranges, VID encoding, community operator limits, unknown PPT/STAPM/TDC/EDC values, core count |
| `telemetry` | 20 | `SmuMetricsTable_t` fields with width and units |
| `disagreements` | 12 | Conflicting positions kept side by side |

Every record has at least one claim: `source`, `locator` (line, row, offset or JSON path), `grade`, `statement`, and `raw` where the literal text matters. Grades:

| Grade | Meaning here | Allowed source kind |
|---|---|---|
| `code_found` | In pinned source code read for this model, at the cited line | `driver_source` |
| `documented` | In a pinned written record that is not code: this project's offline image records | `project_record` |
| `source_claimed` | Reported by an external author (reverse-engineering table, one-board observation); not reproduced here | community sources |
| `hypothesis` | Inferred by this model; no source states it | `this-model` only |

The tests enforce that pairing. In the current model, 161 claims are `code_found`, 9 `documented`, 480 `source_claimed`, 5 `hypothesis`. No grade above `source_claimed` exists for board behavior, because nothing has been reproduced on a board.

## Sources

| Id | Source | Pin |
|---|---|---|
| `linux-*` (7 files) | Linux amdgpu: `cyan_skillfish_ppt.c`, `smu_v11_8_ppsmc.h`, `smu_v11_8_pmfw.h`, `smu11_driver_if_cyan_skillfish.h`, `smu_v11_0.c`, `smu_cmn.c`, `mp_11_0_offset.h` | torvalds/linux [`4843f68`](https://github.com/torvalds/linux/tree/4843f6873f7c4835e62f2c73ba0fd538e57a2f22), SHA-256 per file in the model |
| `smu-re-*` | bc250-collective/amd_smu_reverse_engineering: `README.md`, `smu_fw/README.md`, `tables/known_messages_smu_fw_robin_5.txt` | [`3f47768`](https://github.com/bc250-collective/amd_smu_reverse_engineering/tree/3f47768eace8ad8ad86c480a55637d14467cffcd) |
| `lorek-*` | lorek123/bc250-notes: SMU reverse plan, P-state result, phase 0 baseline, 2026-09 status, `SSDT-PST.dsl` | [`84ebdf7`](https://github.com/lorek123/bc250-notes/tree/84ebdf732e7215a1d7a7c847aa12a8a7842618cc) |
| `bios-p300-findings` | [BIOS-P3.00.md](BIOS-P3.00.md) | `621cf60` |
| `cap017-psp-directory` | CAP-017 `research/firmware/PSP-DIRECTORY-P3.00.md` (unmerged branch) | `8cd5930` |
| `pr96-registry` | Draft PR #96 `research/firmware/registry.json`, linked by `artifact_id` only | `8e0513e` |

`smu-re-readme` and `linux-cyan-skillfish-ppt` have the same SHA-256 as the PR #96 registry recorded for them, so both lanes read the same bytes. The community repository also ships BIOS archives and SMU images; this project did not open them and the model contains no firmware bytes, handler addresses or disassembly. Community symbol names are copied as written; a few embed a data address (`q3_0x34_return_DAT_00015778`). The one table entry whose name is a handler address is recorded as "Missing Function (handler address omitted)".

CAP-017 has not landed on `main`. Until it does, the P3.00 offsets come from its branch document and the PR #96 registry, which agree: `0x08` at `0x8ff000`, `0x12` at `0x93f700`, both `0x40200` bytes, both version `0.58.6.0`, same key id, different bytes.

## Findings

**Mailbox.** amdgpu talks to the SMU through one message register (`C2PMSG_66`), one argument register (`C2PMSG_82`) and one response register (`C2PMSG_90`), polling until the response is nonzero, with a timeout of `usec_timeout * 20` (`code_found`). The community library uses five queues at SMN addresses reached through PCI config `0xB8`/`0xBC` (`source_claimed`). Q0's addresses equal `0x03B10000 + 4 × {0x282, 0x29a, 0x292}`, the driver's three registers if the MP1 SMN base is `0x03B10000`. That would make amdgpu and Q0 one mailbox, which fits the community's race warning. It stays `hypothesis`: the base was not read from IP discovery.

**Messages the driver uses.** The kernel defines 40 Q0 ids (37 named, three reserved) and maps 11 for Cyan Skillfish. Argument and response shapes come from code for nine of them: version and interface queries, the driver-table address pair, both table transfers (`(argument << 16) | table_id`, only `SMU_METRICS` mapped), `RequestGfxclk` in MHz within 1000 to 2000, `ForceGfxVid` with `vid = (1550 − mV) × 160 / 1000` for 700 to 1129 mV, and `UnforceGfxVid`. `GetEnabledSmuFeatures` is mapped, but the driver never sends it: `cyan_skillfish_get_enabled_mask` sets every bit itself (`linux-cyan-skillfish-ppt` lines 569 to 578).

**Messages from the community table.** 333 message records: 62 in Q0, 17 in Q1, 49 in Q2, 169 in Q3, 21 in Q4, 4 in Q5, 3 in Q6, 8 PSPSMC. 92 are reserved or have no handler. Effects follow a stated basis: kernel use, kernel name, community observation, a verb in the community symbol (`set`, `force`, `get`, `query`…), or `none` (158 records stay `unknown`). Only 14 messages carry `simulator_response: source_defined`; every other response is `unmodeled`.

**Hazards (community reports, not tested here).** 55 messages are flagged `reported_hang` (all of Q4 and Q2 `0x11` and up hung one board's SMU until reboot); Q3 `0x98` is `arbitrary_smn_write` (writes `0xFF` to the SMN address in ARG0, argument 0 hangs); Q3 `0x27` to `0x2F` are `gated_secure_access`. The schema forbids a modeled response for any of them.

**Power states.** There is no firmware-sourced CPU P-state table. The eight-state `_PSS` (3200 to 800 MHz) is a community-written ACPI override; stock tables carry no `_PSS` (`source_claimed`). GFX shows three driver levels (1000, current or boot clock, 2000). SoC DPM values come from one board's indexed reads, and their domain assignment is the author's guess. DF P-state and S3 messages exist in the kernel header but are unused.

**Clocks and limits.** Units come from the metrics struct (MHz, mW, mV, mA, centi-°C). The driver enforces only GFXCLK 1000 to 2000 MHz and VDDC 700 to 1129 mV. It reports FCLK from `MemclkFrequency` and every non-GFX clock as min = max = current. The PPT, STAPM, TDC and EDC features exist (bits 34, 35, 27, 30), but no pinned source gives a value. Community operator limits (CPU VID ≤ 1.325 V, stop at 95 °C) are recorded as `operator_guideline`, not as firmware limits.

## Disagreements

Each one is a record in `disagreements` with every position kept. None is settled by preferring one source.

| Id | Topic | Status |
|---|---|---|
| `dis.version_notation` | "88.6.0", `0x00580600`, `0.58.6.0`, "v88.7.1", `0.58.7.1` | Explained by arithmetic, kept as hypothesis: the kernel prints version bytes in decimal and the PSP header form prints them in hex, so 88.6.0 and 0.58.6.0 are both `0x00580600`. Nothing shows the board's reply came from the P3.00 `0x08` slot |
| `dis.table_firmware_build` | The community table is for Robin 5.00 (`0.58.7.1`), not P3.00 (`0.58.6.0`) | Unresolved. The README's BIOS 3.0 example has different handler addresses for ids `0x03` to `0x05`, and the repository has no v3 file. P3.00 ids are inferred from another build |
| `dis.q0_0x2e` | Kernel `InitiateGcRsmuSoftReset = 0x2E` vs. no handler in 0.58.7.1 | Unresolved; the model sets the effect to `unknown`, not `reserved` |
| `dis.queue_count` | Five queues (community library, notes) vs. seven dispatch tables; Q4 "~11 commands" vs. 17 handlers | Unresolved |
| `dis.secure_group` | Notes list `0x27, 0x2A–0x2F` ("six", which lists seven); the table also marks `0x28`, `0x29` | Unresolved; all nine flagged |
| `dis.q2_transfer_hang` | Q2 `0x11`/`0x12` share the table-transfer handlers, yet Q2 `0x11+` hung a board | Unresolved |
| `dis.encryption` | 2026-06 "AES-encrypted" vs. 2026-09 "plaintext Xtensa" by the same author; CAP-017 lists no encrypted flag | Superseded by the later source |
| `dis.second_smu_slot` | Two SMU entries vs. one with significant data | Unresolved (CAP-021) |
| `dis.vclk_dclk_source` | Driver reports VCLK/DCLK vs. claim that those PLLs are never programmed | Unresolved |
| `dis.core_count` | Metrics hold six cores vs. eight enabled through an SMU-owned mask | Unresolved |
| `dis.feature_state` | Driver reports all features on without asking vs. a handler for the query exists | Unresolved |
| `dis.pstate_provenance` | `_PSS` is not firmware data; P0 requests reached about 2298 MHz on one board | Unresolved |

## Negative and missing results

- No pinned source gives a PPT, STAPM, TDC, EDC or thermal limit value for this SMU.
- No source shows which of the two SMU entries the PSP loads.
- No runtime FCLK or UCLK set message was found by any source; the community attributes both to boot-time PSPSMC messages decoded from a Robin 5.00 ABL, not P3.00.
- 158 messages have no known effect and 319 have no defined response.
- The kernel defines nothing for CPU P-states beyond message ids; it never sends them.

## What the workbench needs to consume this

The workbench in [`apps/bc250-cloud/python/`](../../apps/bc250-cloud/python/) runs a synthetic boot sequence whose stages follow the PSP boot-chain model (CAP-021). Built so far:
- Step 1 is [`smu.py`](../../apps/bc250-cloud/python/smu.py). It loads the bundled copy `models/smu-model.json`, which a repository test keeps byte-identical to this model, checks these invariants with the standard library, and answers queries with grades and linked disagreements. `server.py` loads it at start-up.
- Step 4 is in place for the `smu-firmware-load` stage event. It carries an `smu_model` citation with `messages_sent: 0`, and responses record the model hash (`python-control-v0.3`).
- The read-only part of step 5 is `GET /v1/smu`, with message, detail and disagreement routes. It shows grades and makes no observation claim.

Steps 2 (synthetic mailbox), 3 (bounded synthetic state), the web panel of step 5, and step 6 (refusing a non-matching profile) are not built. The full list:

1. **Load and validate at start-up.** Read `smu-model.json`, validate it against the schema, and refuse to start if `hardware_access` is not `none`, `power_behavior_verified` is not `false` or validation fails. Keep it read-only and in memory, the way `firmware.py` treats profiles.
2. **A synthetic mailbox, not a client.** An in-process function `(queue, message_id, argument) → (response_code, value, provenance)`. It answers from the model only: `source_defined` messages per their recorded shape (TestMessage returns argument + 1; GetSmuVersion returns `0x00580600`, tagged with its source); slots recorded as having no handler return `0xFE`; everything else returns an explicit `unmodeled` result, never an invented value. Hazard-flagged messages return `unmodeled` with the hazard names attached. No code path may import a PCI, MMIO or SMN accessor; the existing request allowlist in `validate_request` would gain a closed set of synthetic SMU scenarios rather than free-form message ids.
3. **State bounded by sources.** Synthetic GFXCLK and VDDC state may move only within the driver ranges in `limits`, and only through the kernel-mapped messages; values outside the range are rejected the way the driver rejects them. Telemetry values shown to a user stay labelled synthetic, with units from `telemetry`.
4. **Provenance in every event.** Each simulated SMU event carries the record id, its claims' grades, and the matching `disagreements` ids, alongside the existing `evidence()` block (`origin: synthetic_model`).
5. **UI wording.** Any panel must say the behavior is modeled from source text, show the grade, and never present a modeled response as a board observation or a hazard-flagged message as safe to send.
6. **Version pinning.** Bind the model to `target_firmware` (`fw.p300.psp08`). If a profile with a different SMU entry hash is loaded (P2.00, P5.00), report that the model does not apply rather than reuse it.

## Limits of this work

- Sources were read as text at the pinned revisions. The community table comes from a different firmware build than P3.00.
- Line locators refer to the pinned files. Literal `raw` strings were checked against those files when the model was built.
- The model was assembled with a script kept outside the repository, because it reads a local copy of the community repository, which also contains firmware. `smu-model.json` is the record of truth; [`tests/test_smu_model.py`](../../tests/test_smu_model.py) checks its schema, provenance pairing, references, hazard rules and absence of firmware-like data.
- Rollback: delete `smu-model.json`, `SMU-MODEL.md`, the schema and the test. Nothing else depends on them.
