# BC-250 hardware compatibility check and adaptive installation

> **Status: design / offline schema, plus a read-only stage B inventory script.** [`tools/live_hardware_check.sh`](../tools/live_hardware_check.sh) collects the baseline inventory; its [first board run](../research/board/FIRST-BOOT-2026-11-30.md) is recorded. No automatic installer selection exists yet. This workflow does not authorize power wiring, electrical testing, firmware access, SPI/PMBus operations, flashing, or automatic physical control. Hardware safety requires trained human review and independent verification.

## Goal

Before installing or modifying the BC-250 operating system, collect an **actual-device fingerprint** and compare it against *both* the [complete GenCAD reference](../research/board/CONNECTIVITY-REPORT.md) and the [community source/variant registry](../research/chips/VARIANTS.md). Keep every original source claim, link physical observations to evidence, select only compatible and conservative software paths, and block any operation requiring unresolved electrical or firmware assumptions.

**Do not select a single canonical PCB bill of materials from the GenCAD.** The design record is a candidate configuration, and community observations may describe different actual boards. The installed board is an independent source of evidence.

## Two stages, with a strict gate between them

| Stage | Allowed collection | Main questions | Exit / stop condition |
|---|---|---|---|
| **A. Cold inspection, before any power** | Unpowered photographs, manual reference/silkscreen reading, connector and cooling visual inspection, source comparison | PCB revision? Physical flash markings? PSU and cable design? Heatsink, fans and airflow? Which connectors are populated? | **Stop** if J2001 `PWR_SW`/PGD or another connector, cable, ground, rail, cooler, or source identity is unsafe/unknown for the intended setup. Electrical verification is *separate supervised commissioning*; photos alone never approve power |
| **B. Baseline inventory, after independently approved electrical commissioning** | Controlled boot into a diagnostics environment; device/BIOS identifiers, PCI topology, ACPI metadata, kernel-visible sensors, storage, display and network identifiers, read-only system reports with privacy filtering | Which firmware/driver-facing devices exist? What sensors really work? Which hardware and operating-system differences affect config? | No intrusive SMBus enumeration, SPI flash ID commands, firmware writes, SMU messages or kernel register probes merely because a tool labels them read-only. Higher-risk access requires its own review/manifest |
| **C. Reconciliation / human review** | Compare observations to both upstream sources, record evidence and uncertainties | GenCAD match, community variant, new part, documentation alias or unresolved conflict? | Cannot auto-resolve safety-critical claims. Preserve original source labels, and record a justified resolution only with evidence |
| **D. Adaptive setup planning** | Generate a **candidate** conservative OS and driver config; recommend explicit manual steps | Stock-compatible software path? Fan diagnostic plan? Safe fallback on missing sensors? Compatible boot/rollback plan? | No firmware flash, unlock, fan-curve write or regulator configuration without separate authorization. Unknown device defaults to conservative mode or blocked |

These stages are planned product flows, **not currently implemented physical operations**. An ephemeral Linux diagnostics boot is not assumed to be perfectly side-effect-free; validate its mounts, collection commands and output handling before running it.

### Intended setup experience

```text
[ Select BC-250 reference / device ID ]
                 |
[ A: Guided unpowered board photos + revision/connector checklist ]
                 |
        [ Electrical safety gate ]
            /             \
      BLOCKED          HUMAN VERIFIED
                          |
             [ B: Minimal baseline diagnostics ]
                          |
              [ Compare against source variants ]
                          |
            [ Reconcile unknowns / anomalies ]
                          |
              [ Generate candidate profile ]
                  /               \
           DIAGNOSTICS ONLY    INSTALL REVIEW
                                     |
                            [ Separate approval ]
                                     |
                           [ Reproducible setup ]
```

On desktop, present a full comparison table and evidence artifacts. On phone, support optional photo capture and checklists without automatic trust in image-based part recognition. On the BC-250 itself, expose only bounded diagnostic steps after the independent physical gate. An agent may propose a candidate profile, not approve its own higher-risk actions.

## Expected-versus-observed evidence rules

| Observation | Example | Classification / response |
|---|---|---|
| Matches GenCAD model | `BIOS_A1` package clearly marked Macronix MX25L12872F family | Mark **observed GenCAD candidate**, retain community Winbond claim for other revisions |
| Matches community alternative | `SIO1_R` reads as MX25L4006E rather than CAD-described MX25V4035F | Mark **observed community candidate**; retain both flash profiles and avoid assuming identical command sets |
| Matches neither | Unknown SPI NOR marking | **New candidate**; record literal marking and seek manufacturer data; firmware-related activity remains blocked |
| Source label vs function conflict | `J2001` pad 4 `PWR_SW` versus community `PGD` | **Safety blocker for any operation involving that connection** until an independent hardware circuit review; never ground/drive on the basis of either label |
| Header numbering disagreement | I2C_HEADER1 data/clock numbering vs community drawing | No electrical access; record physical orientation separately before review |
| Sensor unavailable | Linux exposes no reliable GDDR6 thermals | Unknown thermal coverage; do not claim verified thermal protection or enable stress tests |
| BIOS, memory or GPU version differs | Unexpected revision, harvested compute configuration | Preserve as board-specific fingerprint; rerun software compatibility gates rather than adopting community unlock recipes |

**Source claims are not failures.** An unexpected chip is a new variant, not necessarily a defective board. Conversely, a matching part marking does not prove board wiring, regulator settings, programming voltage, or firmware contents.

## Candidate hardware fingerprint record

