"""Compare ordered standard-read transactions from two BC-250 SPI traces."""

import argparse
from itertools import zip_longest
import json
from pathlib import Path


FLASH_BYTES = 16 * 1024 * 1024


def read_events(path):
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            try:
                event = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{path}:{line_number}: invalid JSON") from error
            if not isinstance(event, dict) or event.keys() != {"offset", "length"}:
                raise ValueError(f"{path}:{line_number}: expected offset and length fields")
            offset, length = event["offset"], event["length"]
            if type(offset) is not int or type(length) is not int:
                raise ValueError(f"{path}:{line_number}: expected integer offset and length")
            if not (offset >= 0 and length > 0 and offset + length <= FLASH_BYTES):
                raise ValueError(f"{path}:{line_number}: read outside the 16 MiB flash")
            yield event


def compare(reference_path, candidate_path):
    matched = 0
    for expected, observed in zip_longest(read_events(reference_path), read_events(candidate_path)):
        if expected is None:
            if matched == 0:
                raise ValueError("reference has no reads")
            return {"status": "reference_exhausted", "matched_reads": matched}
        if observed is None:
            status = "matched_prefix" if matched else "no_reads"
            return {"status": status, "matched_reads": matched}
        if expected != observed:
            return {"status": "mismatch", "matched_reads": matched, "read": matched + 1,
                    "expected": expected, "observed": observed}
        matched += 1
    if matched == 0:
        raise ValueError("reference has no reads")
    return {"status": "match", "matched_reads": matched}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="board SPI read metadata in JSONL")
    parser.add_argument("candidate", type=Path, help="SPI read metadata to compare, in JSONL")
    args = parser.parse_args()
    try:
        result = compare(args.reference, args.candidate)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result))
    return int(result["status"] in {"mismatch", "no_reads"})


if __name__ == "__main__":
    raise SystemExit(main())
