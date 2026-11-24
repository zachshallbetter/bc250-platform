# Contributing

The [README](README.md#start-without-hardware) walks through the synthetic demo. You can reproduce a trace, improve a fixture, review a source claim, or report a documentation problem without a BC-250.

## Pick a change

Check the [issue tracker](https://github.com/zachshallbetter/bc250-platform/issues), [roadmap](docs/ROADMAP.md), and [workstream ownership](docs/WORK-OWNERSHIP.md) for related work. The [research issue template](.github/ISSUE_TEMPLATE/research.yml) is a starting point for a new experiment.

For a research result, include the hypothesis, expected result, exact reproduction steps, and the observed outcome. Pin source revisions or hashes. Label evidence as source-derived, synthetic, or measured on a physical board. For board observations, include the PCB revision, BIOS version or image hash, kernel and driver versions where relevant, and cold or warm boot state. Include enough context to reproduce a negative result.

## Run the checks

Use the Python 3.12 environment from the README. These are the commands in [GitHub Actions](.github/workflows/scaffold.yml):

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s apps/bc250-cloud/python -p 'test_*.py' -v
python tools/sim_experiment.py experiments/examples/nominal-boot.json
python tools/sim_experiment.py experiments/examples/fan-tach-loss.json
python tools/sim_experiment.py experiments/examples/power-good-timeout.json
```

In a pull request, link the issue, describe the change and its limits, and include the commands and results you verified. Add regression coverage for new behavior or a reproduced bug. Record any skipped checks or hardware assumptions.

## Share evidence responsibly

Use original or appropriately licensed fixtures. Keep raw BIOS, PSP and SMU firmware, full boardviews, proprietary SDK or game material, and unsanitized board logs outside Git. Submit relevant hashes, public source links, and reviewed excerpts or summaries. Remove serial numbers, private network and file paths, and credentials from attachments and screenshots. See [Licensing](docs/LICENSING.md), [Security](SECURITY.md), and [Safety](docs/SAFETY.md).