[Versioned JSON Schema](../schemas/board-fingerprint.schema.json) · [synthetic uninspected example](../fixtures/board-fingerprint.example.json)

| Section | Fields | Use |
|---|---|---|
| Source baseline | GenCAD SHA-256, community Git blob SHA, reference library IDs | Source provenance and reproducible comparisons |
| Identity | Pseudonymous device ID, reported PCB revision, observations | Avoid publishing MAC addresses, machine serials, private UUIDs, or unredacted diagnostic logs |
| Component candidates | Designator, *raw* part strings from each source, any observed marking and evidence reference | Allow source-qualified multiple variants, not a single forced answer |
| Differences | Existing `VARIANTS.json` IDs, safety-critical flag, unresolved status, supporting evidence | Prompts review, controls affected operation gating |
| Check list | Cold or live stage, result, evidence link, reviewer notes | Explicitly distinguish skipped, failed and not-yet-run checks |
| Gates and profile | Pre-power review status, diagnostic status, candidate setup profile, blockers | **Records a decision; does not implement electrical approval or authentication** |

The schema validates record structure only; it cannot prove photos are accurate, commands were non-invasive, the supplied human signature is authentic, or power/cooling are safe. A future controlled evaluator should compute gates from independently authenticated evidence, not trust values supplied by a manifest.

### Proposed matching algorithm

1. Start from the complete GenCAD (SHA-256: `decef01f78b7416bb1e51ffc7c9ea03a556a3b7e2443b98fd441ed92959c65d8`) and the [source conflict registry](../research/chips/VARIANTS.json). Preserve source revisions and literal strings.
2. Join by *designator + physical PCB revision + evidence*, with source-specific fallbacks. Never map a GenCAD pad to a physical connector orientation without validation.
3. Add human-inspected package markings and optional, separately authorized device-reported IDs; distinguish observed evidence from inferred matching.
4. Resolve noncritical aliases only with source evidence. Keep safety-critical differences as blockers for **affected operations**, not as an arbitrary blanket prohibition on unrelated offline research.
5. Generate a candidate profile with conservative OS/driver settings, selected source variant IDs, missing capability flags, explicit no-go operations and a rollback requirement.
6. Require the appropriate independent human/technical gate before any power-on, install, low-level probe or firmware operation. Record what approved the decision and the exact source/target revision.

## Installer decisions to gate

| Installer choice | May be driven by fingerprint? | What remains prohibited automatically |
|---|---|---|
| Kernel/Mesa build selection | Yes, after stock baseline and version compatibility review | Unverified kernel patch or privileged module deployment |
| Network device and TV/EDID defaults | Yes, from safe enumerated IDs and actual attached display | Auto-claiming supported refresh/audio modes from another board |
| Fan monitoring labels | Yes, if readings can be correlated to physical fans | Automatic fan disabling, fan-curve writes or spoofed sensor health |
| BIOS/SIO flash model in simulator | Yes, with **selected candidate ID and model-only status** | Treating that profile as a safe physical flashing protocol |
| CPU/GPU unlocked resources | Record only until independently validated | Auto-executing unlock, SMU, voltage or register changes |
| Media/ROCm feature availability | Record actual measured correctness/codec behavior | Advertising functional ROCm/VCN from PCI IDs alone |
| Recovery and boot configuration | Propose isolated experimental setup with verified rollback | Automatic destructive partitioning or bootloader changes without explicit review |

## Reassessment and drift

Repeat the fingerprint comparison after a BIOS change, component replacement, physical board swap, unexpected boot identity change, driver/kernel upgrade affecting discovery, or a corrected source claim. Preserve earlier fingerprints as immutable, source-hashed records in private storage with redacted export versions. The outcome may be **candidate unchanged**, **needs review**, **diagnostics only**, or **blocked**.

## Integration with the current backlog

This is a **cross-cutting setup gate**, not a new separate workstream:

| Existing task | Responsibility / boundary |
|---|---|
| `PWR-001` | Human-supervised electrical, cooling and connector safety clearance. No software pass can substitute |
| `PLAT-001` | Reproducible safe baseline hardware inventory after `PWR-001` |
| `FW-001` | Fingerprint BIOS/SMU and board-specific firmware version/provenance |
| `CAP-001` | Typed capability and evidence schema; source/variant semantics |
| `CAP-002` | Controlled BIOS/ACPI/SMU/PSP capability observations (separately gated where risky) |
| `PLAT-002` | Consume reviewed fingerprint and choose known-good install configuration; do not automatically mutate firmware |
| `PWR-003` | Conservative verified cooling assumptions before installing workloads |

**Current implementation:** only the source comparison data, board evidence inventory and offline schema/example. No physical runner, installer wizard, auto-detected part verification, or authenticated gate exists. Consult [safety](SAFETY.md) and [chip variants](../research/chips/VARIANTS.md).


## Offline fingerprint advisor — implemented subset

The [read-only fingerprint advisor](../tools/fingerprint_plan.py) now accepts a JSON record matching [board fingerprint schema](../schemas/board-fingerprint.schema.json), compares pinned source hashes and variant IDs, reports missing cold checks, and flags unresolved J2001/I2C safety questions. Even if the input claims human review, the output always has **zero authorized operations**, null hardware-safety conclusion, and a required external review. It never probes real chips, accesses SPI/PMBus, or creates an installation plan with execution authority.

```bash
python -m pip install -r requirements-dev.txt
python tools/fingerprint_plan.py fixtures/board-fingerprint.example.json
```

Do not interpret a matching chip marking or an input flag as authorization to apply power or flash firmware.
