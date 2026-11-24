"""Compare ordered, observable SPI reads without using payload bytes or timing."""
import argparse
import itertools
import json
from pathlib import Path
import re
import sys


def read_capture(trace, record):
    if record["origin"] not in ("board", "public", "emulator", "synthetic"):
        raise ValueError("unknown capture origin")
    if record["boot"] not in ("cold", "warm"):
        raise ValueError("capture boot must be cold or warm")
    if not isinstance(record["window"], str) or not record["window"].strip():
        raise ValueError("window must identify the capture span")
    if not isinstance(record["window_complete"], bool):
        raise ValueError("window_complete must be true or false")

    flash_size = record["flash_bytes"]
    if type(flash_size) is not int or flash_size <= 0:
        raise ValueError("flash_bytes must be a positive integer")
    image = record.get("spi_sha256")
    if image is not None and (not isinstance(image, str) or not re.fullmatch("[a-f0-9]{64}", image)):
        raise ValueError("spi_sha256 must be a lowercase SHA-256")

    reads = []
    ignored = 0
    counters = None
    with trace.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            row = line.strip()
            if row.startswith("# stats:") and (reads or ignored):
                stats = dict(re.findall(r"(txn_dropped|pio_overflow)=(\d+)", row))
                counters = {key: int(value) for key, value in stats.items()}
            if not row or row.startswith("#"):
                continue
            counters = None
            try:
                timestamp, opcode, address, size = (int(field, 0) for field in row.split(","))
            except ValueError as error:
                raise ValueError(f"invalid SPI CSV row {number}") from error
            if timestamp < 0 or address < 0 or size < 0 or not 0 <= opcode <= 255:
                raise ValueError(f"invalid SPI values in row {number}")
            if opcode == 3 and size and address + size <= flash_size:
                reads.append({"opcode": opcode, "address": address, "length": size})
            else:
                ignored += 1

    reasons = []
    if not image:
        reasons.append("unknown_spi_digest")
    if not record["window_complete"] or not reads:
        reasons.append("incomplete_window")
    if counters is None or len(counters) != 2:
        reasons.append("unknown_capture_losses")
    elif any(counters.values()):
        reasons.append("reported_capture_losses")
    if ignored:
        reasons.append("reads_outside_comparison_scope")
    if record["origin"] == "board":
        if not record.get("board_revision"):
            reasons.append("unknown_board_revision")
        if not image or record.get("spi_backup_sha256") != [image, image]:
            reasons.append("missing_matching_spi_backups")
    return reads, ignored, counters, reasons


def compare(reference, reference_record, candidate, candidate_record):
    left, left_ignored, left_losses, left_reasons = read_capture(reference, reference_record)
    right, right_ignored, right_losses, right_reasons = read_capture(candidate, candidate_record)
    incompatible = [
        f"different_{key}" for key in ("boot", "window", "flash_bytes", "spi_sha256")
        if reference_record.get(key) is not None and candidate_record.get(key) is not None
        and reference_record[key] != candidate_record[key]
    ]
    left_board = reference_record.get("board_revision")
    right_board = candidate_record.get("board_revision")
    if left_board and right_board and left_board != right_board:
        incompatible.append("different_board_revision")

    last_match = first_difference = None
    if not incompatible:
        for index, (expected, observed) in enumerate(itertools.zip_longest(left, right), 1):
            if expected != observed:
                first_difference = {"index": index, "reference": expected, "candidate": observed}
                break
            last_match = {"index": index, **expected}

    verdict = "match"
    if incompatible:
        verdict = "incomparable"
    elif left_reasons or right_reasons:
        verdict = "incomplete"
    elif first_difference is not None:
        verdict = "mismatch"
    return {
        "verdict": verdict,
        "reference": {"reads": len(left), "ignored": left_ignored, "losses": left_losses, "incomplete": left_reasons},
        "candidate": {"reads": len(right), "ignored": right_ignored, "losses": right_losses, "incomplete": right_reasons},
        "incompatible": incompatible,
        "last_matching_read": last_match,
        "first_observed_difference": first_difference,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("reference_record", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("candidate_record", type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare(
            args.reference, json.loads(args.reference_record.read_text(encoding="utf-8")),
            args.candidate, json.loads(args.candidate_record.read_text(encoding="utf-8")),
        )
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"psp_spi_compare: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["verdict"] == "match" else 1


if __name__ == "__main__":
    raise SystemExit(main())
