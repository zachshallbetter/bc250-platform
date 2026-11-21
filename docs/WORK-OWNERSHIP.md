# Work ownership before project grouping

These are **technical workstreams**, not schedule projects or boards. They share a common experiment infrastructure and evidence registry.

## Boundaries
- PLAT owns stock Linux and recoverable installation; CAP does not replace the machine inventory.
- FW owns actual platform-firmware validation and changes; CAP maps and grades possibilities without automatically altering firmware.
- GPU owns rendering, AMDGPU and reset implementation; SDK provides standard synthetic fixtures and developer tooling.
- COMP owns validated ROCm/Vulkan compute outcomes; SDK owns reproducible build/toolchain distribution.
- MEDIA owns **dedicated VCN**; MEDIA2 owns independent CPU/compute media and remote streaming.
- PWR owns safety-critical cooling and actual governor operation; CAP catalogs limits, not new unsafe power settings.
- UX owns the stable TV experience; CONSOLE may build an opt-in original launcher and experimental PS5-compatible runtime.
- LAB owns authentication, approvals, experiment runner, provenance, audit trail and independent recovery integration.
- CAP owns capability taxonomy and evidence grades shared across all workstreams.

## Change-review rule
Cross-workstream patches should identify the capability owner and affected supporting workstreams. A proposed new ticket should first search for the same outcome with different subsystem language. Duplicate outcomes should be consolidated into existing owner work rather than assigned to another group.

## Release gating
Safety and correctness are acceptance requirements independent of workstream: stock boot recovery, numeric/image correctness, bounded temperature measurements, licensing/provenance and reliable fallback. The agent may recommend release readiness but cannot approve its own high-risk hardware experiments or unilaterally redefine the gates.

## Backlog structure
Each record has `id`, `workstream`, `priority`, `depends_on`, `execution_stage`, `outcome_type`, `risk_level`, `safety_gate`, `acceptance`, and `definition_of_done`; `scope_note` is optional. Tickets filed on GitHub use the same ID and refer to canonical JSON. Workstream grouping and project membership are intentionally separate future decisions.
