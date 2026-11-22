"""Builds a small, wholly synthetic AMI/AMD-style SPI image for profiler tests.

Every byte is generated here: an AMD EFS with a PSP and a BIOS directory whose
entries cover each inventory outcome (parsed header, key, parse failure, erased,
unnamed type, out of bounds, unresolved address mode, packed headers, no
location), an AMI NVAR
NVRAM volume (with an update chain and a nested StdDefaults store), and a
firmware volume holding an LZMA-compressed "Setup" driver (HII strings + IFR)
and an "AMITSE" module with a top-level page table. No vendor code or data.
"""
import lzma
import struct
import uuid

IMAGE_SIZE = 0x40000
FFS2_GUID = "8c8ce578-8a3d-4f1c-9935-896185c32dd3"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
FORMSET_GUID = "11111111-2222-4333-8444-555555555555"
VARSTORE_GUID = "66666666-7777-4888-9999-aaaaaaaaaaaa"
OTHER_GUID = "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff"
SETUP_FILE_GUID = "01010101-0202-4303-8404-050505050505"
TSE_FILE_GUID = "06060606-0707-4808-8909-0a0a0a0a0a0a"
NVRAM_FILE_GUID = "0b0b0b0b-0c0c-4d0d-8e0e-0f0f0f0f0f0f"
VARSTORE_SIZE = 8
STRINGS = ["Synthetic Setup", "Main", "Mode", "Choose a mode", "Off", "On", "Level",
           "Shown when Mode is On", "Feature", "Child page", "Child", "Info", "Value"]
SID = {text: index + 1 for index, text in enumerate(STRINGS)}


def g(text):
    return uuid.UUID(text).bytes_le


def op(code, payload=b"", scope=False):
    length = 2 + len(payload)
    assert length < 0x80
    return bytes([code, length | (0x80 if scope else 0)]) + payload


END = op(0x29)


def string_package():
    blocks = b"".join(b"\x14" + text.encode("utf-16-le") + b"\0\0" for text in STRINGS) + b"\0"
    header = struct.pack("<II", 0x34, 0x34) + b"\0" * 32 + struct.pack("<H", 0) + b"en-US\0"
    body = header + blocks
    return struct.pack("<I", (len(body) + 4) | 0x04 << 24) + body


def question(prompt, help_, qid, offset, flags=0):
    return struct.pack("<HHHHHB", SID[prompt], SID[help_], qid, 1, offset, flags)


def form_package(child_form_id):
    ifr = b"".join([
        op(0x0E, g(FORMSET_GUID) + struct.pack("<HHB", SID["Synthetic Setup"], 0, 1) + g(OTHER_GUID), True),
        op(0x5C, struct.pack("<HH", SID["Main"], 0)),
        op(0x24, g(VARSTORE_GUID) + struct.pack("<HH", 1, VARSTORE_SIZE) + b"Setup\0"),
        op(0x01, struct.pack("<HH", 1, SID["Main"]), True),
        op(0x02, struct.pack("<HHB", SID["Main"], 0, 0)),
        # Mode: one_of at offset 0, default On (1).
        op(0x05, question("Mode", "Choose a mode", 0x10, 0) + bytes([0x00, 0, 1, 1]), True),
        op(0x09, struct.pack("<HBB", SID["Off"], 0x00, 0) + b"\x00"),
        op(0x09, struct.pack("<HBB", SID["On"], 0x10, 0) + b"\x01"),
        END,
        # Level: numeric u16 at offset 2, only shown when Mode == 1. AMD-style scoped eq_id_val.
        op(0x0A, b"", True),
        op(0x12, struct.pack("<HH", 0x10, 1), True), op(0x17), END,
        op(0x07, question("Level", "Shown when Mode is On", 0x11, 2) + bytes([0x01])
           + struct.pack("<HHH", 10, 100, 10), True),
        op(0x5B, struct.pack("<HBH", 0, 1, 40)),
        END,
        END,
        # Feature: checkbox at offset 4, default on via flags.
        op(0x06, question("Feature", "Info", 0x12, 4) + bytes([0x01])),
        op(0x0F, question("Child page", "Info", 0x13, 0xFFFF) + struct.pack("<H", child_form_id)),
        END,
        op(0x01, struct.pack("<HH", 2, SID["Child"]), True),
        op(0x03, struct.pack("<HHH", SID["Info"], 0, SID["Value"])),
        END,
        op(0x01, struct.pack("<HH", 3, SID["Child page"]), True),
        END,
        END,
    ])
    return struct.pack("<I", (len(ifr) + 4) | 0x02 << 24) + ifr


def section(kind, body):
    return struct.pack("<I", (len(body) + 4) | kind << 24) + body


def pad4(data):
    return data + b"\0" * (-len(data) % 4)


def ffs_file(name_guid, ftype, sections):
    body = b"".join(pad4(s) for s in sections)
    size = 24 + len(body)
    header = g(name_guid) + b"\0\0" + bytes([ftype, 0]) + size.to_bytes(3, "little") + b"\xf8"
    return header + body


def lzma_section(inner):
    data = bytearray(lzma.compress(inner, format=lzma.FORMAT_ALONE))
    data[5:13] = struct.pack("<Q", len(inner))  # EDK2 LzmaCompress records the real size
    data = bytes(data)
    return section(0x02, g(LZMA_GUID) + struct.pack("<HH", 24, 0x01) + data)


