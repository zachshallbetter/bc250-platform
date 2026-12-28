# BC-250 Platform

Open research and tools for the ASRock AMD BC-250, the mining board built around a cut-down PlayStation 5 APU (Cyan Skillfish: 6 enabled Zen 2 cores, an RDNA-family `gfx1013` GPU and 16 GB of shared GDDR6). The goal is to make these boards dependable Linux machines for gaming, graphics and compute, and to understand them well enough to model them in software.

Everything here is written to be checked. Each finding says whether it was measured on a real board, read from source code or firmware, or produced by a simulation, and it gives the revision, hashes and steps needed to repeat it.

## What's here that's hard to find elsewhere

- **What the community toolkits actually do.** Five popular BC-250 scripts and the Nagi Windows driver, read at pinned commits: what each downloads and runs as root, what it changes, and its defects, such as passwordless sudo on by default, reverts that reset the memory split, and removing the working fan driver before its replacement builds. See the [toolkit audit](research/firmware/COMMUNITY-TOOLKITS-2026-12-04.md) and the [Windows driver audit](research/firmware/NAGI-WINDOWS-DRIVER-2026-12-06.md).
- **The P3.00 firmware, mapped.** [APCB memory records](research/firmware/APCB-MEMORY-P3.00.md) (the UMA size token `0x0712` that memory-split tools change), the [PSP boot chain](research/firmware/PSP-BOOT-CHAIN.md), the code behind each [BIOS setup option](research/firmware/SETTING-DEPENDENCIES.md), the [SMU model](research/firmware/SMU-MODEL.md) with the points where sources disagree, and how [P2.00, P3.00 and P5.00 differ](research/firmware/BIOS-VERSIONS.md).
- **Details the usual guides skip.** On stock Ubuntu, the GPU overdrive control (`pp_od_clk_voltage`) doesn't exist until the overdrive bit is added to `amdgpu.ppfeaturemask`; the [setup guide](docs/OWNER-SETUP.md#3-lower-gpu-clock-and-voltage) traces that to the kernel source. The [SPI backup record](research/firmware/BIOS-BACKUP-2026-12-03.md) adds a hash check and a diff against the community stock image to the usual programmer backup.

