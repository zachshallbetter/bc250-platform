# Generic QEMU x86-64 guest baseline (VIRT-001)

**Status:** a generic Linux guest boots and powers off under QEMU TCG in an automated, time-bounded smoke test. That is all this shows. The guest is QEMU's default q35 PC with the `qemu64` CPU model. It is **not** a model of the BC-250, the AMD Robin APU or its firmware. Ticket: [VIRT-001](https://github.com/zachshallbetter/bc250-platform/issues/98).

- Harness: [`tools/qemu_smoke.py`](../../tools/qemu_smoke.py).
- Archived manifest: [`qemu-baseline/generic-qemu-manifest.json`](qemu-baseline/generic-qemu-manifest.json), validated by [its schema](../../schemas/qemu-guest-manifest.schema.json).
- Tests: [`tests/test_qemu_smoke.py`](../../tests/test_qemu_smoke.py).

## Pinned inputs

| Input | Value |
|---|---|
| QEMU | Homebrew `qemu` 11.1.3: `QEMU emulator version 11.1.3`. `qemu-system-x86_64` SHA-256 `a462b64050825e6adfc88ea14b3896205056b2f0b0090938b536ce69381739ab` (macOS, Apple silicon host) |
| Guest image | Alpine Linux 3.24.4 `alpine-virt-3.24.4-x86_64.iso`, 70,254,592 bytes, SHA-256 `157d353f8e54252cad2d9812a0d56bb7fa2231fc154a110e1d180d7480ef8b4f`, from `https://dl-cdn.alpinelinux.org/alpine/v3.24/releases/x86_64/` |
| Verification | The SHA-256 matches Alpine's published `.sha256`. `gpg --verify` of the published `.asc` reports a good signature from Natanael Copa's release key `0482 D840 22F5 2DF1 C4E7 CD43 293A CD09 07D9 495A`, fetched from `alpinelinux.org/keys/ncopa.asc`; the key is untrusted in a local web of trust |
| Storage | The image, checksum, signature, key and serial logs are kept in git-ignored `firmware-dumps/virt/`. None is committed |

## Environment: TCG only

The harness runs exactly this command, with `<image>` the verified ISO:

```bash
qemu-system-x86_64 -accel tcg -machine q35 -cpu qemu64 -smp 1 -m 512 -nodefaults -display none -monitor none -serial stdio -nic none -snapshot -cdrom <image> -boot d -no-reboot
```

- **TCG only.** HVF, KVM and WHPX are never requested. On this host, an Apple silicon Mac, an x86-64 guest can only run under TCG anyway. The test sets no expectation about accelerated performance.
- **No network** (`-nic none`). No passthrough, no `-device` additions, no host devices.
- **Firmware.** QEMU's own bundled default PC firmware (SeaBIOS). No host firmware and no BC-250 ROM.
- **Read-only image.** `-snapshot` keeps the image unchanged.

## How the smoke test decides

1. **Fixed script.** The harness waits for the serial `login:` prompt and logs in as the live image's passwordless `root`. It then sends one fixed command that prints the kernel, the CPU identification, the PCI devices from `/sys` and the ACPI table names between two markers, and finally sends `poweroff`. Nothing from the command line or the guest is executed on the host or forwarded to the guest.
2. **Pass condition.** A run passes only if the login prompt, a complete inventory block and a clean QEMU exit all happen before the timeout. The default timeout is 600 seconds, bounded to 30–3600 on the command line.
3. **Failure.** Any timeout, early exit, missing prompt, incomplete inventory or nonzero QEMU exit fails with exit status 1. It reports the reason and keeps the serial log. The harness never reports a pass for a failed run.
4. **Image check.** A wrong image SHA-256 is refused before boot.

**Baseline run:** passed in 13.1 s of a 600 s budget, with QEMU exit code 0.

## Generic guest inventory (QEMU defaults, not BC-250)

| Item | Guest view |
|---|---|
| Kernel / arch | `6.18.60-0-virt`, `x86_64` |
| CPU | `qemu64`: vendor string `AuthenticAMD`, family 15, `QEMU Virtual CPU version 2.5+`. These are QEMU's default CPU-model values, not Robin's CPUID |
| PCI | Intel q35 host bridge `8086:29c0`, LPC `8086:2918`, AHCI `8086:2922`, SMBus `8086:2930` |
| ACPI | `APIC`, `DSDT`, `FACP`, `FACS`, `HPET`, `MCFG`, `WAET` |

None of these values describes the BC-250. The Robin device contract ([VIRT-002](ROBIN-DEVICE-CONTRACT.md)) records which stock QEMU surfaces would need custom devices.

## Tests

- **Without QEMU.** Session logic and pass/fail paths are tested against original synthetic serial transcripts and a fake `qemu-system-x86_64` script:
  - pass;
  - timeout, with the log kept;
  - early exit;
  - truncated inventory;
  - wrong image hash.
- **Schema checks.** The archived manifest validates, and the schema rejects a BC-250 label, `bc250_hardware: true` or a non-TCG accelerator.
- **Live boot.** It runs only where `qemu-system-x86_64` is installed and the verified image is found. Set `BC250_QEMU_IMAGE`, or place the image in `firmware-dumps/virt/`. Otherwise it skips with a stated reason, as in CI.

To reproduce the archive, run:

```bash
python3 tools/qemu_smoke.py --image firmware-dumps/virt/alpine-virt-3.24.4-x86_64.iso --image-sha256 157d353f8e54252cad2d9812a0d56bb7fa2231fc154a110e1d180d7480ef8b4f --timeout 600 --log firmware-dumps/virt/logs/baseline.log --manifest <new file>
```

## Workbench lab

The cloud workbench runs this baseline, and the edu spike, from its local-only QEMU lab panel through the same harness ([Cloud workbench § Local QEMU lab](../../docs/CLOUD-WORKBENCH.md#local-qemu-lab-virt-009), VIRT-009). The public deployment cannot start it. `tools/qemu_run_report.py` runs either experiment from the command line and writes an emulator-run report ([schema](../../schemas/emulator-run.schema.json)).

## Limits

- This shows only that a generic x86-64 Linux guest boots on generic emulated hardware. It shows nothing about the BC-250, Robin, its BIOS, PSP or SMU.
- Results were obtained on one macOS host. Other hosts may differ in timing, but the pass criterion has no timing component beyond the timeout.
- No BC-250 ROM, passthrough, privileged device, host firmware, guest network or physical board was used. There is nothing to roll back.
