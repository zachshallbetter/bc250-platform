# Python cloud engineering workbench

**Status:** First Python-only L0 synthetic cloud workbench deployed to Railway on 2026-11-21 (America/Los_Angeles). Railway deployment `7e9fcae3-35d4-4dc9-b09d-cc2e3ddc7041` reported `SUCCESS`, with one running replica and zero crashed replicas at the time of verification. The container build executed eight Python tests successfully. The platform created a public domain; independent external browser fetch was unavailable in the tooling environment, so browser reachability is not independently confirmed here.

- Workbench: https://bc250-cloud-production.up.railway.app/
- Health: https://bc250-cloud-production.up.railway.app/healthz
- Synthetic self-tests: https://bc250-cloud-production.up.railway.app/v1/self-test
- Railway project: `bc250-simulator`
- Service: `bc250-cloud`

## Language decision

**Python is the active cloud implementation language.** Rust is explicitly paused: its crates remain in the repo as earlier research/reference code, but neither the current Dockerfile nor the current GitHub workflow compiles Rust. This is intended to prevent Rust toolchain/dependency problems from blocking the prototype. Revisit Rust only if tests, performance, or device integration create a concrete need.

## Architecture

The Python runtime is deliberately isolated under `apps/bc250-cloud/python/`, and the container uses `python:3.12-slim-bookworm` and Python's standard library. The browser workbench is a single static HTML/CSS/JavaScript page served by that Python process; no npm or front-end build tool is required.

| API | Access | Contract |
|---|---|---|
| `GET /` | Public read | Engineering workbench UI |
| `GET /healthz` | Public read | Process health; no physical board claim |
| `GET /v1/model` | Public read | Modeled subsystems, version, provenance and limitations |
| `GET /v1/components` | Public read | Source-qualified chip candidates; all physical IDs unverified |
| `GET /v1/scenarios` | Public read | Six allowlisted virtual scenarios, parameter bounds |
| `GET /v1/scene` | Public read | Original mock console scene and semantic input actions |
| `GET /v1/self-test` | Public read | Seven model checks, including one negative scenario |
| `POST /v1/simulations` | Public write to ephemeral computation | Compute deterministic model trace with max 32 virtual ticks, 8 KiB request cap |
| `POST /v1/scene/replay` | Public write to ephemeral computation | Replay up to 64 allowlisted semantic actions, no file or device access |
| `GET /v1/firmware` | Public read | Loaded firmware profiles: source hash, top-level tabs, formsets, default consistency, modification diff |
| `GET /v1/firmware/{label}/forms/{formset_guid}/{form_id}` | Public read | One setup form with visibility, NVRAM values, options and resolved references |
| `GET /v1/smu` | Public read | Source-qualified SMU model (CAP-020): summary, power states, clock domains, interfaces, limits and disagreement index, each record with evidence grades; nothing is sent to an SMU |
| `GET /v1/smu/messages?interface={id}` | Public read | Message index (all, or one interface) with names, effect, hazards and grade summary |
| `GET /v1/smu/messages/{interface}/{message_id}` | Public read | One message with argument/response shape, claims and linked disagreements |
| `GET /v1/smu/disagreements` | Public read | Every recorded source disagreement with all positions |
| `GET /v1/fidelity` | Public read | Virtual Robin fidelity gates (VIRT-010): levels L1–L4, gates with pinned evidence links, reporting categories, go/no-go milestones and the recorded negative experiments, from a bundled copy of `research/virt/fidelity-gates.json`; no 1:1, cycle-accurate or hardware-fidelity claim |
| `GET /v1/runs` | Public read | Run history of this server process: the last 50 simulations and BIOS setting evaluations, newest first, with summaries. In memory only, shared by every client and cleared on restart (`persisted: false`). Finished QEMU lab runs and their reports are added only for loopback clients of an enabled lab |
| `GET /v1/runs/{id}` | Public read | One recorded run: its request and full MODEL_ONLY result; 404 once it has left the history |
| `GET /v1/history` | Public read | Bundled project history (`data/history.json`, [schema](../schemas/workbench-history.schema.json)): fidelity-gate revisions from git, committed run and evidence records with hashes and commits, board commissioning stages and unresolved conflicts, and ticket ids, titles and state from GitHub, returned to every client |
| `GET /v1/qemu` | Public read | Local QEMU lab status. On the public deployment: `enabled: false` and the reason ("not available in this deployment") |
| `GET /v1/qemu/run?since={offset}` | Local only, loopback clients | Current run: serial console from an offset, boot stages, guest inventory, edu trace. Returns 503 when the lab is off and 403 for non-loopback clients when enabled |
| `POST /v1/qemu/runs` | Local only, loopback clients | Start one allowlisted experiment (`alpine_boot`, `edu_device_trace`, `robin_pci_boot`, `robin_discovery_on`, `robin_discovery_off`, `robin_discovery_bad_checksum`, `robin_discovery_out_of_range`, `robin_discovery_bad_ipds_checksum`, `robin_discovery_bad_ipds_bounds`); 409 while one runs, 503 when off |
| `POST /v1/qemu/input` | Local only, loopback clients | Type into the running interactive shell: `{"text": "..."}`, printable ASCII plus newline, tab, Ctrl-C, Ctrl-D and backspace, at most 1,024 characters. Returns 409 when no interactive shell is accepting input, 503 when the lab is off and 403 for non-loopback clients |
| `POST /v1/qemu/stop` | Local only, loopback clients | Power off the running interactive shell (`{}`); same 409/503/403 rules |
| `GET /v1/qemu/report` | Local only, loopback clients | Emulator-run report of the last finished run ([`emulator-run.schema.json`](../schemas/emulator-run.schema.json)). Returns 404 before one finishes, 503 when the lab is off, and 403 for non-loopback clients when enabled |
| `POST /v1/firmware/{label}/settings` | Public write to ephemeral computation | Apply up to 64 setup changes to a copy of the image's NVRAM under the menu's own rules; nothing persisted |

