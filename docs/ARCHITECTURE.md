# Architecture

## Off-device control plane
Maintains Git history, isolated builds, agent research, experiment scheduling, immutable artifacts, policies and approval decisions.

## BC-250 target
Stable OS for daily use and separately bootable experimental OS. A narrowly scoped worker runs authenticated, allowlisted test manifests. No network-exposed unrestricted root shell.

## Independent recovery
A separate device or physically supervised recovery mechanism must prove boot selection, logging and power restoration before unattended kernel/firmware-risk experiments. Power cycling alone is not proof of recoverability.

## Evidence model
Device -> Configuration -> Hypothesis -> Experiment -> Test run -> Artifacts -> Finding -> Patch -> Regression -> Release.

Capture hardware revision, BIOS/SMU versions, kernel and Mesa/ROCm revisions, clocks, active cores/CUs, thermal conditions, test inputs, output hashes and exact failure logs.

## Interfaces
TV: game/controller UX. Phone: health and approvals. Engineering console: full logs and provenance. Shared backend; separate access controls.

## Initial stack
Python controller and analysis, Rust restricted worker when implemented, SQLite metadata, Git versioning, versioned binary/artifact storage. These are design decisions, not implemented claims.