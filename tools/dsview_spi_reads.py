"""Export standard SPI reads from a DSView v3 session as offset/length JSONL.

Only complete standard reads (opcode 0x03) inside the 16 MiB flash are exported. Read frames
that cannot be exported are counted instead of skipped silently: a 0x03 read past 16 MiB, a
0x03 frame with no whole address and data bytes, and other read opcodes (fast, dual, quad and
4-byte reads), whose offsets this exporter does not decode. Any such frame makes the exported
trace incomplete, so the command reports the counts on stderr and exits 1 unless
--allow-dropped-reads is given. Non-read commands (status, ID, write enable) are not reads
and are ignored.
"""

import argparse
from collections import Counter
from configparser import ConfigParser, Error as ConfigError
from itertools import islice
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

FLASH_BYTES = 1 << 24
STANDARD_READ = 0x03
# Read opcodes whose offset this exporter does not decode: fast read and its dual/quad and 4-byte forms,
# plus the 4-byte standard read.
OTHER_READS = {0x0B: "fast_read", 0x3B: "dual_output_read", 0x6B: "quad_output_read", 0xBB: "dual_io_read",
               0xEB: "quad_io_read", 0x13: "read_4byte", 0x0C: "fast_read_4byte"}


def sample_blocks(session):
    import numpy as np

    config = ConfigParser()
    config.read_string(session.read("header").decode("ascii"))
    if config["version"]["version"] != "3":
        raise ValueError("expected a DSView v3 session")
    header = config["header"]
    remaining = header.getint("total samples")
    decoder, = [item for item in json.loads(session.read("decoders")) if item["id"].endswith(":spi")]
    options = decoder["options"]
    if (options["cpol"], options["cpha"], options["cs_polarity"],
        options["bitorder"], options["wordsize"]) != (0, 0, "active-low", "msb-first", 8):
        raise ValueError("expected active-low, mode 0, MSB-first, 8-bit SPI")
    roles = {role: channel for mapping in decoder["channel"] for role, channel in mapping.items()}
    channels = [roles[role] for role in ("cs", "clk", "mosi")]
    if len(set(channels)) != len(channels):
        raise ValueError("SPI chip select, clock, and MOSI must use distinct channels")

    for block in range(header.getint("total blocks")):
        packed = [session.read(f"L-{channel}/{block}") for channel in channels]
        size = min(len(packed[0]) * 8, remaining)
        if size <= 0 or any(len(data) != len(packed[0]) for data in packed):
            raise ValueError("inconsistent SPI sample block lengths")
        yield tuple(np.unpackbits(np.frombuffer(data, dtype=np.uint8), bitorder="little")[:size]
                    for data in packed)
        if size == remaining:
            return
        remaining -= size
    raise ValueError("session ended before the declared sample count")


def complete_frames(blocks):
    import numpy as np

    previous_cs = previous_clk = 0
    pending = None
    for cs, clk, mosi in blocks:
        changes = np.flatnonzero(np.diff(cs, prepend=previous_cs))
        rising = np.flatnonzero(np.diff(clk, prepend=previous_clk) == 1)
        boundaries = np.searchsorted(rising, changes)
        bits = mosi[rising]
        start = 0
        for level, boundary in zip(cs[changes], boundaries):
            if level == 0:
                pending = []
                start = boundary
            elif pending is not None:
                pending.append(bits[start:boundary])
                yield np.concatenate(pending)
                pending = None
        if pending is not None:
            pending.append(bits[start:])
        previous_cs, previous_clk = int(cs[-1]), int(clk[-1])


def msb_first(bits):
    """Integer value of a sequence of 0/1 bits, most significant first."""
    value = 0
    for bit in bits:
        value = value << 1 | int(bit)
    return value


def standard_reads(frames, dropped=None):
    """Yield complete standard reads; count read frames that cannot be exported in ``dropped``."""
    dropped = Counter() if dropped is None else dropped
    for bits in frames:
        if len(bits) < 8:
            continue
        command = msb_first(bits[:8])
        if command in OTHER_READS:
            dropped[OTHER_READS[command]] += 1
            continue
        if command != STANDARD_READ:
            continue
        if len(bits) <= 32 or len(bits) % 8:
            dropped["partial_standard_read"] += 1
            continue
        offset = msb_first(bits[8:32])
        length = (len(bits) - 32) // 8
        if offset + length > FLASH_BYTES:
            dropped["standard_read_past_16mib"] += 1
            continue
        yield {"offset": offset, "length": length}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path, help="a .dsl file with a saved SPI decoder")
    parser.add_argument("--limit", type=int, help="maximum number of complete standard reads")
    parser.add_argument("--allow-dropped-reads", action="store_true",
                        help="exit 0 even when read frames could not be exported")
    args = parser.parse_args()
    if args.limit is not None and args.limit <= 0:
        parser.error("--limit must be positive")
    dropped = Counter()
    try:
        with ZipFile(args.session) as session:
            for event in islice(standard_reads(complete_frames(sample_blocks(session)), dropped), args.limit):
                print(json.dumps(event))
    except (BadZipFile, ConfigError, KeyError, OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    if dropped:
        counts = ", ".join(f"{reason} {count}" for reason, count in sorted(dropped.items()))
        print(f"dsview_spi_reads: {sum(dropped.values())} read frame(s) not exported ({counts}); "
              "the exported trace is incomplete", file=sys.stderr)
        return 0 if args.allow_dropped_reads else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
