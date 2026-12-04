# CPU core-unlock test procedure (volatile method)

[FW-005](https://github.com/zachshallbetter/bc250-platform/issues/198) · **L2 supervised · DO NOT RUN until every precondition below is checked off** · the [source audit](FW-005-VOLATILE-CORE-UNLOCK.md) is the companion analysis

This is the runbook for the first hardware test of the volatile CPU core unlock on the project board. It uses the reversible Linux method only (no flashing). Reflash-based methods (RescueMei DXE, coderredlab BIOS) are out of scope here and are considered only after this method proves the two cores are sound.

The procedure is written to be followed by the operator at the board, with the agent assisting over SSH for read-only capture and comparison. **Nothing in this file authorizes a run.** It becomes runnable only when the preconditions are met and the operator records an explicit go in the approval block.

## Why volatile first

A cold power cycle reverts this method, so a bad outcome is undone by switching the board off. Flashing is not. The test proves whether the two harvested cores compute correctly before anything permanent is considered. Seeing 8 cores enumerate is not that proof.

## Preconditions (hard gate)

Do not proceed until all are true. Each maps to an open backlog item.

- [ ] **SPI backup exists and restores (FW-010).** Two full reads of the stock BIOS (Macronix MX25L12872F) with the Tigard + SOIC-8 clip, identical SHA-256, and a demonstrated write-back to a scratch chip or a verified read-after-write. This is the rollback for the *later* flashing path, and the proof you can recover the board if a future step bricks it. The volatile test itself does not flash, but the backup is the entry gate to all unlock work.
- [ ] **Fingerprint recorded (FW-001).** Installed BIOS version/date (P3.00, 12/09/2021), SMU version, and the backup image SHA-256, filed privately with hashes in the repo.
- [ ] **Core mask reads `0x77`.** The script refuses any other value by default; a different mask signals a genuine harvest of specific defective cores. **Never pass `-f`.** If the mask is not `0x77`, stop and record it — this board is not a candidate.
- [ ] **Cooling verified (revised 2026-12-03).** BIOS fan setting at Full Speed, air forced *through* the fins (a high-static-pressure 120 mm fan with a shroud is the community standard), and a stock 6-core baseline that **passes the thermal gate in Step 0**. Two baselines on this board failed it before any cooling work (see *Measured baselines*).
- [ ] **Clean baseline.** No other heavy jobs running (the earlier rsync/AnyPS5 build are done or paused). A reboot is scheduled-safe.
- [ ] **Rollback criterion written (PLAT-004).** The abort conditions below are accepted, and "power off = revert" is understood.
- [ ] **Approval recorded (LAB-006).** The operator writes the go in the approval block with date and the backup hash.

## Thermal guard (run on the board, not from the agent's shell)

Any stress run in this procedure starts this guard first. It runs on the board under `sh`, so it does not depend on an SSH session or the agent's local shell. It stops the run at 95 °C:

```sh
# ~/thermal-guard.sh — reads the stress-ng parent PID from ~/stress.pid
while kill -0 "$(cat ~/stress.pid)" 2>/dev/null; do
  t=$(sensors | awk '/^Tctl:/{v=$2; gsub(/[^0-9.]/,"",v); print int(v); exit}')
  [ -n "$t" ] && [ "$t" -ge 95 ] && { echo "$(date +%T) tripped at ${t}C" >> ~/thermal-guard.log; kill "$(cat ~/stress.pid)"; exit 0; }
  sleep 10
done
```

Stop processes by saved PID only. Never use `pkill -f` from a remote shell whose own command line contains the pattern: it kills that session.

## Tools to install first (one-time, on the board)

```sh
sudo apt install -y stress-ng memtester lm-sensors rasdaemon
```

- `stress-ng` — load generator with a verify mode that checks its own results.
- `memtester` — userspace memory test (cannot cover all of RAM; a boot-time memtest86+ pass is better if available).
- `rasdaemon` — logs machine-check (MCE) and corrected/uncorrected memory errors to a database, more durable than scraping `dmesg`.
- `lm-sensors` — temperature/fan readout.

## Step 0 — Stock baseline (6 cores, before any unlock)

Capture the known-good state to compare against. The agent can run these read-only over SSH.

1. Inventory: `tools/live_hardware_check.sh` (records CPU count, clocks, VRAM, sensors).
2. Topology: `lscpu`, and `cat /sys/devices/system/cpu/present` (expect `0-11`).
3. Start the error logger: `sudo systemctl enable --now rasdaemon`, then `sudo ras-mc-ctl --errors` to confirm a clean start.
4. Baseline stress, 30 min, with result checking and a temperature log running alongside:
   ```sh
   # terminal 1: CPU stress with self-verification
   stress-ng --cpu 0 --cpu-method all --verify --metrics --timeout 30m
   # terminal 2 (or agent over SSH): sample sensors every 10 s
   while :; do date +%T; sensors | grep -E 'Tctl|edge|fan2'; sleep 10; done | tee ~/baseline-6c-thermals.log
   ```
5. Record: peak CPU Tctl, peak GPU edge, any `stress-ng` failure, and `sudo ras-mc-ctl --errors` at the end (expect none).
6. **Thermal gate (revised 2026-12-03).** The 30-minute baseline passes only if CPU Tctl stays **below 95 °C** (the throttle line) for the full run, with **zero `stress-ng` verify failures** and **zero machine-check errors** in `ras-mc-ctl`/`dmesg`. If the guard trips or errors appear at stock, **stop**: fix cooling or the board before unlocking anything.

   This replaces an implicit ~85 °C target. Community measurements show the stock heatsink runs in the mid-to-high 90s under *sustained* all-core load even with strong fans: dual Arctic P12 Max in push-pull averaged 96.7 °C CPU over a 10-minute sustained run ([elektricM/amd-bc250-docs `hardware/cooling.md`](https://github.com/elektricM/amd-bc250-docs/blob/main/docs/hardware/cooling.md), fetched 2026-12-03). The community's 70–85 °C range is for bursty gaming load. So 85 °C under 30 minutes of all-core `stress-ng` is not reachable on the stock heatsink. The gate tests what the unlock depends on: correct results with no errors, below the throttle line.

## Step 1 — Apply the volatile unlock

Only after Step 0 is clean and the gate is checked off.

1. Pin the script by hash before running it. Use the audited revision:
   - repo `rw-r-r-0644/bc250-core-unlock` at `569785a36bd19008f8d83eb91c0b3ee80596c430`
   - `bc250-unlock-cores.py` SHA-256 `b52bdcc14012c9dd222ebc71b4df11c3e976824a129f01f026bcc38c5482ccc5`
   - verify with `sha256sum bc250-unlock-cores.py` before running; a mismatch means do not run.
2. As root, stop the governor so it does not contend for the SMU mailbox, then run the script without `-f`:
   ```sh
   sudo su
   systemctl stop cyan-skillfish-governor-smu
   ./bc250-unlock-cores.py        # must print mask 0x77 -> 0xFF; NO -f flag
   ```
3. Expected output: `core presence mask: 0x...77`, then `after write: 0x...FF`, then "reboot to bring up all 8 cores". If it prints the non-`0x77` refusal, **stop** — do not override.
4. If it reports a mailbox timeout or a nonzero status, **do not retry**. Power the board off (reverts any partial state), and record the failure. Re-attempting an SMU mailbox after a timeout is how boards hang.
5. Reboot (warm): `reboot`.

## Step 2 — Verify the unlock and the cores

After the warm reboot:

1. Enumeration: `nproc` should read `16`; `cat /sys/devices/system/cpu/present` → `0-15`; `lscpu` shows 8 cores. The SMN mask itself is not re-read (that needs the SMU path); enumeration is the signal.
2. **Expect the GPU clock sysfs to be wrong.** `pp_dpm_sclk` and `hwmon freq1_input` will report nonsense after the unlock (a known issue in the audit). Do not treat those two files as valid while unlocked; use the SMU's own getters if a clock reading is needed.
3. Correctness + stability run — this is the real test, not enumeration. Minimum **2 hours**, longer is better:
   ```sh
   sudo ras-mc-ctl --errors            # confirm clean before start
   stress-ng --cpu 0 --cpu-method all --verify --metrics --timeout 2h
   # pin extra load on the two new cores specifically:
   stress-ng --taskset 6,7,14,15 --cpu 4 --cpu-method all --verify --timeout 2h
   # memory, sized under the ~7 GiB visible to the OS:
   sudo memtester 4G 2
   ```
   with the same 10 s thermal log as the baseline (`~/unlock-8c-thermals.log`).
4. Watch continuously: `sudo ras-mc-ctl --errors` and `dmesg -w | grep -iE 'mce|hardware error|cpu.*stuck|soft lockup'`. **Any** MCE, any `stress-ng` verify failure, any lockup → the new cores are not trustworthy.

## Abort conditions (any one → revert)

- The mask was not `0x77`, or the script needed `-f` to proceed.
- SMU mailbox timeout or nonzero status during the write.
- Any machine-check (MCE) or corrected/uncorrected error in `rasdaemon`/`dmesg`, on any core.
- Any `stress-ng --verify` failure or incorrect-result report.
- A soft lockup, hang, or spontaneous reset.
- CPU Tctl reaching 95 °C (the guard trips), or any thermal shutdown. A plateau just under 95 °C is expected under all-core load on the stock heatsink and is not an abort by itself; verify failures and machine-check errors are.

**Revert = power the board fully off** (not warm reboot) and confirm on the next boot that `nproc` is back to `12`. Record the outcome either way.

## Measured baselines (2026-12-03, stock 6 cores)

| Run | Cooling | Duration | Peak CPU Tctl | Verify | MCE |
|---|---|---|---|---|---|
| 1 | BIOS fan Standard, ~1,250 RPM | ~5 min (stopped) | 93 °C, still rising | 0 failed | none |
| 2 | BIOS fan Full Speed, ~1,450 RPM, fan repositioned | 6 min 14 s (stopped) | 94 °C plateau | 12/12 passed, 0 failed | none |

Both runs were stopped early at the thermal limit; neither is a full 30-minute run. Correctness was clean in both. Run 2 was slightly hotter than run 1 despite the faster fan, which points to air going around the fins rather than through them. Raw logs stay on the board (`~/baseline*-6c-*.log`), private.

Gate status on 2026-12-03:
- FW-010 backup: two identical full reads taken ([record](BIOS-BACKUP-2026-12-03.md)); a restore has **not** been demonstrated.
- Script fetched at the pinned revision and hash-verified on the board (`b52bdcc…`).
- `cyan-skillfish-governor-smu` inactive; `stress-ng`, `memtester`, `rasdaemon` installed and `rasdaemon` clean.
- Cooling and thermal gate: **not met** (baselines at 93–94 °C, short of a full 30-minute run below 95 °C).
- Core-presence mask: not yet read (the script reads it at run time).

## Decision gate (making it permanent — separate, later)

Only if Step 2 ran clean for the full duration across at least two independent sessions, with no MCEs and no verify failures, consider the permanent path (BIOS DXE mod). That is its own L2 procedure with its own approval, and it is the point where the FW-010 backup stops being a formality and becomes the thing that un-bricks the board. Also apply the ACPI fixes (e-tho/bc250-acpi-fix) at that stage so the OS sees correct 8-core topology and sleep states. None of that is in scope here.

## What to record (pass or fail)

- Board fingerprint and backup SHA-256 (FW-001/FW-010).
- The pre-unlock mask value and the script hash actually run.
- Baseline vs unlocked: peak temperatures, stress durations, `ras-mc-ctl` error counts, any verify failures.
- The verdict: cores sound (with the evidence), cores suspect (with the failure), or inconclusive (ran too short). Label it `measured on one board`; it does not generalize to other units.
- File it as a board observation under `research/board/`, raw logs private and cited by hash, consistent with the [first-boot record](../board/FIRST-BOOT-2026-11-30.md).

## Approval block

Leave blank until the gate is met. The operator fills this in; the agent does not.

```
Preconditions all checked: [ ]
Backup image SHA-256:      ____________________
Pre-unlock mask observed:  0x________
Approved to run by:        ____________  date: __________
```

## Limitations

- The thermal gate is a 2026-12-03 revision based on two short baselines on this board and on community measurements. It has not yet been passed here.
- The unlock itself has not been executed. Only the stock baselines in *Measured baselines* have run. The expected outputs are from the method's author and our source audit, not from this board.
- The volatile method's persistence (warm-reboot survival, cold-boot revert) is the author's report, untested here.
- Passing stress tests reduces risk but cannot prove the cores are defect-free in every condition; the audit notes defects could surface only under specific instructions or temperatures.
