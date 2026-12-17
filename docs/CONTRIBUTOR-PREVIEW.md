# BC-250 contributor preview

Track the launch in [#206](https://github.com/zachshallbetter/bc250-platform/issues/206) and the maintainer’s licensing decision in [#65](https://github.com/zachshallbetter/bc250-platform/issues/65). This is the private preparation record for a new public repository. The initial release scope is a hardware-free Python demo, its original fixtures, and contributor documentation.

## Candidate contents

Source revision: `dd737b413a762611818bc5ecee494351806eb413`. Stage these paths with their existing directory structure in a fresh repository. Record the public candidate commit after adding the launch files.

| Path | Git blob at the source revision |
| --- | --- |
| `tools/sim_experiment.py` | `46fe91b8469f5ae4e80a681501be746e65200d57` |
| `schemas/experiment.schema.json` | `3765009efa8e7db782bec11fa3fa7e52a96de3d8` |
| `experiments/examples/fan-tach-loss.json` | `e3a798866988d2151df54e8357cf995cb51e6f6d` |
| `experiments/examples/nominal-boot.json` | `e495b241a05fdd05e27588e5583ace2c923b07df` |
| `experiments/examples/power-good-timeout.json` | `32ced1941ec6523dd89093764c29b191bd97d0d3` |

Add a short public README, scoped dependency file, contribution guide, verified private reporting instructions and the approved license and notices. The runner uses `jsonschema` and the standard library. Use a single reviewed version in the public dependency file and run the preview checks with that version. Update the runner’s pointer to `docs/SIMULATION.md` to a public preview page or include a short replacement explanation for the synthetic fixture.

Keep the existing private refs, tickets, and CI history in the research repository. Start with this file list and review additional material individually. The board source registry contains internal archive paths and marks GenCAD rights as unverified. PR #205 leaves the redistribution disposition of committed ROM disassembly excerpts open. Board-derived data, firmware research exports, external patches, visuals, and the full workbench are outside this first candidate. [Licensing](LICENSING.md) · [Public release readiness](PUBLIC-RELEASE.md)

## Preview run

The five retrieved files matched the Git blob IDs above. Python 3.12.14 with installed jsonschema 4.26.0 ran each scenario twice. Each pair produced byte-identical JSON and reported success.

| Scenario | Expected outcome | Trace SHA-256 |
| --- | --- | --- |
| Nominal boot | Model reaches ready after power-good and fan tach | `bc464d35376c1fe1fb549c57231cd1aac38081e864e5539334bfbdc43fb15252` |
| Fan tach loss | Model detects the fault and shuts down | `5e228692fee8372f67e23f9f35a5a90b1e5eed1a7c0b70b2d9b0e4f9c14709dd` |
| Power-good timeout | Model detects the timeout and shuts down | `28e7f3c534063615332e8e7b95ac8221196d925ecd3a341754e54e4d7a37ec13` |

Repeat on the final public candidate in a clean environment with the public dependency pin. Check all three commands and public links. The private workbench and repository suites are outside this five-file check.

## Wiki launch copy

**Home.** BC-250 Platform Enablement studies how the ASRock AMD BC-250 boots and tests which behaviors can be reproduced in software. Start with Getting Started, then check Emulation Status for the current evidence.

**Getting Started.** Set up Python 3.12 using the preview README. Run `python tools/sim_experiment.py experiments/examples/nominal-boot.json` and inspect the events and assertions in the JSON. Run the fan tach and power-good timeout scenarios to see the two modeled shutdown paths.

**Emulation Status.** The contributor preview ships a synthetic power and fan model. Its ready event is a model state. Stock PSP loader execution, memory training, x86 boot, and GPU initialization have separate research milestones.

**Hardware and Firmware Research.** For any board result you share, include the board revision, firmware version if available, capture conditions, and which observation was measured. Add links to reviewed public research notes as they are released.

**Contributing and FAQ.** You can contribute without a board. Try a scenario, improve a fixture or its explanation, or submit a reproducible bug with the command, expected result, and actual result. Direct sensitive reports through the repository’s private reporting instructions.

Keep editing limited to collaborators at launch. Add links to the final public README, issue tracker, and reporting path once those destinations exist.

## Discussions launch copy

Use **Announcements**, **Q&A**, **Show and Tell**, and **Research and Ideas**. Pin the welcome thread in Announcements.

> Welcome! This project is for people investigating the ASRock AMD BC-250 and building tools to reproduce its behavior. The first preview includes a synthetic demo you can run without a board. Start with the Wiki’s Getting Started page.
>
> Use Q&A for setup, Show and Tell for reproducible results, and Research and Ideas for hypotheses or experiment proposals. Open an issue for a reproducible bug. When sharing a hardware result, include the board revision, firmware version if known, and whether it was a cold or warm boot. A reviewed summary or hash is enough to identify private firmware and captures.

## Before creating the public repository

- [ ] Maintainer approves the existing code and fixture ownership and software license for this scope in #65. Review notices and rights for anything added.
- [ ] Review exactly what will be published, including the new Markdown, dependency file, and candidate history. Run the preview checks and verify the reporting route.
- [ ] Create the new public repository with the reviewed snapshot as its initial history. Enable collaborator-edited Wiki and Discussions, seed the launch pages, and verify visibility and links from a signed-out view.
