"""Repoint an AMD C-state SSDT onto the processor objects a given DSDT actually declares.

Offline text transform. No BIOS bytes live in this repo: run it on the board against that
board's own decompiled tables.

Background. The BC-250 stock BIOS ships an "AMD CPU" SSDT whose C-state packages are attached
to processor objects named `\\_PR.C000`..`C00B`, but the AMI DSDT declares its processors as
`\\_PR.P000`..`P00F`. The names never resolve, so the twelve `_CST`/`_CSD` packages are dropped
and `acpi_idle` registers no driver (see research/board/ACPI-CSTATES.md). The fix keeps the
firmware's own C-state packages verbatim and only corrects the processor object names to the ones
the DSDT declares, for the present topology.

    # on the board, as root:
    sudo acpidump -b && iasl -d ssdt*.dat            # decompile the AMD C-state SSDT
    python3 tools/acpi_fix_ssdt.py ssdt1.dsl --out bc250-cstates.dsl
    iasl bc250-cstates.dsl                            # -> bc250-cstates.aml

The transform, per line: the External declarations and Scope headers that name a source
processor object (`\\_PR.<from><suffix>`) are rewritten to the target prefix, and External object
type is set to ProcessorObj (the DSDT declares Processor() objects). The OEM revision is bumped so
an initramfs/configfs override cleanly supersedes the stock table. Every `_CST`/`_CSD` body is left
byte-for-byte unchanged. Exit codes: 0 written, 2 nothing matched / bad input.
"""
from __future__ import annotations

import argparse
import re
import sys


def transform(text: str, from_prefix: str, to_prefix: str, bump_rev: bool) -> tuple[str, int]:
    """Return (rewritten text, number of processor-object renames)."""
    renames = 0

    # External (_PR_.C000, DeviceObj)  ->  External (\_PR.P000, ProcessorObj)
    ext = re.compile(
        r"External \(\\?_PR_?\." + re.escape(from_prefix) + r"(\w+), \w+Obj\)"
    )

    # Scope (\_PR.C000)  ->  Scope (\_PR.P000)
    scope = re.compile(
        r"Scope \(\\_PR\." + re.escape(from_prefix) + r"(\w+)\)"
    )

    out_lines = []
    for line in text.splitlines(keepends=True):
        m = ext.search(line)
        if m:
            line = ext.sub(r"External (\\_PR." + to_prefix + r"\1, ProcessorObj)", line)
            renames += 1
            out_lines.append(line)
            continue
        m = scope.search(line)
        if m:
            line = scope.sub(r"Scope (\\_PR." + to_prefix + r"\1)", line)
            renames += 1
            out_lines.append(line)
            continue
        out_lines.append(line)

    result = "".join(out_lines)

    if bump_rev:
        # Bump the trailing OEM revision in the DefinitionBlock header by 1.
        def _bump(m: "re.Match[str]") -> str:
            return m.group(1) + f"0x{int(m.group(2), 16) + 1:08X}" + m.group(3)

        result, n = re.subn(
            r'(DefinitionBlock \([^\n]*?, )0x([0-9A-Fa-f]{8})(\))',
            _bump,
            result,
            count=1,
        )
        if n == 0:
            print("warning: no DefinitionBlock OEM revision found to bump", file=sys.stderr)

    return result, renames


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", help="decompiled AMD C-state SSDT (.dsl) from the board")
    ap.add_argument("--out", help="output .dsl path (default: stdout)")
    ap.add_argument("--from-prefix", default="C",
                    help="processor-object prefix in the source SSDT (default: C)")
    ap.add_argument("--to-prefix", default="P",
                    help="processor-object prefix the DSDT declares (default: P)")
    ap.add_argument("--no-bump-rev", action="store_true",
                    help="do not bump the OEM revision")
    args = ap.parse_args(argv)

    try:
        with open(args.input, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        print(f"error: cannot read {args.input}: {exc}", file=sys.stderr)
        return 2

    result, renames = transform(
        text, args.from_prefix, args.to_prefix, bump_rev=not args.no_bump_rev
    )

    if renames == 0:
        print(
            f"error: no \\_PR.{args.from_prefix}* processor objects found to repoint; "
            "is this the AMD C-state SSDT?",
            file=sys.stderr,
        )
        return 2

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(result)
        print(f"repointed {renames} references {args.from_prefix}* -> {args.to_prefix}* "
              f"-> {args.out}")
    else:
        sys.stdout.write(result)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
