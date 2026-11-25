"""Record a local firmware file's length and SHA-256 without exposing its bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import string
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--kind", required=True, choices=("boot-rom", "spi-image", "off-chip-loader", "analysis"))
    parser.add_argument("--source", help="Use a source label suitable for the intended audience")
    parser.add_argument("--board-revision")
    parser.add_argument("--silicon-revision")
    parser.add_argument("--bios-version")
    parser.add_argument("--scope", choices=("raw-capture", "normalized", "unknown"), default="unknown")
    parser.add_argument("--reuse-terms")
    parser.add_argument("--expected-byte-length", type=int)
    parser.add_argument("--expected-sha256")
    args = parser.parse_args(argv)

    expected_digest = args.expected_sha256
    if expected_digest is not None:
        if len(expected_digest) != 64 or any(char not in string.hexdigits for char in expected_digest):
            parser.error("--expected-sha256 must contain exactly 64 hexadecimal digits")
        expected_digest = expected_digest.lower()
    if args.expected_byte_length is not None and args.expected_byte_length < 1:
        parser.error("--expected-byte-length must be positive")

    digest = hashlib.sha256()
    byte_length = 0
    try:
        with args.file.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
                byte_length += len(block)
    except OSError as error:
        print(f"rom_intake: input is unreadable ({error.strerror})", file=sys.stderr)
        return 1
    if not byte_length:
        print("rom_intake: input is empty", file=sys.stderr)
        return 1

    sha256 = digest.hexdigest()
    sha256_match = None if expected_digest is None else expected_digest == sha256
    length_match = None if args.expected_byte_length is None else args.expected_byte_length == byte_length
    provenance = {
        "source": args.source,
        "board_revision": args.board_revision,
        "silicon_revision": args.silicon_revision,
        "bios_version": args.bios_version,
        "scope": args.scope,
        "reuse_terms": args.reuse_terms,
    }
    missing = [
        field for field in ("source", "board_revision", "silicon_revision", "reuse_terms")
        if not (provenance[field] or "").strip()
    ]
    if args.scope == "unknown":
        missing.append("scope")
    if args.kind in ("spi-image", "off-chip-loader", "analysis") and not (args.bios_version or "").strip():
        missing.append("bios_version")
    print(json.dumps({
        "kind": args.kind,
        "byte_length": byte_length,
        "sha256": sha256,
        "expected_byte_length": args.expected_byte_length,
        "expected_sha256": expected_digest,
        "byte_length_match": length_match,
        "sha256_match": sha256_match,
        "provenance": provenance,
        "missing_provenance": missing,
    }, indent=2))
    return int(False in (length_match, sha256_match))


if __name__ == "__main__":
    raise SystemExit(main())
