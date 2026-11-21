# Milestone roadmap

- **M0 — Commissioning:** Inspect PSU switch and fan wiring, test stock boot, measure thermal and electrical baseline.
- **M1 — Stable/recoverable console:** TV output/audio, controller UX, known-good boot and attended rollback.
- **M2 — Agent laboratory:** Off-device orchestrator, scoped target worker, manifests, approval gate, immutable logs, bounded experiments.
- **M3 — Platform improvements:** Governor, ACPI, graphics/memory compatibility and reversible unlocks, each with regression tests.
- **M4 — GPU compute:** Reproduce Vulkan and patched ROCm reference, validate mathematical correctness, profile failure recovery.
- **M5 — VCN research:** Reproduce upstream state, investigate power/clock/reset dependencies, ring tests, decoding if possible.
- **M6 — Community distribution:** Repeatable installer, compatibility data from more than one board, documented recovery, license audit.

## Exit gates
Never advance to unattended destabilizing tests without demonstrated independent recovery. Never call VCN functional until decoded frames are validated. Never call GPU compute functional until numerical outputs are verified. Publication of a negative finding is a valid research outcome.