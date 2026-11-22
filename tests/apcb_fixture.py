"""Builds wholly synthetic APCB blobs for decoder tests; no vendor bytes.

The layout follows the format source cited in tools/apcb_decode.py: a 0x20-byte
V2 header, 0x10-byte group headers, 0x10-byte entry headers, and parameter
lists of u32 attribute words (time point, 13-bit token, size - 1) ending in
token 0x1FFF, followed by the packed little-endian values.
"""
import struct

MEMORY_GROUP, CBS_GROUP = 0x1704, 0x1707


def attribute(token, size, time_point=1):
    return time_point | token << 8 | (size - 1) << 21


def parameter_body(params):
    attrs = b"".join(struct.pack("<I", attribute(t, s)) for t, s, _ in params)
    attrs += struct.pack("<I", attribute(0x1FFF, 1, time_point=0))
    values = b"".join(v.to_bytes(s, "little") for _, s, v in params)
    return attrs + values


def entry(group_id, entry_id, body, context_type=0):
    size = 0x10 + len(body)
    header = struct.pack("<HHHHBBBBBBH", group_id, entry_id, size, 0, context_type, 0, 0, 0, 0, 0, 0)
    return header + body + b"\0" * (-size % 4)


def group(signature, group_id, entries):
    body = b"".join(entries)
    return struct.pack("<4sHHHHI", signature, group_id, 0x10, 1, 0, 0x10 + len(body)) + body


# (token, size, value) for the synthetic memory list: one value of each width.
MEMORY_PARAMS = ((0x0705, 1, 0x00), (0x070B, 4, 1234), (0x0702, 2, 0xFFFF), (0x0712, 8, 0x1122334455667788))
CBS_PARAMS = ((0x14, 1, 0x30), (0x120, 4, 7))


def build_apcb(groups=None):
    groups = groups if groups is not None else [
        group(b"MEMG", MEMORY_GROUP, [entry(MEMORY_GROUP, 0x08, parameter_body(MEMORY_PARAMS)),
                                      entry(MEMORY_GROUP, 0x31, b"\x55" * 12)]),
        group(b"CBSG", CBS_GROUP, [entry(CBS_GROUP, 0x0F, parameter_body(CBS_PARAMS))]),
    ]
    body = b"".join(groups)
    size = 0x20 + len(body)
    header = bytearray(struct.pack("<4sHHIIB", b"APCB", 0x20, 0x20, size, 0x1234, 0) + b"\0" * 15)
    blob = bytearray(header + body)
    blob[16] = -sum(blob) & 0xFF   # checksum byte: all bytes sum to zero
    return bytes(blob)
