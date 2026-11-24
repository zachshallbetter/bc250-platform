"""Run one allowlisted QEMU experiment and write its emulator-run report (VIRT-009).

Uses the workbench's own lab (apps/bc250-cloud/python/qemu_lab.py), so the report has the same shape
as GET /v1/qemu/report: schemas/emulator-run.schema.json, backend QEMU_guest, origin derived_analysis,
verification unverified. It is not the MODEL_ONLY simulation envelope and never BC-250 evidence.

The lab's own gates apply: the image must match the pinned SHA-256 and QEMU must be found. When the lab
is blocked the tool prints why, writes nothing and exits 2. Failed runs are written and exit 1.
"""
import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas" / "emulator-run.schema.json"
_spec = importlib.util.spec_from_file_location("bc250_qemu_lab", ROOT / "apps" / "bc250-cloud" / "python" / "qemu_lab.py")
LAB = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LAB)


def source_revision(root=ROOT):
    """HEAD commit of the checkout, with -dirty when tracked files differ; None outside a git checkout."""
    try:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=30, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, timeout=30, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return head + ("-dirty" if dirty else "")


def validate(report):
    """Schema errors as strings; empty when the report is valid."""
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in validator.iter_errors(report)]


def run_report(lab, experiment, revision):
    """Run ``experiment`` to completion on ``lab`` and return its validated report."""
    lab.start(experiment)
    lab.wait(LAB.RUN_TIMEOUT_SECONDS + 60)
    report = lab.report(source_revision=revision)
    if report is None:
        raise RuntimeError("the run did not finish")
    errors = validate(report)
    if errors:
        raise RuntimeError("report does not match schemas/emulator-run.schema.json: " + "; ".join(errors))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--experiment", required=True, choices=sorted(LAB.EXPERIMENTS))
    parser.add_argument("--image", type=Path, required=True, help="the pinned generic guest ISO (verified by SHA-256)")
    parser.add_argument("--qemu", default=None, help="qemu-system-x86_64 path (default: PATH)")
    parser.add_argument("--robin-qemu", default=None,
                        help="QEMU 11.1.3 build with the robin-pci-stub device (needed for robin_pci_boot)")
    parser.add_argument("--out", type=Path, required=True, help="new report file (never overwritten)")
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"{args.out} exists; the report is never overwritten")
    env = {LAB.ENV_ENABLED: "1", LAB.ENV_IMAGE: str(args.image)}
    if args.qemu:
        env[LAB.ENV_BINARY] = args.qemu
    if args.robin_qemu:
        env[LAB.ENV_ROBIN_BINARY] = args.robin_qemu
    lab = LAB.QemuLab(env)
    block = lab.reason if not lab.enabled else lab.experiment_blocks.get(args.experiment)
    if block:
        print(block, file=sys.stderr)
        return 2
    report = run_report(lab, args.experiment, source_revision())
    with open(args.out, "x", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"out": str(args.out), "state": report["run"]["state"], "failures": report["run"]["failures"]},
                     indent=1))
    return 0 if report["run"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
