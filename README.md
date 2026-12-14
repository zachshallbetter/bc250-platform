# BC-250 Platform

Open research and tools for the ASRock AMD BC-250, the mining board built around a cut-down PlayStation 5 APU (Cyan Skillfish: 6 enabled Zen 2 cores, an RDNA-family `gfx1013` GPU and 16 GB of shared GDDR6). The goal is to make these boards dependable Linux machines for gaming, graphics and compute, and to understand them well enough to model them in software.

Everything here is written to be checked. Each finding says whether it was measured on a real board, read from source code or firmware, or produced by a simulation, and it gives the revision, hashes and steps needed to repeat it.

## If you own a BC-250

Records from a working board (stock BIOS P3.00, Ubuntu 26.04, kernel 7.0):

- [First boot inventory](research/board/FIRST-BOOT-2026-11-30.md): what stock Ubuntu detects, and which boot errors are harmless.
- [Memory split](research/board/MEMORY-SPLIT-2026-11-30.md): why the board runs short of system RAM, and how moving the GPU carve-out from 8 GB to 4 GB raised usable RAM from 7.5 to 11.4 GiB.
- [BIOS backup](research/firmware/BIOS-BACKUP-2026-12-03.md): reading the SPI flash with a Tigard and a SOIC-8 clip, verifying the dump, and how it compares with the community stock image. Take one before changing anything.
- [CPU idle states](research/board/ACPI-CSTATES.md): why the BIOS reports ACPI errors and the CPU runs without an idle driver, with a drafted SSDT fix.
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

## Contribute

You can help without a board: review a finding, reproduce a measurement on your own board, or pick up an [open issue](https://github.com/zachshallbetter/bc250-platform/issues). Start with [Contributing](CONTRIBUTING.md), and use [Discussions](https://github.com/zachshallbetter/bc250-platform/discussions) for questions and ideas. The [roadmap](docs/ROADMAP.md) and [program overview](docs/OVERVIEW.md) explain where the work is going. Report sensitive findings privately as described in [Security](SECURITY.md).

## License and credit

Created by Zach Shallbetter. Licensed under the [Apache License 2.0](LICENSE). If you reuse or build on this work, keep the [NOTICE](NOTICE) file and credit "Zach Shallbetter, BC-250 Platform" with a link to this repository. Six emulator and probe files keep their own GPL licenses, as NOTICE lists. See [Licensing and redistribution](docs/LICENSING.md) for firmware and third-party material.
