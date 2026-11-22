# Smallest safe PCI/MMIO device spike (VIRT-003)

**Status:** a generic Linux guest under QEMU TCG enumerates a PCI test device and runs one allowlisted reset/read/write sequence. It also runs deliberate negative probes. Every access is checked against a committed register map, and requests outside the map are refused before they reach the guest. The device is QEMU's own `edu` test device, so no QEMU rebuild was needed. **Nothing here is a Robin GPU register, and amdgpu does not bind.** Ticket: [VIRT-003](https://github.com/zachshallbetter/bc250-platform/issues/100). It builds on [VIRT-001](QEMU-BASELINE.md) (guest baseline) and [VIRT-002](ROBIN-DEVICE-CONTRACT.md) (device contract).

- Register map and allowlist: [`pci-spike/edu-register-map.json`](pci-spike/edu-register-map.json).
- Archived run trace: [`pci-spike/edu-spike-trace.json`](pci-spike/edu-spike-trace.json).
- Both are validated by [`schemas/pci-spike.schema.json`](../../schemas/pci-spike.schema.json).
- Harness: [`tools/pci_spike.py`](../../tools/pci_spike.py). Tests: [`tests/test_pci_spike.py`](../../tests/test_pci_spike.py).

## Why `edu`

QEMU's documented educational device needs no QEMU rebuild:

| Property | Value | Source |
|---|---|---|
| PCI ID | `1234:11e8`, revision `0x10`, class `0x00ff00` | `edu.c:423-433` |
| BAR0 | 1 MiB MMIO | `edu.c:391-393` |
| Register map | identification, liveness, factorial, status, interrupt and DMA registers | `docs/specs/edu.rst:44-90` |

Both files are pinned at QEMU `v11.1.3` (`005c61c0ef6f`), the release installed for VIRT-001, with SHA-256 recorded in the map.

edu meets the contract honestly for a spike: the guest sees a real PCI function with a BAR and documented register semantics. It also has a **test-only identity**, as the ticket requires until reliable Robin IDs exist.

`pci-testdev` and `ivshmem` were not used. Neither has a register map with documented read-back semantics to check a sequence against.

## Link to the Robin contract

The VIRT-002 contract has no source-backed Robin register semantics yet. The map records this explicitly, each field with `emulated: false`:
- **`gpu.bars`:** unknown.
- **`pci.gpu`:** `1002:13fe` rests only on community reports and is deliberately not presented to the guest.
- **`gpu.ip_discovery_table`:** unknown, so amdgpu cannot bind.

Every allowlisted register is therefore labelled `simulator_only_fixture` with `contract_link: gpu.bars`. The trace labels every negative access `negative_probe`. The schema has a `robin_source_backed` value for future use, but rejects it for every current operation. It also rejects `amdgpu_binding_claimed: true`.

## How it runs

1. **Validation.** `validate_request` checks every planned access against the map and refuses with a fixed code: `UNMAPPED_OFFSET`, `NOT_ALLOWLISTED`, `INVALID_WIDTH`, `MISALIGNED`, `READ_ONLY`, `WRITE_ONLY` or `INVALID_KIND`. The interrupt-raise register (`0x60`) and all DMA registers are excluded, because DMA would let the device write guest memory.
2. **Probe build.** The validated plan becomes a tiny original x86-64 Linux program of about 900 bytes.
   - It is assembled with the installed llvm-mc 23.1.5, with no linker and no relocations, and wrapped in a minimal read+execute ELF.
   - It maps BAR0 through sysfs `resource0` and performs exactly the planned accesses at their exact widths, one trace line per access.
   - The build is deterministic: probe SHA-256 `914089a2…afde`.