def volume(files, size):
    header = bytearray(b"\0" * 16 + g(FFS2_GUID) + struct.pack("<Q", size) + b"_FVH"
                       + struct.pack("<IHHHBB", 0x0004FEFF, 0x48, 0, 0, 0, 2)
                       + struct.pack("<IIII", size // 0x1000, 0x1000, 0, 0))
    checksum = (-sum(struct.unpack("<36H", bytes(header)))) & 0xFFFF
    header[0x32:0x34] = struct.pack("<H", checksum)
    body = bytearray(header)
    for f in files:
        body += f + b"\xff" * (-len(f) % 8)
    assert len(body) <= size
    return bytes(body) + b"\xff" * (size - len(body))


def nvar(attrs, name=None, guid_index=0, data=b"", next_offset=0xFFFFFF):
    body = b""
    if name is not None:
        body = bytes([guid_index]) + name.encode("ascii") + b"\0"
    body += data
    return b"NVAR" + struct.pack("<H", 10 + len(body)) + next_offset.to_bytes(3, "little") \
        + bytes([attrs]) + body


def nvram_volume(size):
    defaults = bytes([1, 0]) + struct.pack("<H", 40) + bytes([1, 0, 0, 0])
    stale = bytes([0, 0]) + struct.pack("<H", 90) + bytes([0, 0, 0, 0])
    first = nvar(0x83, "Setup", 0, stale)
    # First entry chains to its DATA_ONLY update, which holds the current value.
    first = first[:6] + (len(first) + len(nvar(0x83, "Secret", 1, b"keep-out"))).to_bytes(3, "little") + first[9:]
    nested = nvar(0x83, "Setup", 7, defaults)
    store = (first + nvar(0x83, "Secret", 1, b"keep-out") + nvar(0x88, data=defaults)
             + nvar(0x83, "StdDefaults", 1, nested))
    # As on the board image, the store is the body of one raw FFS file filling the
    # volume, and the guid table grows down from the volume's end.
    body = bytearray(store + b"\xff" * (size - 0x48 - 24 - len(store)))
    body[-16:] = g(VARSTORE_GUID)        # guid index 0
    body[-32:-16] = g(OTHER_GUID)        # guid index 1
    return volume([ffs_raw(NVRAM_FILE_GUID, bytes(body))], size)


def ffs_raw(name_guid, body):
    size = 24 + len(body)
    return g(name_guid) + b"\0\0" + bytes([0x01, 0]) + size.to_bytes(3, "little") + b"\xf8" + body


def build_image(modified=False):
    """Stock image, or a 'modified' one whose ref and top tab point elsewhere (like a menu mod)."""
    image = bytearray(b"\xff" * IMAGE_SIZE)
    image[0:0x4000] = nvram_volume(0x4000)
    setup_pe = b"MZ" + b"\0" * 30 + string_package() + form_package(3 if modified else 2)
    setup = ffs_file(SETUP_FILE_GUID, 0x07, [lzma_section(
        pad4(section(0x10, setup_pe)) + section(0x15, "Setup".encode("utf-16-le") + b"\0\0"))])
    tabs = b"".join(g(FORMSET_GUID) + struct.pack("<H", fid) + b"\0" * 14
                    for fid in (1, 3 if modified else 2, 1))
    tse = ffs_file(TSE_FILE_GUID, 0x07, [section(0x10, b"MZ" + b"\0" * 14 + tabs),
                                         section(0x15, "AMITSE".encode("utf-16-le") + b"\0\0")])
    image[0x4000:0xC000] = volume([setup, tse], 0x8000)
    efs = struct.pack("<I", 0x55AA55AA) + b"\0" * 0x10 + struct.pack("<IIIII", 0x21000, 0, 0, 0x23000, 0)
    image[0x20000:0x20000 + len(efs)] = efs
    image[0x21000:0x21000 + 16 + 16 * len(PSP_ENTRIES)] = b"$PSP" + struct.pack("<III", 0, len(PSP_ENTRIES), 0) \
        + b"".join(struct.pack("<BBHIQ", t, 0, 0, size, loc) for t, size, loc in PSP_ENTRIES)
    image[0x22000:0x22200] = psp_header(signed=1)
    image[0x22200:0x22240] = b"\x01" * 0x40                # public key: no header expected
    image[0x22300:0x22400] = psp_header(signed=0xDEADBEEF)  # does not fit the header layout
    image[0x22800:0x22C00] = psp_header(signed=1) * 2
    image[0x23000:0x23040] = b"$BHD" + struct.pack("<III", 0, 2, 0) \
        + struct.pack("<BBHIQQ", 0x61, 0, 0, 0, 0, 0x1000) + struct.pack("<BBHIQQ", 0x60, 0, 0, 0x40, 0x23100, 0)
    image[0x23100:0x23140] = b"APCB" + b"\0" * 0x3C
    return bytes(image)


# (type, size, location) of the synthetic PSP directory entries.
PSP_ENTRIES = (
    (0x08, 0x200, 0xFF022000),           # header, physical address masked to the image
    (0x09, 0x40, 0x22200),               # public key
    (0x01, 0x100, 0x22300),              # header that fails to parse -> UNKNOWN
    (0x77, 0x100, 0x22400),              # type with no source name, erased flash
    (0x02, 0x1000, 0x3F800),             # runs past the image end
    (0x13, 0x100, 2 << 62 | 0x100),      # relative-to-directory address: not resolved
    (0x44, 0x400, 0x22800),              # two headers packed back to back in one entry
)
HEADER_KEY_ID = bytes(range(0x10, 0x20))


def psp_header(signed):
    header = bytearray(0x200)
    header[0x10:0x14] = b"$PS1"
    struct.pack_into("<IIII", header, 0x14, 0x100, 0, 0, 0)
    struct.pack_into("<II", header, 0x30, signed, 0)
    header[0x38:0x48] = HEADER_KEY_ID
    header[0x60:0x64] = bytes([0x00, 0x06, 0x58, 0x00])  # reads as 0.58.6.0
    struct.pack_into("<I", header, 0x6C, 0x200)
    return bytes(header[:0x100] if signed != 1 else header)
