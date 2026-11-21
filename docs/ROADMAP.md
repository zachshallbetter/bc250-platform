# Milestone roadmap

- **M0 — Commissioning:** Inspect PSU switch and fan wiring, test stock boot, measure thermal and electrical baseline.
- **M1 — Stable/recoverable console:** TV output/audio, controller UX, known-good boot and attended rollback.
- **M2 — Agent laboratory:** Off-device orchestrator, scoped target worker, manifests, approval gate, immutable logs, bounded experiments.
- **M3 — Platform improvements:** Governor, ACPI, graphics/memory compatibility and reversible unlocks, each with regression tests.
- **M4 — GPU compute:** Reproduce Vulkan and patched ROCm reference, validate mathematical correctness, profile failure recovery.
- **M5 — VCN research:** Reproduce upstream state, investigate power/clock/reset dependencies, ring tests, decoding if possible.
- **M6 — Community distribution:** Repeatable installer, compatibility data from more than one board, documented recovery, license audit.

## Parallel CONSOLE research track
- **C0 — Source audit and constraints:** Validate BC5/Kyty lineage, build evidence, rights and hardware gaps.
- **C1 — Legal fixtures:** Open independently created fixtures for loading, graphics, services, input and audio.
- **C2 — GPU/runtime feasibility:** Supervised native GPU experiments with independent correctness gates.
- **C3 — Product integration:** Original controller-first interface and per-title compatibility reports.
- **C4 — GTA VI feasibility gates:** Official platform and access confirmation, dependent runtime capability assessment, authorized title evaluation only if prerequisites are met.
- **C5 — Stretch outcome:** Correct, stable, independently verified game scenes and measured frame times if technically and legally possible. No promised launch or playability.

CONSOLE C2 depends on M1/M2 recovery readiness and GPU baseline. C4 cannot skip C0–C3. See CONSOLE-COMPATIBILITY.md and CONSOLE-DECISIONS.md.

## Exit gates
Never advance to unattended destabilizing tests without demonstrated independent recovery. Never call VCN functional until decoded frames are validated. Never call GPU compute functional until numerical outputs are verified. Never advertise a console title as playable merely because it launches. Publication of a negative finding is a valid research outcome.