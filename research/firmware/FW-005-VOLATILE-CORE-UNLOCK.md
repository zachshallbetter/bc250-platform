# Volatile CPU core unlock: source audit

[FW-005](https://github.com/zachshallbetter/bc250-platform/issues/198) · **Offline source analysis, no hardware access** · nothing here was run on a board

This audits the community "volatile" CPU core-unlock method before any hardware test. It reads the published source at a pinned revision and compares what it does with the project's own [SMU model](SMU-MODEL.md). It does not run the method, and it is not approval to run it. The hardware test stays L2 and gated on FW-010 (SPI recovery), FW-001 (fingerprint), PLAT-004 (rollback) and LAB-006 (approval).

## Source

| Item | Value |
|---|---|
| Repository | `rw-r-r-0644/bc250-core-unlock` (MIT; the license covers original tooling, not the ROM) |
| Revision | `569785a36bd19008f8d83eb91c0b3ee80596c430` |
| Files | `bc250-unlock-cores.py` (SHA-256 `b52bdcc14012c9dd222ebc71b4df11c3e976824a129f01f026bcc38c5482ccc5`), `README.md` (SHA-256 `e68cceae9956c73fcbaa6d7376c26db58a442d2adfb7e331339bc58ac0472517`) |
| Not acquired | The linked RescueMei BIOS mod and the e-tho ACPI fixes are referenced, not fetched or audited here |

The script's own description, read as a claim, not a measurement: it sets the CPU core-presence mask at SMN `0x5A870` from `0x77` to `0xFF` using SMU queue 3 message `0x98`, an ungated SMU-privileged SMN write. It reports the change survives a warm reboot and is cleared by a cold power cycle, so it would be repeated per cold boot.

## What the script does, read line by line

1. **Requires root**, then opens the PCI config space of the root complex at `0000:00:00.0` (the `Ariel Root Complex 1022:13e0` seen in the [first-boot inventory](../board/FIRST-BOOT-2026-11-30.md)).
2. **SMN access** uses the AMD NBIO index/data pair in that config space: it writes a 32-bit SMN address to offset `0xB8` and reads or writes the 32-bit data at `0xBC`. This is the same `0xB8`/`0xBC` window the project's [SMU model](SMU-MODEL.md) records for the community SMU library.
3. **Mailbox** uses queue 3 at SMN `0x03B10A20` (command), `0x03B10A80` (response) and `0x03B10A88` (argument). These sit at `0x03B10000 + offsets`, consistent with the model's hypothesized MP1 SMN base `0x03B10000`.
4. **`send(msg, arg)`** waits for the response register to read a "done" code, clears it, writes the argument (the SMN target address) and a zero second argument, writes the message id to the command register, then polls the response until a done code or a 5-second timeout. On timeout it raises "mailbox timeout - abort, do not retry" and does not retry.
5. **The unlock** reads the mask at `0x5A870`, and:
   - if the low byte is already `0xFF`, it exits (reboot to pick up 8 cores);
   - if the low byte is not `0x77`, it refuses unless `-f` is passed, warning that a non-`0x77` mask suggests a genuine harvest of defective cores;
   - otherwise it sends message `0x98` with argument `0x5A870`, expects response `0x01`, re-reads the mask, and confirms the low byte is now `0xFF`.
6. **Precondition:** the README and the docstring both stop `cyan-skillfish-governor-smu` first, so the governor does not contend for the mailbox.

## Cross-check against the project's SMU model

The method's core primitive matches the project's independent source analysis:

- [`smu-model.json`](smu-model.json) entry `msg.q3.0x98` carries the hazards `arbitrary_smn_write` and `reported_hang`, with a `source_claimed` statement: "Writes 0xFF to the SMN address in ARG0; argument 0 hangs the SMU; used for the 8-core unlock." Its `effect` is `unknown`, `effect_basis` `none`, and `simulator_response` `unmodeled`.
- The model's mailbox note already describes the `0xB8`/`0xBC` config window and the five community queues, and flags that Q0 may share amdgpu's mailbox, which is the basis of the governor-contention warning.

So the project reached the same description of message `0x98` from firmware disassembly, independently of this script. That agreement is still source-on-source: neither side measured the behavior on a board, and the model is explicitly `hardware_access: none`.

## The primitive is an unvalidated SMN write

From the author's own pseudocode of the `0x98` handler: it writes the fixed value `0x000000FF`, width 32, to the SMN address passed as the argument, with the only check being that the argument is nonzero. Nothing validates the address. The author calls it a likely debugging leftover.

Consequences for a hardware test:
- **A wrong argument writes `0xFF` to the wrong SMN register.** `0x5A870` is one character from many other addresses. There is no dry run; the write reaches silicon. The effect of `0xFF` in an unintended power, clock or fabric register is unknown and not necessarily cleared by a cold boot.
- **No locking around the `0xB8`/`0xBC` window.** The script holds no lock while it does its index-then-data pair. If any other agent (the governor, which it stops; but also potentially other kernel SMN users) touches the same NBIO window between the two writes, the access can interleave. The script mitigates the known case by stopping the governor, but the window is process-wide and the script does not serialize against the kernel.
- **`argument 0 hangs the SMU`** (both our model and the handler's `panic_lock_HANGS()` branch). The script never passes 0, but it shows the handler has hang paths.

## Correctness and stability are unproven by enumeration

- Seeing 8 cores / 16 threads after reboot proves only that AGESA enumerated them. It says nothing about whether the two re-enabled cores compute correctly.
- The author argues the mask is "almost always `0x77`" (core 3 of each CCX, symmetric) across many boards, which is more consistent with a product-configuration choice than with per-board defects, but states defects cannot be ruled out, and that a bad core could give crashes or silently incorrect results under specific instructions or temperatures.
- The script's `0x77` guard is a real safeguard: a board whose mask is not `0x77` is treated as a genuine harvest and refused by default. **The project should keep that guard and never pass `-f`.**
- The README reports a **post-unlock GPU clock-reporting bug**: `pp_dpm_sclk` and `hwmon freq1_input` read nonsense (roughly 18–60 MHz instead of 500 at idle), on both old and new cores, while the SMU's own clock getters stay correct. The author believes it is a software issue in amdgpu's derived value. This matters because the project reads exactly those sysfs clock files in [`tools/live_hardware_check.sh`](../../tools/live_hardware_check.sh); after an unlock they would be unreliable and must not be trusted as clock evidence.

## Preconditions before any hardware test (unchanged, all still open)

The test runbook is in [FW-005 unlock test procedure](FW-005-UNLOCK-PROCEDURE.md). This audit does not lift FW-005's gates. Before the method is run on the board:

1. **FW-010 SPI recovery.** External programmer, two matching stock-BIOS backups with equal digests, and a proven restore. The BIOS flash is a **Macronix MX25L12872F** (16 MiB, 3.3 V, SOIC-8), confirmed from the chip marking on this board; this supersedes the Winbond community guess for `FLASH-BIOS-001` on this unit. A flash backup is the rollback for the BIOS-mod path, not for the volatile method, which a cold boot reverts.
2. **FW-001 fingerprint.** Record the installed BIOS and SMU versions and the image hash.
3. **PLAT-004 rollback + LAB-006 approval.** A written rollback criterion and an explicit L2 sign-off for this exact operation, at full fan speed, with a defined abort condition.
4. **Verification plan.** After the unlock: a correctness-checking compute stress (for example Prime95/mprime with result checking) and a memory stress for several hours, with `dmesg`/MCE monitoring and temperature capture, compared against a stock 6-core baseline. Treat the first cold boot as the revert and confirm it returns to `0x77`.

## Limitations

- Source-only. Nothing here was sent to, read from, or measured on a BC-250.
- The handler pseudocode is the author's, from their own reverse engineering; the project has not disassembled this SMU image to confirm it, beyond the independent `source_claimed` entry already in the model.
- The volatility claim (warm-reboot persistence, cold-boot revert) is the author's report on their board and is untested here.
- Whether this board's two disabled cores are a configuration choice or a real harvest is unknown until a hardware test with the `0x77` guard in place.
