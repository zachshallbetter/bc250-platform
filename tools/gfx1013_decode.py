"""Decode the original gfx1013 instruction-stream fixtures with an installed llvm-mc (VIRT-006).

Reads research/virt/gfx1013/decode-fixtures.json, disassembles every stream for each
listed GPU target, and writes or checks the recorded output
(research/virt/gfx1013/decode-golden.json). Decoding shows only how LLVM's
disassembler reads the bytes; it says nothing about how any GPU, emulator or gem5
would execute them.

Nothing is built or downloaded. llvm-mc is located from $BC250_LLVM_MC, then PATH,
then the Homebrew path. Invalid encodings are reported per stream line, never guessed.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "research/virt/gfx1013/decode-fixtures.json"
GOLDEN = ROOT / "research/virt/gfx1013/decode-golden.json"
HOMEBREW_MC = "/opt/homebrew/opt/llvm/bin/llvm-mc"
COMMAND = "llvm-mc --disassemble -triple=amdgcn -mcpu={cpu} {stream}.txt"
WARNING = re.compile(r":(\d+):(\d+): warning: invalid instruction encoding")


def find_llvm_mc():
    for candidate in (os.environ.get("BC250_LLVM_MC"), shutil.which("llvm-mc"), HOMEBREW_MC):
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def tool_version(mc):
    out = subprocess.run([mc, "--version"], capture_output=True, text=True, timeout=30, check=False).stdout
    return next((line.strip() for line in out.splitlines() if "version" in line.lower()), "unknown")


def decode_stream(mc, cpu, byte_lines):
    """Disassemble one stream; return decoded instructions and invalid-encoding positions."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "stream.txt"
        path.write_text("\n".join(byte_lines) + "\n", encoding="ascii")
        proc = subprocess.run([mc, "--disassemble", "-triple=amdgcn", f"-mcpu={cpu}", str(path)],
                              capture_output=True, text=True, timeout=60, check=False)
    instructions = [line.strip() for line in proc.stdout.splitlines()
                    if line.startswith("\t") and not line.strip().startswith(".")]
    invalid = [{"line": int(m.group(1)), "column": int(m.group(2))} for m in WARNING.finditer(proc.stderr)]
    return {"exit_code": proc.returncode, "instructions": instructions, "invalid_encodings": invalid}


def generate(mc, fixtures):
    results = {}
    for stream in fixtures["streams"]:
        results[stream["id"]] = {cpu: decode_stream(mc, cpu, stream["bytes"]) for cpu in fixtures["cpus"]}
    return {
        "schema_version": "0.1",
        "golden_kind": "bc250_gfx1013_decode_golden",
        "issue": "VIRT-006",
        "tool": {"name": "llvm-mc", "version": tool_version(mc), "command_template": COMMAND},
        "fixtures_sha256": _sha256(FIXTURES.read_bytes()),
        "cpus": list(fixtures["cpus"]),
        "results": results,
        "interpretation": "Disassembler output only. It shows how LLVM decodes the bytes, not how any device "
                          "or simulator executes them.",
    }


def _sha256(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


def structural_errors(golden, fixtures):
    """Checks that need no llvm-mc: every stream and target present, invalid lines in range."""
    errors = []
    if golden.get("golden_kind") != "bc250_gfx1013_decode_golden":
        errors.append("wrong golden_kind")
    if golden.get("cpus") != fixtures["cpus"]:
        errors.append("cpu list differs from fixtures")
    if golden.get("fixtures_sha256") != _sha256(FIXTURES.read_bytes()):
        errors.append("fixtures changed since the golden output was recorded")
    for stream in fixtures["streams"]:
        per_cpu = golden.get("results", {}).get(stream["id"])
        if per_cpu is None:
            errors.append(f"missing stream {stream['id']}")
            continue
        for cpu in fixtures["cpus"]:
            result = per_cpu.get(cpu)
            if result is None:
                errors.append(f"missing {stream['id']}/{cpu}")
                continue
            for bad in result["invalid_encodings"]:
                if not 1 <= bad["line"] <= len(stream["bytes"]):
                    errors.append(f"{stream['id']}/{cpu}: invalid line {bad['line']} out of range")
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", type=Path, help="new golden file to create (never overwritten)")
    group.add_argument("--check", action="store_true", help="compare a fresh decode with the committed golden")
    args = parser.parse_args(argv)
    mc = find_llvm_mc()
    if mc is None:
        parser.error("llvm-mc not found (set BC250_LLVM_MC)")
    fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
    fresh = generate(mc, fixtures)
    if args.write:
        with open(args.write, "x", encoding="utf-8") as handle:
            handle.write(json.dumps(fresh, indent=1, sort_keys=True) + "\n")
        return 0
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    if fresh["tool"]["version"] != golden["tool"]["version"]:
        print(f"llvm-mc version differs ({fresh['tool']['version']} vs {golden['tool']['version']}); "
              "outputs not compared", file=sys.stderr)
        return 2
    if fresh["results"] != golden["results"]:
        print("decode output differs from the committed golden", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
