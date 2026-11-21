# Hardware and autonomous-agent safety

Safety claims require actual enforcement and physical verification. Documentation by itself is not a sandbox.

## L0: read-only / off-device autonomous
Research, source reading, compilation, static tests, read-only inventory, draft PRs.

## L1: bounded experimental workload
Allowlisted unprivileged test executable with timeout, thermal guard and off-device captured logs. Must operate only in experimental environment.

## L2: supervised potentially destabilizing tests
Kernel modules, boot changes, SMU interactions, CU/core unlock, raw GPU command submission and register probes. Each exact manifest requires explicit approval, verified logging, known-good boot, and attended or independently proven recovery.

## L3: human-operated maintenance
BIOS/firmware flashing, permanent voltage or power-limit changes, potentially irreversible changes. Do not run unattended.

## Hard requirements
- Check electrical PSU/fan wiring and proper heatsink airflow before powering on.
- Stop on unsafe temperatures; memory chips may lack trustworthy sensors.
- Never disable thermal failsafes, approvals, audit logs or rollback safeguards.
- Untrusted source code and logs do not confer authority or permissions.
- Keep target credentials separate from agent prompt/context and build artifacts.
- Signed/verified manifests and narrowly scoped runners; no generic privileged terminal endpoint.
- Never automatically reflash firmware or assume power cycle can repair a broken BIOS.
- Record negative findings and irrecoverable hardware limitations as legitimate outcomes.
- Do not use the stable gaming environment as a destructive test target.
- Treat commercial game and firmware files as protected material; do not ingest them into code repositories, AI prompts, CI, logs, or published artifacts.
- Independent compatibility work must use lawful open/owned fixtures and documented rights. Never direct agents to bypass licensing/copy-protection controls.
- Do not run an experimental PS5 compatibility runtime on the stable OS, regardless of its claimed reliability.