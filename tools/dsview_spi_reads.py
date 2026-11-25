"""Export standard SPI reads from a DSView v3 session as offset/length JSONL."""

import argparse
from configparser import ConfigParser, Error as ConfigError
from itertools import islice
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import numpy as np


def sample_blocks(session):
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


def standard_reads(frames):
    for bits in frames:
        if len(bits) <= 32 or len(bits) % 8:
            continue
        command, *address = np.packbits(bits[:32])
        if command != 0x03:
            continue
        offset = int.from_bytes(bytes(address), "big")
        length = (len(bits) - 32) // 8
        if offset + length <= 1 << 24:
            yield {"offset": offset, "length": length}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path, help="a .dsl file with a saved SPI decoder")
    parser.add_argument("--limit", type=int, help="maximum number of complete standard reads")
    args = parser.parse_args()
    if args.limit is not None and args.limit <= 0:
        parser.error("--limit must be positive")
    try:
        with ZipFile(args.session) as session:
            for event in islice(standard_reads(complete_frames(sample_blocks(session))), args.limit):
                print(json.dumps(event))
    except (BadZipFile, ConfigError, KeyError, OSError, TypeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
