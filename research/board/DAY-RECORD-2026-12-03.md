# Board day record: SPI backup, memory split and the console workload (2026-12-03)

**Measured on one project board** unless marked otherwise · links to the detailed records rather than repeating them

This record covers one working day on the project board: the first SPI flash backup, the UMA memory split, the core-unlock attempt that the heatsink blocked, and the memory work behind the console-compatibility (CONSOLE) lane. It collects what was done, what was learned, the procedures worth keeping, and the open gaps and ideas. The detailed evidence lives in the linked records.

## What was done

| Time | Work | Result | Record |
|---|---|---|---|
| Morning | Tigard + SOIC-8 clip, full SPI flash read | Two byte-identical 16 MiB reads, SHA-256 `b9b8c5a7…`, kept off git | [BIOS backup](../firmware/BIOS-BACKUP-2026-12-03.md) |
| Afternoon | UMA split 8 → 4 GiB through extended CMOS (`fanoush/bc250_memcfg`) | `MemTotal` 7.5 → 11.4 GiB, verified after reboot; no flash written | [Memory split](MEMORY-SPLIT-2026-11-30.md#applied-the-uma-rebalance-2026-12-03) |
| Afternoon | FW-005 volatile core unlock: preconditions and stock 6-core baselines | Script hash-verified; two baselines correct (0 verify failures, no MCEs) but at 93–94 °C, so the thermal gate was revised and is not met | [FW-005 runbook](../firmware/FW-005-UNLOCK-PROCEDURE.md#measured-baselines-2026-12-03-stock-6-cores) |
| Evening | Split 4 → 3 GiB for the RAM-bound console workload | Carve filled (3,062 of 3,072 MiB); total demand estimated at ~19 GB on a 16 GB board | [Memory split](MEMORY-SPLIT-2026-11-30.md#update-evening-2026-12-03-3-gb-split-and-the-16-gb-ceiling) |
| Late evening | Back to 4 GiB; tiered swap; SSH protected; scoped passwordless sudo; boot-time cron | One board hang under swap, then no further hangs across runs 27–29 | [Memory split](MEMORY-SPLIT-2026-11-30.md#update-late-evening-2026-12-03-back-to-4096-tiered-swap-and-runs-2729) |

Merged the same day: [#222](https://github.com/zachshallbetter/bc250-platform/pull/222) (backup and UMA), [#223](https://github.com/zachshallbetter/bc250-platform/pull/223) (FW-005 thermal gate), [#224](https://github.com/zachshallbetter/bc250-platform/pull/224) (evening memory work).

## Board state at end of day

| Item | State | Persists |
|---|---|---|
| BIOS | Stock P3.00, unmodified; backup on the operator's machine | — |
| UMA split | 4096 MiB (CMOS) | Across reboot, power-off and reflash; a CMOS clear resets to 8 GiB |
| System RAM | `MemTotal` 11958240 kB (≈ 11.4 GiB) | — |
| Swap | zram 4 GiB zstd (pri 100) → `/swapfile-game` 24 GiB NVMe (pri 50) → `/swap.img` 4 GiB (pri -1) | Yes |
| `ssh.service` | `MemoryMin=64M`, `OOMScoreAdjust=-900` | Yes |
| Cores | 6c/12t stock; unlock not applied | The unlock is volatile anyway |
| `kernel.perf_event_paranoid` | 2, re-applied at boot by the user's crontab (default is 4) | Through cron |
| Memory logger | `~/memside-log.sh`, 10 s TSV to `~/GTAVI-logs/`, started at boot by cron | Through cron |
| Passwordless sudo | `/etc/sudoers.d/bc250-agent`: fixed command lines only (see below) | Yes |
| Power | Off at end of day | — |

The sudo rule allows, without a password: `bc250memcfg` read and `UMA_SIZE` 3072/4096/6144; `sysctl kernel.perf_event_paranoid=2` or `=4`; stop/start of `cyan-skillfish-governor-smu`; `ras-mc-ctl --errors`; `reboot`. `bc250memcfg` was copied to a root-owned `/usr/local/sbin`. `sudo -n id` is refused, so anything outside those lines still needs the operator's password, including `poweroff`, package installs, config edits and the core-unlock script.

## What was learned

**SPI and the Tigard**

- The Tigard's SPI is on FT2232H **port B**; port A is its UART. flashrom has no `type=tigard`; the working programmer string is `ft2232_spi:type=2232H,port=B,divisor=8`.
- With individual clip wires and no ribbon, map by chip pin, not by colour: 1 CS→CS, 2 DO→CIPO, 4 GND→GND, 5 DI→COPI, 6 CLK→SCK, 8 VCC→VTGT; WP# (3) and HOLD# (7) stay off. A first no-detect cleared after rewiring and reseating the clip.
- Two full reads compared byte for byte, plus content markers (`ALASKA`, `AMD BC-250`, AGESA strings), separate a real dump from a clean misread. A restore has **not** been demonstrated, so the backup is a read, not yet a proven rollback.

**The memory split**

- The split is a **minimum**, not a cap. VRAM grows dynamically above it into GTT, so a smaller split does not limit the GPU.
- The framebuffer-pin aborts were attributed to **scanout framebuffers having to pin inside the carve**, because `amdgpu.sg_display` auto is off on this chip: upstream commit `66369db7fdd7` disabled it for Cyan Skillfish after full system freezes on a BC-250 ([drm/amd#3356](https://gitlab.freedesktop.org/drm/amd/-/issues/3356)); see the [console memory path record](../console/MEMORY-PATH-2026-12-04.md). `ttm.pages_limit` raises the GTT ceiling but did not fix those aborts; the split did.
- `UMA_SIZE 2048` is documented by the tool author as failing to boot. 3072 filled the carve under the console workload; 4096 left headroom. The CMOS route needed no flash write and is reversed by a CMOS clear.

**Thermals**

- By workload: console runs 53–62 °C early in the day, **82–92 °C once swap traffic was heavy**; builds ~64 °C; all-core `stress-ng` 93–94 °C.
- Faster fan speed alone did not help: the second baseline ran 1 °C hotter at ~15% higher RPM, which points to air going around the fins. Community measurements put the stock heatsink in the mid-to-high 90s under sustained all-core load even with strong fans ([elektricM/amd-bc250-docs `hardware/cooling.md`](https://github.com/elektricM/amd-bc250-docs/blob/main/docs/hardware/cooling.md), fetched 2026-12-03). A shrouded case is due Saturday 2026-12-05.
- With the stock `nct6683` driver, fan PWM is read-only even as root and there are no `pwm*_enable` nodes. **Corrected later:** this was a limit of that driver, not the board. The out-of-tree `nct6687` driver ([Fred78290/nct6687d](https://github.com/Fred78290/nct6687d) at `3e48610`) drives the PWM with a watchdog that hands control back to the embedded controller, and a software fan curve ran on this board. See the [setup guide](../../docs/OWNER-SETUP.md#2-a-quiet-fan-curve).
- The volatile unlock is all or nothing: SMU message `0x98` writes `0xFF` to the core mask, so both harvested cores come on together or neither does.

**The console workload's memory** (board-side measurements; emulator internals are the lane's records, not this repository's)

- VRAM filled to whatever the emulator's heap-mirror budget allowed, because mirrors were allocated device-local. Allocating them from GTT kept VRAM near its ~1.4 GiB baseline even with a 3 GiB budget. On this APU both heaps are the same GDDR6, so the choice is about carve pressure, not speed.
- Total demand at 4K is larger than the board: non-reclaimable Shmem of 4–5.8 GB for the emulated direct memory, mirror slabs that also keep a CPU copy, and the GPU working set. The longest run (run 29, 10.5 min) slowed to one frame every 25–40 s at 9.4 GiB of swap.
- A long kernel-time stall seen in earlier runs lines up with the kernel pinning userptr imports under memory pressure.
- zram's compressed pool and pinned GTT are not charged to the service's cgroup, so a cgroup `MemoryMax` does not bound the real footprint.
- Without the NVMe tier, swap overflowing zram onto the old disk swapfile **hung the board with no OOM kill**. With the tier and SSH protection, three heavy runs kept SSH at 5–6 s and ended in controlled stops.

## Procedures worth keeping

- **Board commands must be wrapped** in `ssh -t … zach@bc250 '…'`; a bare `sudo …` in the operator's terminal runs on the Mac. The most common mix-up of the day.
- **Thermal guards belong on the board**, as a script that kills the load by PID at the limit (`~/thermal-guard.sh`), not in a remote watcher. Two remote watchers failed: zsh does not word-split unquoted variables, so the abort compared nothing; and `pkill -f` from a remote shell matched and killed that shell. Run remote watchers in `bash -c` and kill by PID.
- **After any reboot**, check: split (`bc250memcfg`), `MemTotal`, `swapon --show`, the perf setting and the memory logger. The last two are now automatic.
- **Run order for a long console run:** confirm free RAM and swap tiers, start the memory logger, watch VRAM, GTT, available memory, swap, Tctl and SSH round-trip, and stop on two consecutive Tctl readings ≥ 93 °C or sustained available memory below 150 MB.

## Gaps

- **Restore not demonstrated.** The FW-005 runbook requires a verified write-back (to a scratch chip, or read-after-write) before flash-path work.
- **Thermal gate not met.** No 30-minute stock baseline below 95 °C yet; the core unlock waits for the case.
- **Clocks untouched.** CPU, GPU and GDDR6 clocks remain SMU-pinned; no SMU clock work was attempted.
- **The ~19 GB demand figure is an estimate** from one run; no measured peak at the full workload exists.
- **No end-to-end claim.** The lane reports run 29 reached the in-game Continue screen; that is not verified here, and no title is claimed to run.
- **Restore paths are documented but untested:** a CMOS clear (resets the split) and flashrom write-back (restores the BIOS).
- **The board record still lacks** a pseudonymous ID, PCB revision and installed BIOS image hash (see the [first-boot record](FIRST-BOOT-2026-11-30.md)).

## Ideas not yet tried

- ~~**`amdgpu.sg_display=1`**~~ would let scanout framebuffers come from GTT, but it re-enables the path behind full system freezes on this chip ([drm/amd#3356](https://gitlab.freedesktop.org/drm/amd/-/issues/3356)). Not proposed unless upstream validates it.
- **A targeted core-unlock validation:** stress only the two new cores (`--taskset 6,7,14,15`) instead of all 16 threads, which produces far less heat. It still needs the operator present and its own gate; deferred in favour of waiting for the case.
- **A kernel-stack capture helper** (`bc250-kstack`) in the sudo rule, so a stall can be sampled without the operator. Proposed, not added.
- **Lower render resolution** for the console workload to cut the GPU working set; the lane's choice.
- **Measured restore drill** on a spare SOIC-8 chip to close the restore gap without risking the board's flash.

## Next steps

1. Saturday 2026-12-05: install the shrouded case, rerun the 30-minute stock baseline (gate: Tctl < 95 °C, 0 verify failures, 0 MCEs).
2. If it passes: the FW-005 volatile unlock with the operator present (L2), then the 8-core validation in the runbook.
3. Demonstrate an SPI restore before any flash-path work (permanent unlock, APCB edits, clocks).
4. Keep supporting the console lane's memory reductions; re-measure demand after its CPU-copy fix.

## Limitations

- One board, one day. Thermal readings are from short runs under changing cooling; the workload temperatures are not controlled comparisons.
- The console workload's internals (heap mirrors, slab copies, budgets, run stop reasons) come from the lane's reports; only the board-side numbers were measured here.
- Raw logs (`~/GTAVI-logs/memside-*.tsv`, baseline logs) and the BIOS dump stay private, off git.
