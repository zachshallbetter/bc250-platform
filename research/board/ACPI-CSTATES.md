# ACPI processor errors and CPU idle states

[PLAT-001](https://github.com/zachshallbetter/bc250-platform/issues/8) · **L1 · root cause confirmed on-board 2026-11-30; SSDT drafted and compiles clean; runtime load not yet run** · companion to the [first-boot inventory](FIRST-BOOT-2026-11-30.md)

The BIOS logs twelve ACPI errors at boot and the CPU runs with no idle driver. This records what that means and a reversible procedure to fix it, tested at runtime before anything persistent.

## Observed

```
ACPI BIOS Error (bug): Could not resolve symbol [\_PR.C000], AE_NOT_FOUND
ACPI Error: AE_NOT_FOUND, During name lookup/catalog
  ... repeated for \_PR.C000 through \_PR.C00B (12 processor objects)
```

Measured consequence on the board:
- `cat /sys/devices/system/cpu/cpuidle/current_driver` → **`none`** — no cpuidle driver is registered, so the CPU uses plain halt with no deeper C-states.
- `cat /sys/devices/system/cpu/present` → `0-11` (6 cores / 12 threads).
- ACPI tables present: `DSDT`, `SSDT1`, `SSDT2` (the board already ships SSDT overlays).

## What it means

**Root cause (confirmed on this board, 2026-11-30).** The stock BIOS ships an SSDT (`OEM Table ID "AMD CPU"`, `SSDT1`) whose twelve C-state packages are attached to processor objects `\_PR.C000`–`\_PR.C00B`. But the AMI DSDT declares its processors as `\_PR.P000`–`\_PR.P00F` (16 `Processor()` objects, ACPI IDs 1–16). The `C0xx` names are never declared, so every `Scope(\_PR.C0xx)` fails to resolve at table load — the twelve `AE_NOT_FOUND`. Because the `_CST`/`_CSD` live inside those failed scopes, no processor ever receives C-state data and `acpi_idle` registers no driver. The processors are present and the harvested topology is not the issue: AMD's shipped C-state table simply targets the wrong object names.

Decoded from `SSDT1`, the `_CST` each present processor should receive: **C1** via FFixedHW (MWAIT), latency 1 µs; **C2** via SystemIO port `0x414`, latency 400 µs; plus a `_CSD` (HW_ALL, two-processor SMT domain). The fix preserves these verbatim.

Impact is **idle power only** — higher idle draw and no deep package idle. It does not affect correctness, performance under load, or stability, which is why the fix is optional and natural to bundle with the core unlock. The community [`bc250-acpi-fix`](https://github.com/e-tho/bc250-acpi-fix) corrects the 8-core (post-unlock) case; this is the equivalent for the stock 6-core / 12-thread topology (`\_PR.P000`–`\_PR.P00B`).

Tables captured 2026-11-30 (SHA-256): `DSDT ab88560016b5313425e9868f34a2b9b900bcf66d9d359de38d4e5fca789a22a6`, `SSDT1 2f0c27555723a8ecda6a968059f66bdf082e63194d31898792ac71cb1f86a4d1`, `SSDT2 fafe3991f9fbc975d653177ed179eb1f90900a7d40cf66af45d126909bab1071`.

## Fix procedure (reversible; runtime test first)

**Do not make it persistent until the runtime test passes.** A wrong ACPI override can stop the board booting, so prove it at runtime (configfs, reverts on reboot) before touching boot config, and always keep the current known-good boot entry.

### 1. Tools (one-time, on the board)

```sh
sudo apt install -y acpica-tools        # provides acpidump and iasl
```

### 2. Capture and decompile the current tables (root)

```sh
mkdir -p ~/acpi && cd ~/acpi
sudo acpidump -b                        # writes dsdt.dat, ssdt1.dat, ssdt2.dat, ...
iasl -d dsdt.dat ssdt1.dat ssdt2.dat    # -> .dsl source
```

### 3. Repoint the AMD C-state SSDT onto the DSDT's processor names

The mismatch is identified above: the `AMD CPU` SSDT uses `\_PR.C0xx`, the DSDT declares `\_PR.P0xx`. [`tools/acpi_fix_ssdt.py`](../../tools/acpi_fix_ssdt.py) keeps the firmware's own `_CST`/`_CSD` packages byte-for-byte and only corrects the processor object names (and the `External` object type) to the present topology:

```sh
# find the "AMD CPU" C-state table among the decompiled SSDTs (has Scope(\_PR.C0xx) + _CST)
grep -lE 'Scope \(\\_PR\.C00|_CST' *.dsl
python3 tools/acpi_fix_ssdt.py ssdt1.dsl --out bc250-cstates.dsl
```

This repoints `\_PR.C000`–`\_PR.C00B` onto `\_PR.P000`–`\_PR.P00B` (the 12 present processors; `P00C`–`P00F` are the 4 harvested-off threads) and bumps the OEM revision so an override supersedes the stock table. It invents no values — only AMD's own packages under corrected names. Verified on this board: the compiled AML is byte-identical (`c3fd4a08bdbf10402be6d69c9cb10cf65d218b67cd38090010e066c46e1625ab`) whether produced by the tool or by hand.

### 4. Build the SSDT

```sh
iasl bc250-cstates.dsl                   # -> bc250-cstates.aml  (fix any compile errors first)
```

### 5. Runtime test (reverts on reboot)

Load the table live through configfs and check it took, without changing boot:

```sh
sudo mkdir -p /sys/kernel/config/acpi/table/bc250
sudo sh -c 'cat ~/acpi/bc250-cstates.aml > /sys/kernel/config/acpi/table/bc250/aml'
dmesg | tail                             # expect the override to load without an error
```

Note: the configfs path **adds** a table — it installs the `_CST` on `\_PR.P0xx` but leaves the stock `SSDT1` in place, so this boot still logs the twelve `C0xx` errors and `acpi_idle` may not fully re-register without a reboot. If the runtime load is clean but idle stays `none`, proceed to a **guarded** persistent load and judge by the post-reboot result, keeping the fallback boot entry. Because the drafted table keeps `OEM Table ID "AMD CPU"` at a higher OEM revision, the initramfs override in step 6 **replaces** the stock `SSDT1` — which also removes the `C0xx` errors, not just adds the fix.

### 6. Persistent load (only after a clean runtime test)

```sh
sudo mkdir -p /etc/initramfs-tools/acpi_override
sudo cp ~/acpi/bc250-cstates.aml /etc/initramfs-tools/acpi_override/
sudo update-initramfs -u
```

Keep the previous kernel/initramfs entry in GRUB as the known-good fallback. If the board fails to boot, select it and remove the override.

## C-state test (before vs after)

Before the fix, expect nothing (driver `none`). After, confirm C-states appear and accumulate:

```sh
echo "driver: $(cat /sys/devices/system/cpu/cpuidle/current_driver)"
for s in /sys/devices/system/cpu/cpu0/cpuidle/state*; do
  printf '%s  usage=%s  time=%s\n' "$(cat $s/name)" "$(cat $s/usage)" "$(cat $s/time)"
done
# let the board idle ~60 s, then re-run: usage/time on the deeper states should climb
```

Success = `current_driver` becomes `acpi_idle` (or the AMD idle driver), one or more C-states beyond POLL/C1 are listed, and their residency grows while idle. A clean `dmesg` with the twelve `_PR.C0xx` errors gone is the other signal. Idle CPU temperature (`sensors`, k10temp Tctl) dropping a few degrees at rest is a secondary confirmation; there is no per-CPU power sensor to read directly.

## Limitations

- One board. The SSDT is generated from this board's own `SSDT1` by `tools/acpi_fix_ssdt.py`; no BIOS-derived ASL is committed to the repo (the generated `.dsl`/`.aml` were delivered to the operator and left on the board at `/tmp`).
- The DSDT/SSDTs were captured and decompiled and the fixed SSDT compiles clean (`iasl`, 0 errors); the **runtime/configfs load and the before/after C-state test have not been run** — they need root on the board.
- The payoff is idle power and cleaner logs, not correctness or speed. Low priority on its own; natural to do together with the ACPI side of the core unlock.
- A bad ACPI override can prevent boot; the runtime-first, keep-the-fallback order above is mandatory.
