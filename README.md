# BC-250 Platform Enablement

Research and developer tools for understanding, testing, and eventually emulating the ASRock AMD BC-250. The project records how the board boots, what its firmware expects, and how virtual behavior compares with documented or measured results.

## Start without hardware

Run the synthetic boot scenario from the repository root with Python 3.12, the version used in CI. The commands below use a POSIX shell.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python tools/sim_experiment.py experiments/examples/nominal-boot.json
```

The command prints a JSON trace for a modeled boot. Try [fan tachometer loss](experiments/examples/fan-tach-loss.json) or [power-good timeout](experiments/examples/power-good-timeout.json) to see how the model handles failures. The demo uses checked-in fixtures and needs only the Python dependencies.

For an interactive view of the same research, follow the [local Python workbench instructions](docs/CLOUD-WORKBENCH.md#test-procedures). The workbench includes the experiment traces, component evidence, and firmware setup metadata.

## What works today

| Work | Available evidence |
|---|---|
| Synthetic board simulation | Reproducible boot, reset, and fault scenarios with a [documented model](docs/SIMULATION.md). |
| QEMU platform experiments | A [generic Linux guest](research/virt/QEMU-BASELINE.md), a [synthetic Robin discovery fixture](research/virt/ROBIN-DISCOVERY-FIXTURE.md), and [bus trace replay](research/virt/BUS-TRACE-REPLAY.md). |
| Firmware analysis | [P3.00 directory and setup metadata](research/firmware/README.md), [PSP and GDDR6 boot evidence](research/firmware/ROBIN-BOOT-EVIDENCE.md), and two isolated BIOS module runs against a modeled Super I/O. |
| Board research | A [source-qualified connector inventory](research/board/RECONNAISSANCE.md), [chip references](research/chips/INDEX.md), and a [stock board commissioning plan](docs/HARDWARE-CHECK.md). |

Stock BC-250 firmware boot, GDDR6 training, Robin GPU initialization, and output validation on a reference board remain open. The [fidelity gates](research/virt/FIDELITY-GATES.md) show which results come from source analysis, synthetic execution, or physical measurement.

## Contribute

Start with [Contributing](CONTRIBUTING.md) for test commands, evidence requirements, and ways to help without a board. The [roadmap](docs/ROADMAP.md), [issue tracker](https://github.com/zachshallbetter/bc250-platform/issues), and [workstream ownership](docs/WORK-OWNERSHIP.md) show where work lives. For the design behind the tools, see [architecture](docs/ARCHITECTURE.md) and the [program overview](docs/OVERVIEW.md).

See [Safety](docs/SAFETY.md) before proposing a physical-board experiment and [Security](SECURITY.md) for reporting sensitive findings.

## License and release status

Licensed under the [Apache License 2.0](LICENSE). If you reuse or build on this work, keep the [NOTICE](NOTICE) file and credit Zach Shallbetter, BC-250 Platform. Six emulator and probe files keep their own GPL licenses, as NOTICE lists. See [Licensing and redistribution](docs/LICENSING.md) for firmware and third-party material.