This builds on others' work: [elektricM/amd-bc250-docs](https://github.com/elektricM/amd-bc250-docs), the community's main reference, which already covers much of the board, including why small VRAM splits fail with "Failed to pin framebuffer" and how to drive `pp_od_clk_voltage`; [fanoush/bc250_memcfg](https://github.com/fanoush/bc250_memcfg) for the memory split; [Fred78290/nct6687d](https://github.com/Fred78290/nct6687d) for fan control; and [e-tho/bc250-acpi-fix](https://github.com/e-tho/bc250-acpi-fix), which repairs the C-state table on core-unlocked boards (the [C-state record](research/board/ACPI-CSTATES.md) here does the same for stock boards).

## How the board fits together

The APU does the computing, with eight GDDR6 chips as its only memory. Most I/O hangs off the Bolton FCH: the BIOS flash on SPI, the Realtek Ethernet chip and the M.2 slot (through a PCIe/SATA mux) on PCIe, the USB 3 ports, and the Nuvoton embedded controller on LPC. The EC runs its own program from a separate flash chip and is wired to the fan header. A Renesas controller drives the core and GPU power stages.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/board-map-dark.png">
  <img alt="Block diagram of the BC-250. Compute and memory: AMD Robin APU (U25) to Micron GDDR6 (eight devices), and the APU to the PMBus/I2C header. I/O hub, storage and EC: the Bolton-D2H FCH (SU1) links to the host BIOS flash over SPI, the RTL8111H Ethernet chip and the CBTL04083B mux over PCIe, the USB 3 ports, the LPC/TPM debug header and the NCT6686D embedded controller over LPC. The mux feeds the M.2 NVMe slot, the Ethernet chip feeds the Ethernet jack, and the embedded controller reads its own SPI flash and drives the backplane fan header. Power delivery: the ISL69247 controller drives the ISL99360 power stages; the ISL95712 regulator controller is also shown." src="docs/assets/board-map-light.png">
</picture>

Each chip and link comes from the [peripheral map](research/virt/peripheral-map.json), the [peripheral-path study](research/board/PERIPHERAL-PATHS.md) and the [firmware registry](research/firmware/registry.json). They describe the GenCAD reference design; which parts are fitted to a given board is unverified. The links from the APU to the FCH and to the ISL95712 are not traced in this data, so the map leaves them out.

At power-on the AMD security processor (PSP) starts first. It loads the SMU firmware and runs AGESA's memory training before the x86 cores are released into the BIOS:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/boot-chain-dark.png">
  <img alt="Boot chain. PSP on-chip boot ROM, then PSP off-chip boot loader. The boot loader starts the AGESA boot loaders (silicon and memory init), the PSP secure OS and the SMU firmware load. AGESA then hands off its results (APOB) and places the BIOS reset image so the x86 cores are released. All four paths lead to host PEI (AGESA and PSP/SMU modules), then host DXE (AGESA, APCB readers and the BIOS)." src="docs/assets/boot-chain-light.png">
</picture>

This order is modelled from the P3.00 image and public sources in the [PSP boot chain model](research/firmware/psp-boot-chain.json); it has not been observed on a board. Both diagrams are [Projections](https://github.com/githubnext/projections) drawn from those files, defined in [`.github/projections`](.github/projections). To redraw one after the data changes, delete the old image (Projections never overwrites a file), then run:

```bash
projections show -p board-map --trust --frame card --theme light --png docs/assets/board-map-light.png
```

## If you own a BC-250

Start with the [setup guide](docs/OWNER-SETUP.md): more usable RAM, a quiet fan curve, a lower GPU clock and voltage, and Steam, each with installable scripts and a way to undo it.

Records from a working board (stock BIOS P3.00, Ubuntu 26.04, kernel 7.0):

- [First boot inventory](research/board/FIRST-BOOT-2026-11-30.md): what stock Ubuntu detects, and which boot errors are harmless.
- [Memory split](research/board/MEMORY-SPLIT-2026-11-30.md): why the board runs short of system RAM, and how moving the GPU carve-out from 8 GB to 4 GB raised usable RAM from 7.5 to 11.4 GiB.
- [BIOS backup](research/firmware/BIOS-BACKUP-2026-12-03.md): reading the SPI flash with a Tigard and a SOIC-8 clip, verifying the dump, and how it compares with the community stock image. Take one before changing anything.
- [CPU idle states](research/board/ACPI-CSTATES.md): why the BIOS reports ACPI errors and the CPU runs without an idle driver, with a fix for stock boards. The repaired table loads cleanly at runtime; the boot-time load that should enable the idle states is untested.
- [Community toolkit audit](research/firmware/COMMUNITY-TOOLKITS-2026-12-04.md): what five popular BC-250 scripts change, what they download and run as root, and what they leave behind.
- [Windows driver audit](research/firmware/NAGI-WINDOWS-DRIVER-2026-12-06.md): what the Nagi (amdgpu-wddm) driver and installer change on the board and in Windows.
- [BIOS versions](research/firmware/BIOS-VERSIONS.md): how stock P2.00, P3.00 and P5.00 differ.

Read [Safety](docs/SAFETY.md) before trying anything that writes firmware, CMOS, clocks or voltages.

## Firmware and hardware research

- [Firmware research index](research/firmware/README.md): the P3.00 image mapped from flash layout to the code that reads each setting.
- [PSP boot chain](research/firmware/PSP-BOOT-CHAIN.md) and [PSP directory](research/firmware/PSP-DIRECTORY-P3.00.md): the security processor's boot stages and the entries it loads.
- [GDDR6 memory configuration](research/firmware/APCB-MEMORY-P3.00.md): the APCB records that set up memory, decoded.
- [SMU model](research/firmware/SMU-MODEL.md): what controls clocks, voltages and power, with the points where sources disagree.
- [Setup settings](research/firmware/SETTING-DEPENDENCIES.md): from a BIOS menu option to the firmware code that reads it.
- [Board connectivity](research/board/RECONNAISSANCE.md) and [chip references](research/chips/INDEX.md), from the public boardview.

No firmware image is distributed here. Records cite images by SHA-256 and point to where the community publishes them.

## Emulation

The longer goal is a virtual BC-250 that behaves like the real one at its firmware and device interfaces. Today that means [QEMU experiments](research/virt/QEMU-BASELINE.md), a [virtual GPU device contract](research/virt/ROBIN-DEVICE-CONTRACT.md), [bus trace replay](research/virt/BUS-TRACE-REPLAY.md), and two BIOS modules run against a modeled Super I/O ([fan controller init](research/firmware/VIRT-011-NCT6686D-EXEC.md), [fan tuning](research/firmware/VIRT-012-FANTUNING-EXEC.md)). The [fidelity gates](research/virt/FIDELITY-GATES.md) list what each result does and does not prove. Booting the stock firmware, GDDR6 training and GPU bring-up in emulation are still open.

## Try it without a board

The board simulator runs offline with Python 3.12:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python tools/sim_experiment.py experiments/examples/nominal-boot.json
```

It prints a JSON trace of a modeled boot. The [fan tachometer loss](experiments/examples/fan-tach-loss.json) and [power-good timeout](experiments/examples/power-good-timeout.json) scenarios show how the model handles faults. Run all tests with `python -m unittest discover -s tests`.

A browser workbench with the same experiments, evidence and BIOS setup data runs at [bc250-cloud-production.up.railway.app](https://bc250-cloud-production.up.railway.app/); to run it locally, see [the workbench guide](docs/CLOUD-WORKBENCH.md#test-procedures).

The paused [Rust workspace](Cargo.toml) includes [`bc250-core`](crates/bc250-core/) for model and evidence types, [`bc250-sim`](crates/bc250-sim/) for synthetic state transitions, and [`bc250ctl`](apps/bc250ctl/) for running the model offline. See [simulation status](docs/SIMULATION.md#runner-and-rust-model-status) for the differences between the Python and Rust paths.

## Contribute

You can help without a board: review a finding, reproduce a measurement on your own board, or pick up an [open issue](https://github.com/zachshallbetter/bc250-platform/issues). Start with [Contributing](CONTRIBUTING.md), and use [Discussions](https://github.com/zachshallbetter/bc250-platform/discussions) for questions and ideas. The [roadmap](docs/ROADMAP.md) and [program overview](docs/OVERVIEW.md) explain where the work is going. Report sensitive findings privately as described in [Security](SECURITY.md).

- [Architecture](docs/ARCHITECTURE.md) and [UI implementation tickets](docs/UI-TICKETS.md)
- [Engineering program review](docs/REVIEW-2026-11-21.md) and [audit remediation register](docs/AUDIT-REMEDIATION.md)

## License and credit

Created by Zach Shallbetter. Licensed under the [Apache License 2.0](LICENSE). If you reuse or build on this work, keep the [NOTICE](NOTICE) file and credit "Zach Shallbetter, BC-250 Platform" with a link to this repository. Six emulator and probe files keep their own GPL licenses, as NOTICE lists. See [Licensing and redistribution](docs/LICENSING.md) for firmware and third-party material.
