# Evidence and validation methodology

## Legacy presentation labels — use canonical independent axes

The historical claim labels below are useful for humans but are **not** one machine-readable status enum. Implementations must use [evidence origin / verification / availability / risk](EVIDENCE-CONTRACT.md) and [JSON Schema](../schemas/evidence-classification.schema.json). In particular, MODEL_ONLY is not physical observation, RELEASED is a deployment stage, BLOCKED is availability, and a hardware limit requires independently evidenced scope.

## Claim grades

- **HYPOTHESIS:** inferred or suggested; not supported by an experiment.
- **SOURCE_CLAIMED:** external author reports success; reproduction, board revision and tests may be unknown.
- **REPRODUCED:** repeatably observed on a pinned reference BC-250 with archived logs.
- **VERIFIED:** independent second environment/reviewer confirms output, correctness and limitations.
- **RELEASED:** packaged with documented safety, version constraints and regression tests.
- **BLOCKED:** specific software, access, policy or instrumentation blocker identified.
- **HARDWARE_LIMIT:** physical absence or demonstrated irreparable fault, supported by strong evidence.

## Gates for each capability

1. Inventory non-invasive identifiers; archive source claims with revision and date.
2. Determine whether the prerequisite IP block is physically present.
3. Test discoverability using read-only, documented probes.
4. Verify initialization using reversible, tightly scoped action after approval if needed.
5. Validate real work output against an independent software/reference baseline.
6. Run reliability and thermal testing with safely instrumented board.
7. Compare performance/power/latency to stock and record regressions.
8. Integrate a packaged opt-in capability with known-good fallback.
9. Seek independent reproduction and upstream review.

## Required evidence fields

Device anonymized ID; board PCB revision; BIOS/SMU/PSP version hashes; kernel/firmware/driver/LLVM/toolchain revisions; active CPU cores/GPU CUs; power and thermal profile; operating state; manifest; inputs and expected outputs; artifacts and test hashes; measured deltas; failure/recovery evidence; license/provenance notes.

## Negative results and uncertainty

Do not discard failures. Preserve nondestructive logs, classify as timeout/illegal instruction/incorrect output/recovery failure/hardware uncertainty and link to original hypothesis. Mark *not observed* rather than *impossible* absent sufficient evidence.

## Safety boundaries

Read-only probes are not automatically safe if they read unstable registers or require risky buses. Any privileged register access, memory timing modifications, firmware replacement or potentially hanging hardware path goes through documented authorization. The agent cannot assign its own risk classification unilaterally.

## No false hardware claims

A driver feature bit, patent, PS5 lineage, README assertion or firmware menu item does not establish BC-250 functionality. Display/adapter, memory thermal sensors, ECC, codec and security features require observed tests on the relevant board.

## Source disagreements and variant fidelity
A component or net can have multiple source-qualified candidate descriptions. Maintain raw literal wording, source URL or file hash, upstream revision, model/board-revision scope and an unresolved/resolved status. Never promote a CAD part number over community-observed markings by default, nor reinterpret a community typo silently. The cross-source record lives in [VARIANTS.json](../research/chips/VARIANTS.json) and [VARIANTS.md](../research/chips/VARIANTS.md). Contradictory claims about power-good versus power-switch signals, SPI programming pins, bus pin orientations, or memory/flash part identity are safety-relevant and must not be used for physical control until independently confirmed.