3. **Boot.** The guest boots under TCG via `tools/qemu_smoke.py`, with `-device edu` and the probe on a read-only virtual FAT drive (QEMU's `vvfat`, attached as `virtio-blk-pci`). A fixed shell script finds edu by ID, prints its enumeration, mounts the drive read-only, runs the probe and powers off.
4. **Pass condition.** Every line is compared with the map. A wrong value, missing line, poll timeout, probe error, wrong enumeration or BAR size, or a boot timeout fails the run with exit status 1, and the serial log is kept.

## Results (archived trace; three consecutive runs gave the same values, about 12.5 s each under TCG)

Enumeration: `0000:00:01.0`, `0x1234:0x11e8`, rev `0x10`, class `0x00ff00`, BAR0 `0xfea00000-0xfeafffff` (1 MiB).

| Step | Access | Observed | Meaning |
|---|---|---|---|
| reset.status | write 0x20 ← 0 | – | software reset: clear raise-on-factorial |
| reset.irq_ack | write 0x64 ← 0xffffffff | – | software reset: acknowledge all interrupts |
| read.irq_status | read 0x24 | 0 | no pending interrupt |
| read.id | read 0x00 | `0x010000ed` | edu version 1.0 |
| write/read.liveness | 0x04 ← `0x12345678` | `0xedcba987` | inverse read-back |
| write.factorial / poll / read | 0x08 ← 5, poll 0x20 bit 0 | 120 | 5! |

edu registers no device reset handler. "Reset" is therefore a documented software sequence that returns the allowlisted registers to a known state; the map records this with `reset_handler: false`. The guest also offers no sysfs `reset` attribute for the function.

## Negative probes (deterministic)

| Probe | Observed | Why |
|---|---|---|
| read 0x10 (inside BAR0, not implemented) | `0xffffffff` | edu returns all ones for unknown offsets (`edu.c:195-241`) |
| read 0x00 with width 1 / 2 | `0` / `0` | edu declares `valid.min_access_size = 4` (`edu.c:306-319`), so QEMU's memory core rejects these accesses before edu's handler runs |
| read 0x00 with width 8 | `0xffffffffffffffff` | an 8-byte access passes the memory core, but edu returns all ones below 0x80 |
| write 0x00 (RO) then read | `0x010000ed` | the write is ignored |

On the width-1 and width-2 reads, I initially expected all ones from edu's handler. The first live run showed 0. The source explains why: QEMU's memory core enforces the access-size check first. The map now records the observed value with that citation.

Requests the host refuses and never issues to the guest:
- `0x100000`, beyond BAR0: `UNMAPPED_OFFSET`;
- `0x1000`, beyond the probe's 4 KiB mapping: `UNMAPPED_OFFSET`;
- `0x60`, interrupt raise: `NOT_ALLOWLISTED`;
- `0x98`, DMA command: `NOT_ALLOWLISTED`;
- width 3: `INVALID_WIDTH`;
- `0x02` with width 4: `MISALIGNED`;
- a sequence write to the RO identification register: `READ_ONLY`.

## Tests

- **Without QEMU:** refusal codes and the documented refusals; plan validation; ELF header and assembly shape; deterministic probe build (only if llvm-mc is present); trace evaluation on original synthetic serial logs; the absence of passthrough or acceleration arguments; and schema rejection of overclaims.
  - Overclaims checked: `amdgpu_binding_claimed`, a `robin_source_backed` label on a current operation, a non-TCG accelerator, a Robin label, and an emulated contract field.
  - Synthetic-log cases: pass, wrong value, missing line, nonzero probe exit, missing enumeration, missing markers, and poll timeout.
- **Live spike:** runs only where QEMU, llvm-mc/llvm-objcopy and the verified guest image exist. Set `BC250_QEMU_IMAGE` or use `firmware-dumps/virt/`. Otherwise it skips with a stated reason. Its observed values must equal the archived trace.
- **Harness fix found along the way:** `qemu_version()` now runs the binary with stdin closed. The VIRT-001 fake-QEMU test could otherwise wait on an inherited open stdin and time out intermittently. That was the one-off error noted in #135.

## Limits

- QEMU's edu device is a stand-in PCI function. Its identity, BAR and register semantics are QEMU fixtures, not Robin values. Nothing shows how a Robin GPU or the BC-250 would respond.
- Generic q35 guest under TCG, on one macOS host. There was no physical board, real firmware, host privilege, passthrough or guest network. Guest root inside the disposable live image was used to map the BAR.
- There is nothing to roll back.
