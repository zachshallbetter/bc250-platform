"""Compare ordered standard-read transactions from two BC-250 SPI traces."""

import argparse
import csv
from itertools import groupby, islice, zip_longest
import json
from pathlib import Path


FLASH_BYTES = 16 * 1024 * 1024


def flash_read(offset, length, location):
    if type(offset) is not int or type(length) is not int:
        raise ValueError(f"{location}: expected integer offset and length")
    if not (offset >= 0 and length > 0 and offset + length <= FLASH_BYTES):
        raise ValueError(f"{location}: read outside the 16 MiB flash")
    return {"offset": offset, "length": length}


def read_events(path):
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue  # a blank line (such as a trailing newline pair) carries no read
            try:
                event = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{path}:{line_number}: invalid JSON") from error
            if not isinstance(event, dict) or event.keys() != {"offset", "length"}:
                raise ValueError(f"{path}:{line_number}: expected offset and length fields")
            yield flash_read(event["offset"], event["length"], f"{path}:{line_number}")


def packet_rows(rows, path):
    for line_number, row in enumerate(rows, 2):
        try:
            _, packet, mosi, _ = row
            packet_id = int(packet)
        except ValueError as error:
            raise ValueError(f"{path}:{line_number}: invalid PSPEmu CSV row") from error
        yield packet_id, mosi


def read_pspemu_events(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.reader(source, strict=True)
        if next(rows, None) != ["Time [s]", "Packet ID", "MOSI", "MISO"]:
            raise ValueError(f"{path}: invalid PSPEmu SPI trace header")
        previous_id = -1
        for packet_id, packet in groupby(packet_rows(rows, path), key=lambda row: row[0]):
            location = f"{path}: packet {packet_id}"
            if packet_id <= previous_id:
                raise ValueError(f"{location}: packet IDs must increase")
            previous_id = packet_id
            try:
                command, high, middle, low = bytes(int(mosi, 16) for _, mosi in islice(packet, 4))
            except ValueError as error:
                raise ValueError(f"{location}: invalid standard-read header") from error
            if command != 0x03:
                raise ValueError(f"{location}: expected PSPEmu standard-read opcode 0x03")
            offset = (high << 16) | (middle << 8) | low
            length = sum(1 for _ in packet)
            yield flash_read(offset, length, location)


def compare(reference, candidate):
    matched = 0
    for expected, observed in zip_longest(reference, candidate):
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


def read_ranges(events):
    for index, event in enumerate(events, 1):
        start = event["offset"]
        yield index, start, start + event["length"]


def compare_read_addresses(reference, candidate):
    reference = read_ranges(reference)
    candidate = read_ranges(candidate)
    expected = next(reference, None)
    if expected is None:
        raise ValueError("reference has no reads")
    observed = next(candidate, None)
    if observed is None:
        return {"status": "no_reads", "matched_bytes": 0}

    expected_read, expected_offset, expected_end = expected
    observed_read, observed_offset, observed_end = observed
    matched = 0
    while True:
        if expected_offset != observed_offset:
            return {"status": "mismatch", "matched_bytes": matched,
                    "reference_read": expected_read, "candidate_read": observed_read,
                    "expected_offset": expected_offset, "observed_offset": observed_offset}

        # Consume the shared part in one operation, even if one packet ends sooner.
        end = min(expected_end, observed_end)
        matched += end - expected_offset
        expected_offset = observed_offset = end
        if end == expected_end:
            expected = next(reference, None)
            if expected is not None:
                expected_read, expected_offset, expected_end = expected
        if end == observed_end:
            observed = next(candidate, None)
            if observed is not None:
                observed_read, observed_offset, observed_end = observed

        if expected is None:
            status = "match" if observed is None else "reference_exhausted"
            return {"status": status, "matched_bytes": matched}
        if observed is None:
            return {"status": "matched_prefix", "matched_bytes": matched}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="board SPI read metadata in JSONL")
    parser.add_argument("candidate", type=Path, help="SPI read metadata to compare")
    parser.add_argument("--candidate-format", choices=("jsonl", "pspemu-csv"), default="jsonl")
    parser.add_argument("--ignore-packet-boundaries", action="store_true",
                        help="compare the sequence of flash byte offsets across packet boundaries")
    args = parser.parse_args()
    try:
        read_candidate = read_pspemu_events if args.candidate_format == "pspemu-csv" else read_events
        compare_traces = compare_read_addresses if args.ignore_packet_boundaries else compare
        result = compare_traces(read_events(args.reference), read_candidate(args.candidate))
    except (csv.Error, OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result))
    return int(result["status"] in {"mismatch", "no_reads"})


if __name__ == "__main__":
    raise SystemExit(main())
