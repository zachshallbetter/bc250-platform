# Evidence contract v0.1 — independent status dimensions

**Canonical schema:** [evidence-classification.schema.json](../schemas/evidence-classification.schema.json) · **Simulation envelope:** [evidence.schema.json](../schemas/evidence.schema.json). · **Emulator-run report:** [emulator-run.schema.json](../schemas/emulator-run.schema.json) (generic QEMU guest runs, VIRT-009).

A schema validates data structure; it cannot verify that a person signed, a board was tested, a file is unmodified, or an operation is safe.

## Why classification is not one status

The older vocabulary mixed MODEL_ONLY, SOURCE_CLAIMED, OBSERVED, REPRODUCED, VERIFIED, RELEASED, BLOCKED and HARDWARE_LIMIT. These answer **different questions**. Combining them into a single enum could equate a simulated pass to an independently verified physical capability.

| Axis | Allowed values | Meaning |
|---|---|---|
| Origin | synthetic_model, external_source, physical_observation, derived_analysis | Where did the claim originate? |
| Verification | unverified, reproduced, independently_verified | What direct reproduction/independent confirmation exists? |
| Availability | not_assessed, supported, blocked, unsupported | Is a capability available on the **specific scoped target**? |
| Risk | L0, L1, L2, L3 | What risk class applies to the operation? Never an authorization token |

**RELEASED** is a separate deployment lifecycle, not evidence verification. **HARDWARE_LIMIT** requires a strongly evidenced physical limitation and scope, not a fourth verification level. **HYPOTHESIS** is a claim type rather than a test result.

## Invariants

| Rule | Contract |
|---|---|
| A synthetic run is never physical proof | origin=synthetic_model, verification=unverified, availability=not_assessed, risk_level=L0 |
| External source claims aren't silently reproduced | origin=external_source and verification=unverified until a separate physical study produces a different observation record |
| Physical observation needs target evidence | Board fingerprint, measurement provenance and independently reviewed test artifacts before a VERIFIED label |
| Status fields are not permissions | LAB service controls, a separate authenticated approval decision and independent recovery remain necessary |
| Failed simulation is not hardware failure | Preserve the failed virtual run with missing assertions and model-only labels |
| UI mode does not change authority | Inspectors and hidden widgets can neither grant nor revoke physical service access |
| An emulator run is not a model run or hardware evidence | Generic QEMU guest runs use the separate emulator-run report: origin=derived_analysis, verification=unverified, availability=not_assessed, risk_level=L0, bc250_hardware=false; never the MODEL_ONLY envelope |
| Legacy MODEL_ONLY field is a display alias | Use the classification axes for new clients; no automatic version 0.1 result promotion |

## Conversion from earlier labels

| Older label | Canonical interpretation |
|---|---|
| MODEL_ONLY | origin=synthetic_model; verification=unverified; availability=not_assessed |
| SOURCE_CLAIMED | origin=external_source; verification=unverified |
| OBSERVED | origin=physical_observation; verification depends on evidence |
| REPRODUCED | verification=reproduced on fingerprinted target |
| VERIFIED | verification=independently_verified with reviewer and second-context proof |
| RELEASED | Deployment/release status tracked separately |
| BLOCKED | availability=blocked with a scoped reason |
| HARDWARE_LIMIT | Evidenced physical limitation for a specific target, with explicit uncertainty |

## Compatibility and enforcement plan

- The simulation evidence envelope is v0.2 and requires a classification plus bounded synthetic fault input, ordered virtual events and observed/missing assertions.
- Rust bc250-core declares typed origin, verification, availability and risk enums; cross-language identity must be checked before retiring Python fixtures.
- Board fingerprint records separately store competing source variants and human observations; a user-entered human_review_claimed field never establishes an authenticated approval.
- Future artifact registry must bind content hash, actual source revision, device fingerprint, actor identity, independent review and recovery proof.
- These are source and model contracts only; no physical BC-250 test or autonomous high-risk operation has been authorized by this document.

See [capability evidence](CAPABILITY-EVIDENCE.md), [safety](SAFETY.md), [UI platform](UI-PLATFORM.md), and [schema regression tests](../tests/test_evidence_contract.py).
