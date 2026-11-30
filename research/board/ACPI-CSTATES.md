# ACPI processor errors and CPU idle states

[PLAT-001](https://github.com/zachshallbetter/bc250-platform/issues/8) · **L1 · offline build; loading needs root on the board; not yet run** · companion to the [first-boot inventory](FIRST-BOOT-2026-11-30.md)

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

The DSDT (or one of its SSDTs) references twelve processor objects `\_PR.C000`–`\_PR.C00B` that are never defined, so name resolution fails at table load. This is the usual mismatch between a cut-down OEM BIOS and the harvested CPU topology: the ACPI processor declarations do not line up with the cores actually enumerated. Because the processor objects fail to resolve, `acpi_idle` has no `_CST` (C-state) data to attach, and the kernel falls back to default idle with no driver.

Impact is **idle power only** — higher idle draw and no deep package idle. It does not affect correctness, performance under load, or stability. For a board usually run at load this is minor, which is why the fix is optional and best bundled with the core unlock (where correct topology matters more). The community [`bc250-acpi-fix`](https://github.com/e-tho/bc250-acpi-fix) provides a corrected table for the 8-core (post-unlock) case; the stock 6-core case needs the equivalent for the present topology.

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

### 3. Find the mismatch

In the decompiled `dsdt.dsl`/`ssdt*.dsl`, locate the references to `C000`–`C00B` and the actual processor declarations:

```sh
grep -nE 'C00[0-9AB]|Processor\s*\(|Device\s*\(\\?_PR|Scope\s*\(\\?_PR|_CST|_PSS' *.dsl
```

Determine which is true before writing anything:
- the processor objects `C000`–`C00B` are referenced (e.g. in a `Scope(\_PR.C000)` or a `_CST`/`_PSS` method) but never declared, or
- they are declared in a form the loader rejects, or an SSDT that should declare them did not load.

The SSDT to add must define exactly the missing objects for the **present** topology (6 cores / 12 threads here), with a `_CST` that advertises the C-states the silicon supports (at minimum C1/halt; deeper states only if the hardware exposes them). Use `e-tho/bc250-acpi-fix` as the structure template and adapt the processor count and names to what Step 3 shows — do not copy its 8-core table onto a 6-core system.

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

Note: processor/C-state objects added at runtime may not fully re-register `acpi_idle` without a reboot; if the runtime load is clean but idle stays `none`, proceed to a **guarded** persistent load and judge by the post-reboot result, keeping the fallback boot entry.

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

- One board. The exact SSDT depends on this DSDT, which is why Step 3 drives the content rather than a prebuilt table.
- `acpica-tools` is not yet installed and the DSDT needs root to read; nothing here has been run.
- The payoff is idle power and cleaner logs, not correctness or speed. Low priority on its own; natural to do together with the ACPI side of the core unlock.
- A bad ACPI override can prevent boot; the runtime-first, keep-the-fallback order above is mandatory.
