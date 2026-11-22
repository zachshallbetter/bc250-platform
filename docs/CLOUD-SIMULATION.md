# BC-250 Cloud Digital Twin — synthetic simulation service

**Status:** Rust service and tests. Railway deployment is confirmed only after the deployment reaches SUCCESS and `/v1/self-test` responds with all seven synthetic checks passing.

This service is a deliberately small **discrete-event board-control simulator**, not a BC-250 VM, x86 CPU emulator, GPU/VCN emulation, firmware implementation, electrical simulator, real-time controller, or hardware-protection assurance. Its entire codebase is restricted to L0 model-only operations.

## Modeled subsystems

| Device/reference | Synthetic behavior | Explicit limitation |
|---|---|---|
| PSU / Renesas ISL69247 / ISL95712 | Startup, CORE/GFX and MEMIO PGOOD, loss/timeout | No voltage, current, PMBus register semantics or sequencing calibration |
| BIOS_A1 + SIO1_R | Source-qualified Macronix/Winbond part candidates, synthetic fixture presence, identity conflict | No real SPI command, JEDEC read, flash storage or executable firmware |
| Nuvoton NCT6686D | Virtual tach, fan-failure notification, watchdog-triggered shutdown | No RPM/PWM curve, real firmware, GPIO or timing |
| Micron GDDR6 packages | Virtual training outcome and injected training failure | No memory clock, data, timings or error-correction behavior |
| AMD Robin APU + Bolton FCH | Virtual boot readiness and I/O enumeration event | No CPU/GPU instruction execution, GPU memory, PSP/SMU, PCI device or QEMU machine |
| GenCAD/community variant registry | Two selectable source profiles; exact source hashes and original conflicting strings preserved | Neither profile is confirmed populated on any particular physical PCB |

The seven-source discrepancy registry remains in [chip variants](../research/chips/VARIANTS.md). Avoid publishing the full third-party CAD in the cloud image.

## Cloud API

| Method and path | Response |
|---|---|
| `GET /` | Service summary and navigation |
| `GET /healthz` | Lightweight liveness |
| `GET /v1/model` | Fidelity, limitations, source revisions, bounded configuration |
| `GET /v1/components` | Source-claimed device catalog with physical verification flags |
| `GET /v1/scenarios` | Six allowlisted scenarios, limits and sample request |
| `POST /v1/simulations` | Deterministic trace, component end states, expected/observed/missing assertions and SHA-256 |
| `GET /v1/self-test` | Seven bounded cloud-side model checks, including a negative test |

### Example

```bash
curl -sS "http://localhost:8080/v1/model"
curl -sS -X POST "http://localhost:8080/v1/simulations" \
  -H "Content-Type: application/json" \
  -d '{"scenario":"fan_tach_loss","variant_profile":"community","fault_tick":6,"max_ticks":12}'
```

The request shape is closed: **scenario required**, optional `variant_profile` from `gencad|community`, `max_ticks` from 1–32 and `fault_tick` from 1–32 subject to scenario rules. Unknown fields such as `target_environment`, `approval_id`, `command`, `register_address`, `firmware_path` or `voltage` are rejected. HTTP request bodies are capped at 8 KiB. No file upload, arbitrary command, device I/O, physical runner, tenant state, database, secret, authentication service or executable firmware is included.

**Never interpret `success: true` as physical hardware proof.** It means this fictional experiment's own expected assertions were met by the bounded simulation. Negative requests may return HTTP 200 with `success: false`, preserving the failed experiment evidence.

### Scenario matrix

| Name | Expected synthetic behavior |
|---|---|
| `nominal_boot` | Rails, SPI fixture, fan, memory and APU become ready |
| `power_good_timeout` | Missing PGOOD triggers a virtual shutdown |
| `fan_tach_loss` | Fan tach disappears after synthetic startup; model stops |
| `memory_training_failure` | Virtual GDDR6 training fails; boot blocked |
| `flash_identity_conflict` | Community/GenCAD SPI identity ambiguity remains; human review requested |
| `watchdog_timeout` | Modeled Nuvoton watchdog invokes a synthetic shutdown |

## Test / cloud release

The repository Dockerfile **runs `cargo test --workspace --all-targets` during the build**, then compiles `bc250-cloud` in release mode. A failing Rust test fails the cloud image build. Railway's `healthcheckPath` is `/v1/self-test`, which returns HTTP 500 if any of the six positive or one negative self-tests fails.

```bash
cargo test --workspace --all-targets
cargo run -p bc250-cloud
python -m unittest discover -s tests -v
```

The Cloud API is stateless; each request has deterministic trace content and result hashes for identical model version, selected source profile and bounded input. No distributed job queue, persistent history or multi-user experiment authorization is claimed.

## Safety / publication

- Port binding honors `PORT` for Railway, defaults to 8080.
- The release image runs as an unprivileged Linux user and excludes proprietary CAD, firmware and device adapters.
- Public access is suitable **only for synthetic, bounded, non-sensitive input**. Do not submit personal device identifiers, real firmware images or private research uploads. No production-grade rate limiting or account authentication exists; put behind an authenticated gateway before exposing expensive or sensitive future experiments.
- No live BC-250, BIOS contents or electrical telemetry is reached by the service.
- The repository still lacks a chosen top-level code redistribution license; do not interpret cloud deployment as an open-source licensing decision.

## Next iteration

Move from static synthetic component assertions toward a typed graph-backed device model, event replay with durable content-addressed artifacts, known virtual clock semantics, real model verification, optional per-session experiments and interactive workbench scenes. Integrate real hardware only via a separate independently approved runner after actual board inspection, electrical clearance and recovery proof.
