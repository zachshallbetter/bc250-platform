# VIRT-011: `NCT6686DPeiInit` executed against a virtual Super I/O

> **Host firmware executed against a virtual SIO interface.** The BC-250 BIOS's own `NCT6686DPeiInit` PEIM ran in a sandboxed CPU emulator, and a software model answered every port and MMIO access. This is not hardware evidence. It says nothing about the Super I/O's own program, physical register behavior or fan safety.

**Status:** reproduced offline on 2026-11-21 with [`tools/sio_exec.py`](../../tools/sio_exec.py) 0.1 and [`tools/sio_exec_worker.py`](../../tools/sio_exec_worker.py) 0.1. Every value is **emulated and unverified**. Ticket: [VIRT-011](https://github.com/zachshallbetter/bc250-platform/issues/112), authorized by the maintainer for this module only. Static reference: [CAP-019, NCT6686D BIOS initialization](NCT6686D-BIOS-INIT.md). Related planning (not changed here): [VIRT-004](https://github.com/zachshallbetter/bc250-platform/issues/101), execution feasibility, and [VIRT-008](https://github.com/zachshallbetter/bc250-platform/issues/105), the virtual SIO contract.

**The EC's own program stays blocked.** The NCT6686D runs its own microcontroller program from a separate SPI flash (`SIO1_R`). That image has not been acquired (FW-001), so it is not executed here, and nothing in this note covers what that program does with the values the BIOS writes.

## Inputs

| Item | Value |
|---|---|
| Images | `BC250_3.00.ROM` `07595ca3…045c`, `BC250_3.00_CHIPSETMENU.ROM` `48fbe5d3…40b5`, both checked against the private `SHA256SUMS` before extraction |
| Module | `NCT6686DPeiInit`, GUID `9029f23e-e1ee-40d1-9382-36dd61a63eaa`, same bytes in both images |
| Payload | IA-32 TE, 1568 bytes, SHA-256 `f648720f09ab96a1b692c3ae795899fc69a28a84f18a1c9893604cb70f3a5634` (pinned with `--payload-sha256`; the worker re-checks it) |
| Placement | Linked image base `0x09EDF014`, mapped at `0x09EDF194` with entry `0x09EDF234`. The base is a DRAM address, consistent with the PSP copying the PEI volume into memory before x86 runs; the module runs at its linked address, so no relocation is applied |

The payload, the full traces and the comparison files stay in git-ignored `firmware-dumps/virt-011/`. Nothing here reaches CI or the cloud workbench. This note lists only port addresses, MMIO addresses and values, with no code bytes or disassembly.

## Environment

| Component | Version / setting |
|---|---|
| Emulator | Unicorn 2.1.3 (PyPI `unicorn==2.1.3`, binding and core 2.1.3), in a private venv at `firmware-dumps/emu-venv`; `libunicorn.2.dylib` SHA-256 `39cfb44e…4ed7` |
| Host | macOS (Darwin 27.2.0, arm64), Python 3.13.18 |
| Runner / worker | `tools/sio_exec.py` 0.1, `tools/sio_exec_worker.py` 0.1 |
| Stub and model versions | PEI services `0.1`, SIO model `nct6686d-config-0.1`, ECAM model `fch-lpc-d14f3-0.1`, CPU environment `ia32-flat-0.1` (each recorded in every trace) |
| Limits | 1,000,000 instructions, 1 MiB guest memory (81,920 bytes mapped), 20 s wall clock, 15 s CPU, 512 MiB resident memory |
| Sandbox | `sandbox-exec` profile, SHA-256 `3acf941d…85d1` for this interpreter path (the profile embeds the interpreter path, so the hash changes with it) |

### Isolation

The parent parses the image and extracts the payload. It never runs firmware code. The emulator runs in a separate worker process:

- **Sandbox.** macOS `sandbox-exec` denies network, socket creation, file writes, fork, exec (except the interpreter itself), IOKit, `/dev/mem`, `/dev/kmem` and raw disks. Without a sandbox backend (for example on a Linux CI host) the runner refuses to start. There is no unsandboxed fallback.
- **Privilege.** The worker runs as the invoking user, with an empty environment and `cwd=/`, using `python -I -B`. Both the runner and the worker refuse to run as root.
- **Limits.** rlimits set CPU time, a file size of 0, no core dumps and 64 descriptors. macOS does not enforce `RLIMIT_AS`/`RLIMIT_DATA` (setting them fails), so the parent polls the worker's resident memory and kills it past the limit. The parent also kills it on wall clock. The instruction limit and the guest memory map are enforced inside the emulator.
- **Retained trace.** The worker streams each event as it happens, so a killed run keeps every event up to the kill.

`tests/test_sio_exec.py` shows each of these in the sandboxed worker: TCP, UDP, file write, fork and exec fail with `PermissionError`, a `/dev/mem` open is denied, and the wall-clock, CPU and resident-memory limits each kill a worker and report the matching reason.

### What the model provides

Anything outside this list stops the run with a retained trace:

- **Ports 0x2E/0x2F:** the NCT6686D configuration interface (two `0x87` writes unlock it, `0xAA` locks it, then index/data with LDN select at `0x07`). Registers read back the last written value. The chip ID `0x20/0x21` reads `0xD440`, the `NCT6686D_ID` in the Linux `nct6683` driver (revision not pinned). Every other register returns `read_default`, a model assumption.
- **MMIO:** three dwords in the FCH LPC bridge config space (ECAM bus 0, device 0x14, function 3): `0x44`, `0x48` and `0x64`. They hold the written value and reset to 0, which is a model assumption. These three were added one by one, each after a run stopped on it with `unexpected_mmio`.
- **PEI services:** a table with the PI layout, where every function pointer, and every `CpuIo`/`PciCfg` PPI slot, is a trap. None is stubbed, because this PEIM calls none of them. Calling one stops the run with `unsupported_service`.
- **Stopping cases:** any other port or MMIO address, unmapped or protected memory, writes outside the module's data section, and machine-state instructions (MSR, CPUID, TSC, control/debug registers, descriptor tables, string I/O, software interrupts, far transfers, segment loads, HLT).

## Result

The entry point **returned `0` (EFI_SUCCESS) after 621 instructions**. It called no PEI service, made no access outside the model, and produced 67 events: 15 LPC-bridge MMIO accesses, then 52 Super I/O port accesses (45 table entries, 7 of them read-modify-write).

| Run | Runs | `trace_sha256` | `sio_port_trace_sha256` |
|---|---|---|---|
| Stock image, `read_default` 0x00 | 3 | `19af9956621e2597b67571fa44c766bd5b718e36ebed72e05902f17f42ea3f48` | `55d67f316fb5a4f269e3f020a13ccbb5bfdf0cd58dc873d1725a44823c3eb8a9` |
| Chipset-menu image, `read_default` 0x00 | 3 | same as above | same as above |
| Stock image, `read_default` 0xFF | 3 | `72d0d5e13dd8305746fef8c6ec2c4bb7fee0e6a321865f9cb32471ea007c4dec` | `870448d436ed16e7611b40f4237f89e2e2fda9dbf341b8d8bd31e76ea814d14f` |

Each set of three runs gave one hash. The two images give the same trace because the module bytes are identical. Hashes are SHA-256 over the ordered events in canonical JSON (keys sorted, compact separators, ASCII). The SIO hash covers only the `(direction, port, value)` sequence on 0x2E/0x2F. Changing `read_default` changes only the 7 masked writes and their reads: the path, the instruction count and every unmasked write stay the same.

### LPC bridge decode (before any Super I/O access)

| Access | Value written (`read_default`-independent; the bridge reset is the model's 0) |
|---|---|
| `0xE00A3044` (dword, read then write, twice) | `0x00000000`, then `0x20000000` |
| `0xE00A3048` (byte, read then write) | `0x01` twice, then `0x05` |
| `0xE00A304B` (byte, read then write) | `0x00` |
| `0xE00A3064` (word) | `0x0A00` |

**Interpretation (inferred).** The bit names come from coreboot's AMD common LPC definitions, revision not pinned: `0x44` bit 29 enables 0x60/0x64 keyboard-controller decode, `0x48` bit 0 enables 0x2E/0x2F Super I/O decode, bit 2 enables wide I/O range 0, and `0x64` is that range's base, 0x0A00 (it covers the EC window at 0x0A20). The values of the read-modify-writes rest on the model's reset value of 0.

## Comparison with CAP-019

`tools/sio_exec.py compare` decodes the init table again with CAP-019's own decoder (`tools/sio_init.py` 0.1): one 45-entry table. It predicts the port accesses the walker CAP-019 describes ("write the or-mask if the and-mask is 0, otherwise read-modify-write"), feeding in the reads the model answered, and checks them against the emulated trace in order.

**45 of 45 entries agree, with no Super I/O access beyond the table.** By step of CAP-019's section 1:

| CAP-019 step | Emulated | |
|---|---|---|
| Key `0x87`, `0x87` to 0x2E | same | agrees |
| Global `0x10` ← `0x00`; `0x13` ← `0x00`; `0x14` ← `0x00` | same | agrees |
| Global `0x11` and `0x7C`; `0x1D` and `0xF7` or `0x08`; `0x1B` and `0xF7` (twice); `0x24` and `0xF9`, `0x9F`, `0xF9` | a read, then `(read & and) \| or`, for each | agrees (the mask semantics hold for both read defaults) |
| LDN `0x0B`: `0x61` ← `0x20`, `0x60` ← `0x0A` (base 0x0A20), `0x30` ← `0x01` | same, same order | agrees |
| LDN `0x05`: `0x60/0x61` ← `0x0060`, `0x62/0x63` ← `0x0064`, `0x70` ← `0x01`, `0x30` ← `0x01` | same, same order | agrees |
| Exit `0xAA` | same | agrees |

**Disagreements and coverage differences.** No emulated port access contradicts the static sequence. The differences below are in coverage or precision, and each has an explanation:

1. **Reads.** The emulation shows the 7 reads behind the masked entries. CAP-019 records a mask for each and no read event. This is a matter of representation, not a conflict.
2. **Masked final values.** CAP-019 leaves these unresolved by design. In emulation they depend on the model's read default, because the real register contents are unknown:

   | Register | `read_default` 0x00 | `read_default` 0xFF |
   |---|---|---|
   | `0x11` | `0x00` | `0x7C` |
   | `0x1D` | `0x08` | `0xFF` |
   | `0x1B` (1st, 2nd) | `0x00`, `0x00` | `0xF7`, `0xF7` |
   | `0x24` (1st, 2nd, 3rd) | `0x00`, `0x00`, `0x00` | `0xF9`, `0x99`, `0x99` |

   Neither column is the board's value.
3. **LPC bridge MMIO.** CAP-019 mentions these writes from manual reading (`0xE00A3044`/`0xE00A3048`: 0x2E/0x2F, 0x60/0x64 and a wide range at 0x0A00) but emits no records for them. The emulation records them and agrees on those points. It also shows two accesses the note does not name: the byte at `0xE00A304B` and the base write at `0xE00A3064`.
4. **Chip ID never read.** The PEIM does not read `0x20/0x21`, and takes no detection branch on this path. The model's chip ID value plays no part in this trace.
5. **No PEI service, EC window or other port.** This matches CAP-019's count of two port-I/O sites in the module, both in the table walker. The EC window at 0x0A20 is used by `FanTuningPei`, which is not run here.

Agreement means the static decoder and the emulator read the same code the same way. It is not hardware validation, and both come from the same image files.

## Reproduce (private inputs)

```bash
python -m venv firmware-dumps/emu-venv && firmware-dumps/emu-venv/bin/pip install unicorn==2.1.3 jsonschema==4.23.0
```

```bash
firmware-dumps/emu-venv/bin/python tools/sio_exec.py run --rom firmware-dumps/roms/BC250_3.00.ROM --sha256sums firmware-dumps/roms/SHA256SUMS --payload-sha256 f648720f09ab96a1b692c3ae795899fc69a28a84f18a1c9893604cb70f3a5634 --repeat 3 --output firmware-dumps/virt-011/stock-p3.00.json
```

```bash
firmware-dumps/emu-venv/bin/python tools/sio_exec.py compare --rom firmware-dumps/roms/BC250_3.00.ROM --sha256sums firmware-dumps/roms/SHA256SUMS --payload-sha256 f648720f09ab96a1b692c3ae795899fc69a28a84f18a1c9893604cb70f3a5634 --trace firmware-dumps/virt-011/stock-p3.00.json --output firmware-dumps/virt-011/compare-stock-p3.00.json
```

Add `--read-default 0xff` to `run` for the sensitivity run. Traces follow [`schemas/sio-exec-trace.schema.json`](../../schemas/sio-exec-trace.schema.json).

## Tests

[`tests/test_sio_exec.py`](../../tests/test_sio_exec.py) uses only original synthetic IA-32 code ([`tests/sio_exec_fixture.py`](../../tests/sio_exec_fixture.py)):

- a deterministic run with a pinned port sequence and hash;
- stops on an unexpected port, a missing PEI service, unmapped memory, a write to code, an MSR read, the instruction limit, an unmodeled MMIO register and a payload hash mismatch, each with a retained trace;
- an end-to-end comparison: CAP-019's static decoder and the emulator both process a synthetic table walker, and a deliberately altered trace is reported as divergent;
- the sandbox checks listed under Isolation.

The emulator tests run in-process on synthetic code, so they also run on CI. That is why `unicorn==2.1.3` is in `requirements-dev.txt`. The sandbox tests need the macOS backend and are skipped elsewhere. On such hosts, the runner's refusal to start is tested instead.

## Limits

- One module, one path. The PEIM has no input that changes its path here (no PEI service, no chip-ID check). Other boards, images or Super I/O states are not covered.
- Read values other than the chip ID, and the LPC bridge reset values, are model assumptions. The written values in the masked table entries and the bridge read-modify-writes depend on them.
- The trace shows what the host code asks for. It does not show that the Super I/O or FCH honors it, or what the Super I/O program (`SIO1_R`, UNKNOWN) does with it.
- No value here is a safe operating limit.

## Next

- `FanTuningPei` waits for a stubbed PEI variable service (`GetVariable` for `Setup`) and a versioned Setup fixture from the CAP-016 profile. It would also need the EC window at 0x0A20 and the ACPI PM timer at 0x408 in the model.
- Executing the EC's own program stays blocked on an authorized `SIO1_R` image (FW-001).
