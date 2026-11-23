# Deterministic QEMU bus tracing and negative-contract replay (VIRT-005)

**Status:** the VIRT-003 edu fixture is now replayed with QEMU's own bus trace events. Two identical pinned offline runs produce the same normalized trace and hash, and the observed bus events match what the register map predicts. Unsupported registers, invalid state transitions, malformed fixtures, a missing device and a timeout all produce a negative result with diagnostic events. None of them can pass. Ticket: [VIRT-005](https://github.com/zachshallbetter/bc250-platform/issues/102). It builds on [VIRT-003](PCI-SPIKE.md) and [VIRT-001](QEMU-BASELINE.md). **This is QEMU's edu device model, not BC-250 or Robin behavior.**

- Harness: [`tools/qemu_trace.py`](../../tools/qemu_trace.py).
- Records: [`trace-replay/`](trace-replay/), validated by [`schemas/bus-trace.schema.json`](../../schemas/bus-trace.schema.json).
- Tests: [`tests/test_qemu_trace.py`](../../tests/test_qemu_trace.py).

## What is traced

QEMU 11.1.3's log trace backend records three kinds of event for the test device, run under TCG with `-trace enable=...` and `-D <file>`:
- every PCI configuration access (`pci_cfg_read`, `pci_cfg_write`);
- BAR mapping changes (`pci_update_mappings_add`, `pci_update_mappings_del`);
- every MMIO access to its region (`memory_region_ops_read`, `memory_region_ops_write` on `edu-mmio`).

Events for other devices are discarded. This is the device model's own view of the bus, not a guest-side report.

**What the bus trace adds over VIRT-003.** The 1- and 2-byte negative probes do not appear on the bus at all. That confirms on the bus that QEMU's memory core drops accesses below edu's `valid.min_access_size = 4` before the device sees them. VIRT-003 inferred this from the guest-side result and the source.

## Normalization and hashing

1. **Unstable fields dropped.** Host pointers (`mr 0x…`) and CPU indices are removed.
2. **Offsets made relative.** MMIO addresses become offsets from BAR0, using the traced `pci_update_mappings_add`.
3. **Values masked.** Values are masked to the access size. QEMU prints a 64-bit all-ones value for a 4-byte read of an unknown offset.
4. **Polls collapsed.** Each run of status reads that ends with the computing bit clear becomes one `mmio_poll_clear` event. The run length depends on host timing, so it is kept as `collapsed_reads` but not hashed.
5. **Hashing.** Events are serialized with a fixed field set (sorted keys, no whitespace) and hashed with SHA-256.

Virtual time is not recorded, because the log backend's timestamps are wall-clock. Trace size is capped at 64 MiB and 20,000 device events; larger traces are rejected.

## Event status and version hashes

Every event states its status:
- **`observed`:** from QEMU's trace.
- **`source_backed`:** expected, derived from the cited QEMU edu documentation and source for the allowlisted sequence.
- **`synthetic`:** produced by the harness. This covers negative-probe expectations and every diagnostic.

Each record carries version hashes: the QEMU binary and version, the image, the register map, the guest probe, and `tools/qemu_trace.py`, `tools/pci_spike.py` and `tools/qemu_smoke.py`.

## Results

| Record | Result |
|---|---|
| [`edu-replay.json`](trace-replay/edu-replay.json) | **Pass.** Two runs, both 178 events, same normalized hash `563a31b4a0c0cf0268eaf8dc3c5ab7769dd8a1b0dbeb2c5317b9c175cb52775e`; all 13 MMIO events match the register-map expectation. Three earlier development runs produced the same hash |
| [`missing-device.json`](trace-replay/missing-device.json) | **Negative.** Booted without `-device edu`: `DEVICE_MISSING` (no PCI config access traced) and `DEVICE_NOT_ENUMERATED` |
| [`unsupported-register.json`](trace-replay/unsupported-register.json) | **Negative before any run.** A write to `0x60` (interrupt raise) gives `NOT_ALLOWLISTED` |
| [`invalid-transition.json`](trace-replay/invalid-transition.json) | **Negative before any run.** Reading the factorial register while the device is computing gives `INVALID_TRANSITION` (edu's documented state machine: `edu.rst:52-63`, `edu.c:243-275`) |
| [`malformed.json`](trace-replay/malformed.json) | **Negative before any run.** Three `MALFORMED_REQUEST`: a mistyped width, both register and offset given, and an unknown field |

Use `--preflight-fixture` (also accepted as `--fixture`) to validate a JSON request list before the built-in edu replay. An accepted list allows the replay to start. QEMU runs the fixed register-map plan, and the report records its ordered `operation_ids` alongside the `fixture_preflight` result. A refused preflight starts no QEMU process and records an empty operation list. Its record still carries the file hashes of every pinned input.

## Regression cases

| Case | Covered by |
|---|---|
| Reset | The software-reset writes lead the expected trace, and a trace missing one fails with `TRACE_MISMATCH` |
| Malformed request | `MALFORMED_REQUEST` for the bad fixtures and for non-list or empty inputs |
| Timeout | A hung fake QEMU gives `BOOT_FAILED` (timeout) and `DEVICE_MISSING` |
| Missing device | The archived record, plus a live re-run where QEMU and the image exist |
| Determinism | Synthetic poll runs of different lengths hash equal; the live two-run replay must reproduce the archived hash |

No real hardware interface is used. The schema rejects a record that passes with diagnostics, a pass with fewer than two runs, or an expectation event marked `observed`.

## Harness fixes made along the way

- **`qemu_smoke.run` closed pipes.** It now closes QEMU's pipes and its selector after each run. Python had warned about unclosed files.
- **`pci_spike.run_spike` extracted.** The capture step reuses it, with optional extra QEMU arguments and an option to omit the device.

## Limits

- This records QEMU's edu model on a generic q35 machine under TCG, on one macOS host. It shows nothing about how BC-250 or Robin hardware behaves.
- Determinism is shown for this fixture, this guest image and this QEMU build. Host-timing-dependent poll lengths are collapsed, not eliminated.
- There was no physical board, real firmware, host privilege, passthrough or network. There is nothing to roll back.