The API has **no authentication or persistent database**. It is safe only because all effects remain bounded and synthetic: there are no physical-device adapters, firmware operations, shell execution, uploads or job schedulers. It is not a general-purpose privileged agent or a production-quality public API; introduce rate limiting and proper auth before larger workloads or user-specific records. Public requests can still consume resources.

### Workspace pages and history

Each workspace in the left rail is its own page (`#/experiment`, `#/hardware`, `#/console`, `#/evidence`, `#/firmware`, `#/qemu`, `#/fidelity`), and the two environment entries open `#/board` and `#/profiles`. Every page opens with its current state from the live API and lists its history:

- **Session runs:** simulations, BIOS setting evaluations and finished QEMU lab runs from `GET /v1/runs`. They show which server process answered them and are lost on restart; nothing is persisted.
- **Project history:** `GET /v1/history`, exported by `tools/export_workbench_history.py` from a full clone with an authenticated `gh` (it reads git history and GitHub issue state; the backlog file's own status field is not maintained). Regenerate it after changing the fidelity-gate record, a run record or ticket state; the sidebar shows the commit it was exported from. `tests/test_workbench_history.py` checks it against its schema and the repository.
- **Physical board:** gates and milestones waiting on the board (live from the gate record), the `docs/HARDWARE-CHECK.md` commissioning stages and the unresolved hardware conflicts. Nothing on it is a board observation.
- **Firmware profiles:** the loaded exports with source hashes, decode checks and modifications, linking into BIOS setup.

### Test procedures

```bash
python -m unittest discover -s apps/bc250-cloud/python -p 'test_*.py' -v
PORT=8080 python apps/bc250-cloud/python/server.py
curl -fsS http://127.0.0.1:8080/v1/self-test
curl -fsS -X POST http://127.0.0.1:8080/v1/simulations \
  -H 'content-type: application/json' \
  -d '{"scenario":"fan_tach_loss","variant_profile":"community","fault_tick":6}'
```

The Python-only Docker build runs the eight API/HTTP tests before publishing its runtime image. GitHub Actions now runs the existing research tests and these new cloud tests; a successful Actions workflow run has not been independently confirmed.

## Safety, rights and fidelity

This is an original synthetic model, **not a BC-250 emulator**. Responses declare `MODEL_ONLY`, L0, unverified origin, physical-device access false and zero authorized hardware operations. They simulate power-good, fan-tach loss, memory-training failure, watchdog timeout and flash-variant conflicts on fictional virtual ticks. The actual BC-250 has not been commissioned or measured by this service.

Firmware boot progress follows the source-qualified [PSP boot-chain model](../research/firmware/PSP-BOOT-CHAIN.md) (CAP-021). The service bundles a copy at `apps/bc250-cloud/python/data/psp-boot-chain.json`, and a repository test keeps that copy identical to the research file. Each `boot_stage_modeled` event carries a `boot_chain` object with:

- the stage id and its graded directory entries, artifacts and hardware-facing interfaces;
- its incoming edges, each with grade and sources;
- the weakest incoming grade;
- any unknown edges or UNKNOWN entries;
- `authentic_gate_satisfied: false`.

The graph leaves the secure OS, SMU load and ABL stages unordered, so those events say `order_among_siblings: arbitrary`. The memory-training-failure scenario injects its fault at the ABL stage (`status: synthetic_fault_injected`). The Super I/O program is outside this graph and is reported as `sio_program_not_modeled`. Responses record the model's SHA-256 under `source_reference.boot_chain_model`. They report `model_version: python-control-v0.3`: `v0.2` introduced these boot-chain events, and `v0.3` adds the SMU references below, so older traces can be told apart. The server refuses to start if the model claims board observation, has a stage status other than `modeled_unverified`, carries a satisfied authentic-boot gate, or has an edge with an unknown stage, an unsupported grade or no source. Ticks remain fictional.

The `smu-firmware-load` stage event also carries an `smu_model` object drawn from the bundled [SMU model](../research/firmware/SMU-MODEL.md) (`apps/bc250-cloud/python/models/smu-model.json`, kept identical to the research file by a repository test). It lists the two P3.00 SMU directory entries with `executing_slot: unknown`, the amdgpu mailbox and queue 0 interfaces, and the 11 kernel-mapped messages, each with a grade summary and linked disagreement ids, plus `messages_sent: 0` and `power_behavior_verified: false`. Responses record the model's SHA-256 under `source_reference.smu_model`. The server refuses to start if the SMU model grants any access, claims verified power behavior, or has a record without a known source and grade. No SMU message is sent or answered.

Outcome labels (LAB-014, `python-control-v0.4`). Every simulated outcome carries a `basis`:

| Where | Field |
|---|---|
| Each event | `basis` |
| Each `final_state` value | `final_state_basis.<key>` |
| Each modeled assertion | `assertion_basis.<name>` |

The basis values are:
- `cited_stage`, with the boot-chain `stages` that justify it;
- `synthetic_model`;
- `synthetic_fault`;
- `source_claims`;
- `model_rule`;
- `not_modeled`;
- `initial` (a value that was never set).

Boot outcomes always cite the stages emitted in the same run: `firmware: synthetic_ready`, `memory: trained`, `apu: enumerated`, `system: ready`, and the `memory_trained` and `ready` assertions. Nothing is a board observation.

The assertion list is now `modeled_assertions`. `observed_assertions` remains as a deprecated, identical alias for existing clients. Event traces gain the `basis` key, so `trace_sha256` values change; they remain deterministic. `apps/bc250-cloud/python/test_outcomes.py` enforces the labels across all six scenarios.

GenCAD/community labels are source claims, and the literal community Winbond string `25Q168JVSQ` is deliberately preserved rather than automatically corrected.

The first browser workbench includes an experiment studio, trace timeline, hardware source inspector, and instrumented mock console-scene preview. The workbench does not run PC games, decode media, interrogate PCI/GPU hardware or execute any BIOS code. A user must not treat it as evidence of actual voltage/current, firmware compatibility, thermal safety or a working recovery system.

## Firmware setup model

`tools/bios_profile.py` turns a BC-250 SPI image into a firmware profile ([schema](../schemas/bios-profile.schema.json)): AMD EFS/PSP/BIOS directories with every entry's offset, size, SHA-256 and AMD firmware header fields (version, signing and compression flags, signing key id), the UEFI module inventory, the HII setup menus (AMD CBS and Setup formsets, AMITSE top-level tabs, questions, options, defaults, varstore offsets, suppress/gray-out conditions) and the NVRAM bytes of the setup variables. With `--base`, it records how a modified image differs from its stock image. Every profile names the extractor version that produced it, and the service rejects any other `schema_version`.

```bash
python tools/bios_profile.py firmware-dumps/roms/BC250_3.00.ROM --label stock-p3.00 \
  --output firmware-dumps/profiles/stock-p3.00.json
python tools/bios_profile.py firmware-dumps/roms/BC250_3.00_CHIPSETMENU.ROM --label chipset-menu-p3.00 \
  --base firmware-dumps/roms/BC250_3.00.ROM --base-label stock-p3.00 \
  --output firmware-dumps/profiles/chipset-menu-p3.00.json
python tools/bios_profile.py --export-workbench firmware-dumps/profiles/stock-p3.00.json \
  --output apps/bc250-cloud/python/profiles/stock-p3.00.json
```

### Storage policy

| Material | Location | Policy |
|---|---|---|
| Original ROMs (`07595ca3…` stock P3.00, `48fbe5d3…` chipset-menu P3.00) | git-ignored `firmware-dumps/roms/` with `SHA256SUMS` | Never committed or deployed |
| Complete profiles (full NVRAM bytes, variable inventory, default stores) | git-ignored `firmware-dumps/profiles/` | Kept privately as research artifacts |
| Extractor, schema, synthetic fixture and tests | repository | Committed |
| Workbench exports (`--export-workbench`) | `apps/bc250-cloud/python/profiles/` | The only real-image data the service loads (`BC250_FIRMWARE_PROFILE_DIR=/app/profiles` in the Dockerfile) |

An export keeps the menus, tabs, module and AMD-directory inventory metadata, default-consistency counts and the stock-to-modified diff. It copies no NVRAM bytes. Each setup variable is rebuilt from IFR defaults (question bytes set to their standard default, everything else zero), and `export.excluded` lists what was dropped. On P3.00 the rebuilt `AmdSetup` equals the image byte-for-byte; `Setup` and `SetupCpuFeatures` differ only in 41 and 3 bytes that no menu question owns. `tests/test_bios_profile.py` refuses a bundled profile that is not such an export.

On the P3.00 images every IFR default matches the stored NVRAM byte (1,133 AmdSetup and 141 Setup questions, no mismatches), which checks the offset and width decoding. The stock-to-chipset-menu diff reproduces the community patch: AMITSE's third tab changes from Security (form 0x2714) to Chipset (0x2713), and Chipset's "GFX Configuration" reference now opens AMD CBS "NBIO Common Options" (form 0x7005). In the stock image the Setup page's Chipset reference sits under `suppress_if true`.

The panel is labelled **authentic firmware configuration — hardware behavior unverified**. Matching defaults show that values were decoded correctly, not that a setting has its intended physical effect. The workbench evaluates conditions and stores changes exactly as the menu definition says; it does not model what AGESA, SMU or PSP code does with a stored value or whether this board honors it. [Setting dependencies](../research/firmware/SETTING-DEPENDENCIES.md#workbench) records which code reads selected values and what an integration would need. Tests use a wholly synthetic image (`tests/firmware_fixture.py`) and its profiles under `apps/bc250-cloud/python/fixtures/firmware/`.

## Local QEMU lab (VIRT-009)

A local-only panel boots a **generic QEMU q35 guest under TCG** (the pinned Alpine live ISO from [QEMU baseline](../research/virt/QEMU-BASELINE.md)) and shows its serial console live, the boot stages visible on serial, the guest's CPU/PCI/ACPI inventory and, for the second experiment, the [edu test-device trace](../research/virt/PCI-SPIKE.md) with QEMU's own bus trace events from [`tools/qemu_trace.py`](../tools/qemu_trace.py) (VIRT-005): the normalized event hash, a side-by-side comparison with the register map, and whether the hash equals the pinned replay in `research/virt/trace-replay/edu-replay.json`. Every response and the panel say the guest is **not BC-250 hardware, not an AMD Robin APU and not BC-250 firmware**. Console text is real emulator output; runs are not replay-deterministic. Evidence is `derived_analysis` / `unverified` / L0.

Run it from a checkout (QEMU and the verified image are needed; `edu_device_trace` also needs `llvm-mc` and `llvm-objcopy`):

```bash
BC250_QEMU_ENABLED=1 \
BC250_QEMU_IMAGE=firmware-dumps/virt/alpine-virt-3.24.4-x86_64.iso \
BC250_FIRMWARE_PROFILE_DIR=apps/bc250-cloud/python/profiles \
PORT=8080 python3 apps/bc250-cloud/python/server.py
```

Then open `http://127.0.0.1:8080/` and choose **QEMU lab (local)**. `BC250_QEMU_BINARY` overrides the `qemu-system-x86_64` found on `PATH`.

**Robin PCI stub boot (VIRT-007).** The third experiment, `robin_pci_boot`, runs [`tools/robin_pci_boot.py`](../tools/robin_pci_boot.py)'s boot in the panel: the pinned image's own virt kernel and initramfs, booted directly with the [Robin PCI enumeration stub](../research/virt/ROBIN-PCI-STUB.md) and AMDGPU disabled. The panel streams the console and shows the stub's identity as the guest sees it, each BAR's observed size and type against the [acquisition profile](../research/virt/robin-acquisition-evidence.json), whether the driver guards reached the kernel command line, and the boundary result. It passes only on `robin_enumerated_driver_gated`. The stub presents identity and BAR sizes only, rejects every BAR access, and is not a Robin device model. The experiment stays blocked until `BC250_QEMU_ROBIN_BINARY` names a QEMU 11.1.3 build that lists the `robin-pci-stub` device (build steps in the research note); it also needs `bsdtar` to read the kernel from the image, and checks both files against the pins in `tools/robin_pci_boot.py`. `tools/qemu_run_report.py --experiment robin_pci_boot --robin-qemu <build>` writes the same run report.

**Interactive shells.** Two more buttons, under "Explore", open a shell you can type into. **Interactive shell** boots the generic guest. **Interactive shell with Robin stub** boots with the stub (discovery on, AMDGPU disabled) and attaches the guest probe on a read-only drive (`mount /dev/vda1`). The lab logs in as root and then hands over the serial console. Type a command and press Enter; ↑/↓ recall history, and Ctrl-C and Ctrl-D are sent through. `poweroff`, Stop, 10 idle minutes or the 30-minute limit ends the session. Sessions are explorations, not experiments: they finish as `ended`, produce no run report and appear in the finished-runs list. The guest has no network and its disks are snapshots or read-only.

**Robin discovery on/off.** `robin_discovery_on` and `robin_discovery_off` boot the same guest with the stub's synthetic discovery window on or off, attach the fixed guest probe from [`tools/robin_pci_guest_probe.py`](../tools/robin_pci_guest_probe.py) on a read-only FAT drive, and run it against BAR5 with AMDGPU still disabled ([discovery fixture](../research/virt/ROBIN-DISCOVERY-FIXTURE.md)). With the window on, the run passes only if the guest reads 10,240 bytes whose SHA-256 equals the synthetic fixture (`synthetic_discovery_read_driver_gated`). With it off, the probe must report readiness unavailable (`discovery_readiness_unavailable`). The panel shows the probe's exit code, bytes read and table hash against the expected value. The table is the project's synthetic fixture, not a BC-250 table, and a successful read does not mean AMDGPU would bind. These runs need the patched build configured with `--enable-vvfat` and `llvm-mc`, `llvm-objcopy` and `llvm-readelf` to build the probe; without the tools they are blocked, and a build without vvfat fails with QEMU's "Unknown protocol 'fat'" shown in the panel. Four negative variants use the same probe. `robin_discovery_bad_checksum` serves a table with a corrupted checksum: the guest must reject it, and the 10,240 bytes it read must hash to the corrupted fixture (`discovery_checksum_rejected_driver_gated`). `robin_discovery_out_of_range` adds three reads outside the table and BAR5: the probe must report them rejected, and QEMU's `guest_errors` log must hold exactly the three expected refusals, in order (`discovery_range_reads_rejected_driver_gated`). The panel lists each expected refusal next to what QEMU logged. The two IPDS variants keep the outer table valid and corrupt its inner IP discovery directory: `robin_discovery_bad_ipds_checksum` alters the directory's stored checksum (`discovery_ipds_checksum_rejected_driver_gated`, probe exit 47), and `robin_discovery_bad_ipds_bounds` moves the directory offset to the table's last word (`discovery_ipds_bounds_rejected_driver_gated`, probe exit 48). In both, the 10,240 bytes the guest read must hash to that fault's corrupted fixture.

**Run report.** Each finished run, passed, failed or errored, has an emulator-run report ([`schemas/emulator-run.schema.json`](../schemas/emulator-run.schema.json)): backend `QEMU_guest`, classification `derived_analysis` / `unverified` / `not_assessed` / L0, `bc250_hardware: false`, `replay_deterministic: false`, the engine, the pinned image hash, the redacted command, the stages, a console hash, the inventory and, for `edu_device_trace`, the bus-trace hash, match counts and diagnostic codes. It is deliberately separate from the `MODEL_ONLY` simulation envelope ([`evidence.schema.json`](../schemas/evidence.schema.json)), which only synthetic-model runs may use. `GET /v1/qemu/report` returns it. The CLI runs one experiment through the same lab code and writes the same report, recording the checkout's commit:

```bash
python3 tools/qemu_run_report.py --experiment edu_device_trace \
  --image firmware-dumps/virt/alpine-virt-3.24.4-x86_64.iso --out <new file>
```

It refuses an existing output file, exits 2 and writes nothing when the lab is blocked, and exits 1 with the report written when the run fails. Tests: `tests/test_emulator_run.py`.

Threat model and controls (`apps/bc250-cloud/python/qemu_lab.py`, tests in `test_qemu_lab.py` and `test_server.py`):

| Risk | Control |
|---|---|
| Public deployment starts QEMU | The image copies only `apps/bc250-cloud/python/`, so `tools/qemu_smoke.py` is absent and no QEMU is installed. The lab also needs `BC250_QEMU_ENABLED=1`. Run routes return 503 with "not available in this deployment" |
| Request text reaches a command or the guest | Run requests carry only an experiment name from a fixed allowlist. The harness builds the QEMU argument list itself (no host shell) and types its own fixed guest scripts. The two interactive shells are the one exception: `POST /v1/qemu/input` passes typed text to the running guest's serial console only. It accepts printable ASCII, newline, tab, Ctrl-C, Ctrl-D and backspace, at most 1,024 characters per request and 16 KiB waiting, from loopback clients of an enabled lab. The QEMU monitor is off, so the text cannot reach QEMU itself, and nothing reaches the host |
| Arbitrary or private images (ROMs) | The image must match the SHA-256 pinned in `research/virt/qemu-baseline/generic-qemu-manifest.json`; anything else blocks the lab |
| Host devices, network, persistence | TCG only, `-nodefaults`, `-nic none`, `-snapshot`, no passthrough. The edu probe drive is a read-only virtual FAT in a temporary directory |
| Resource exhaustion | One run at a time (409 otherwise), 180 s timeout, console capped at 256 KiB and paged in 64 KiB chunks, runs only from loopback clients. Interactive shells end after 30 minutes or 10 idle minutes, with a 1 MiB console cap |
| Missing QEMU, image or llvm | The lab or the experiment reports `blocked` with the reason. A failed or timed-out run is reported as failed and never replaced with a synthetic result |

The panel does not change the synthetic `simulate()` traces, so `MODEL_VERSION` is unchanged.

## Next implementation

1. Verify user-facing HTTPS reachability and manual browser navigation on desktop/mobile.
2. Run the repository's full Python CI and fix any regressions; deployment build currently ran only the eight cloud tests.
3. Persist tamper-evident, source-hashed synthetic experiment records without introducing privileged operations.
4. Add deterministic scene snapshot/export and controlled comparison of two runs.
5. Extend the board inspector from the 11-source chip catalog to a filtered **source-only** GenCAD graph, after checking private-source redistribution rights.
6. Defer real device adapters, physical approval workflows, recovery and console/game/media integration to separately verified milestones.

[Architecture](ARCHITECTURE.md) · [UI platform](UI-PLATFORM.md) · [Remediation](AUDIT-REMEDIATION.md) · [Safety](SAFETY.md)
