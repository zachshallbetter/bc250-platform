"""Wholly synthetic executables and a flash image for tests/test_sio_init.py.

Every instruction and table here was written for these tests; none is copied
from vendor firmware. The code only has to exercise the static decoder: it is
never executed, and the register numbers and values are arbitrary test data,
not settings for any board.
"""
import lzma
import struct
import uuid

FFS2_GUID = "8c8ce578-8a3d-4f1c-9935-896185c32dd3"
LZMA_GUID = "ee4e5898-3914-4259-9d6e-dc7bd79403cf"
PEI_GUID = "1a1a1a1a-2b2b-4c3c-8d4d-5e5e5e5e5e5e"
FAN_GUID = "2b2b2b2b-3c3c-4d4d-8e5e-6f6f6f6f6f6f"
DXE_GUID = "3c3c3c3c-4d4d-4e5e-8f6f-707070707070"
TE_BASE = 0x00F00000
PE_BASE = 0x00010000
TEXT_RVA, DATA_RVA = 0x200, 0x600
HWM = 0x0A20

# Super I/O init table entries: (port, and-mask, or-mask). An and-mask of 0 writes or-mask.
INIT_TABLE = [(0x2E, 0, 0x87), (0x2E, 0, 0x87), (0x2E, 0, 0x07), (0x2F, 0, 0x0B),
              (0x2E, 0, 0x60), (0x2F, 0, HWM >> 8), (0x2E, 0, 0x61), (0x2F, 0, HWM & 0xFF),
              (0x2E, 0, 0x30), (0x2F, 0, 0x01), (0x2E, 0, 0x2A), (0x2F, 0xF0, 0x03),
              (0x2E, 0, 0xAA)]
FAN_PRESETS_A = [[30, 40, 50, 60, 70, 10, 20, 30, 40, 0, 0], [35, 45, 55, 65, 75, 15, 25, 35, 45, 0, 0],
                 [40, 50, 60, 70, 80, 20, 30, 40, 50, 0, 0], [0, 0, 0, 0, 0, 99, 99, 99, 99, 0, 0]]
FAN_PRESETS_B = [[31, 41, 51, 61, 71, 11, 21, 31, 41, 0, 0], [36, 46, 56, 66, 76, 16, 26, 36, 46, 0, 0],
                 [41, 51, 61, 71, 81, 21, 31, 41, 51, 0, 0], [0, 0, 0, 0, 0, 98, 98, 98, 98, 0, 0]]
SETUP_SELECTOR, SETUP_MODE = 0x04, 0x20
MMIO_ADDR = 0xE00A3048  # ECAM bus 0, device 0x14, function 3, register 0x48 (synthetic store)
CURVE_STRIDE = 0x10     # synthetic curve writer: EC page 0x0B, index fan * 0x10 + k


def ec_write_helper():
    """cdecl ec_write(page, index, value) through the window at HWM."""
    code = b"\xba" + d32(HWM) + b"\xb0\xff\xee"     # mov edx, base; mov al, 0xff; out
    code += b"\x8a\x44\x24\x04\xee"                # mov al, [esp+4] (page); out
    code += b"\x42\x8a\x44\x24\x08\xee"            # inc edx; mov al, [esp+8] (index); out
    code += b"\x42\x8a\x44\x24\x0c\xee"            # inc edx; mov al, [esp+12] (value); out
    code += b"\xba" + d32(HWM) + b"\xb0\xff\xee\xc3"  # close the access; ret
    return code


def g(text):
    return uuid.UUID(text).bytes_le


def te_image(text, data, entry_rva=TEXT_RVA):
    """IA-32 TE image: header, .text and .data sections laid out at fixed RVAs."""
    assert len(text) <= DATA_RVA - TEXT_RVA
    headers = 40 + 2 * 40
    delta = TEXT_RVA - headers           # TE file offset = RVA - delta
    stripped = delta + 40
    hdr = struct.pack("<HHBBHIIQ", 0x5A56, 0x14C, 2, 0x0B, stripped, entry_rva, TEXT_RVA, TE_BASE)
    hdr += b"\0" * 16                    # relocation and debug data directories
    secs = b""
    for name, rva, body, chars in ((b".text", TEXT_RVA, text, 0x60000020), (b".data", DATA_RVA, data, 0xC0000040)):
        secs += name.ljust(8, b"\0") + struct.pack("<IIIIIIHHI", len(body), rva, len(body), rva, 0, 0, 0, 0, chars)
    out = bytearray(hdr + secs)
    out += b"\xcc" * (TEXT_RVA - delta - len(out)) + text
    out += b"\0" * (DATA_RVA - delta - len(out)) + data
    return bytes(out)


def pe64_image(text, data, entry_rva=TEXT_RVA):
    """x64 PE32+ image with .text and .data at file offsets equal to their RVAs."""
    pe = 0x40
    opt = bytearray(0xF0)
    struct.pack_into("<HBBIIIII", opt, 0, 0x20B, 0, 0, len(text), len(data), 0, entry_rva, TEXT_RVA)
    struct.pack_into("<QII", opt, 24, PE_BASE, 0x20, 0x20)
    struct.pack_into("<I", opt, 56, DATA_RVA + len(data))
    struct.pack_into("<I", opt, 60, TEXT_RVA)
    struct.pack_into("<H", opt, 68, 0x0B)
    hdr = bytearray(b"MZ" + b"\0" * 0x3A + struct.pack("<I", pe))
    hdr += b"PE\0\0" + struct.pack("<HHIIIHH", 0x8664, 2, 0, 0, 0, len(opt), 0x22) + opt
    for name, rva, body, chars in ((b".text", TEXT_RVA, text, 0x60000020), (b".data", DATA_RVA, data, 0xC0000040)):
        hdr += name.ljust(8, b"\0") + struct.pack("<IIIIIIHHI", len(body), rva, len(body), rva, 0, 0, 0, 0, chars)
    out = hdr + b"\0" * (TEXT_RVA - len(hdr)) + text
    out += b"\0" * (DATA_RVA - len(out)) + data
    return bytes(out)


def d32(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


def rel32(at, target, length=5):
    return struct.pack("<i", target - (at + length))


def init_table_bytes():
    return b"".join(struct.pack("<HBB", *e) for e in INIT_TABLE)


def pei_module():
    """IA-32 PEIM: walks an init table and calls an EC write helper with immediates."""
    table_va = TE_BASE + DATA_RVA
    t = TE_BASE + TEXT_RVA
    code = bytearray()
    # entry: walk the init table
    code += b"\xb9" + d32(table_va + 3)             # mov ecx, table+3
    code += bytes([0x6A, len(INIT_TABLE), 0x5E])    # push N; pop esi
    loop = len(code)
    code += b"\x0f\xb7\x51\xfd"                     # movzx edx, word [ecx-3]
    code += b"\x8a\x01"                             # mov al, [ecx]
    code += b"\xee"                                 # out dx, al
    code += b"\x83\xc1\x04"                         # add ecx, 4
    code += b"\x4e"                                 # dec esi
    code += bytes([0x75, (loop - (len(code) + 2)) & 0xFF])  # jne loop
    # ec_write(page=0x0B, index=0x10, value=0x55) through the helper
    code += b"\x6a\x55\x6a\x10\x6a\x0b"             # push value; push index; push page
    call_at = len(code)
    code += b"\xe8" + b"\0\0\0\0"                   # call helper (patched below)
    code += b"\x83\xc4\x0c"                         # add esp, 12
    # direct configuration writes: LDN 8, register 0xF5 = 0x40
    code += b"\xba" + d32(0x2E) + b"\xb0\x87\xee\xee" + b"\xb0\x07\xee"
    code += b"\xba" + d32(0x2F) + b"\xb0\x08\xee"
    code += b"\xba" + d32(0x2E) + b"\xb0\xf5\xee"
    code += b"\xba" + d32(0x2F) + b"\xb0\x40\xee"
    code += b"\xba" + d32(0x2E) + b"\xb0\xaa\xee"
    code += b"\xb0\x05\xa2" + d32(MMIO_ADDR)          # mov al, 5; mov [MMIO_ADDR], al
    code += b"\xc3"
    helper = len(code)
    code += b"\xba" + d32(HWM) + b"\xb0\xff\xee"    # mov edx, base; mov al, 0xff; out
    code += b"\x8a\x44\x24\x04\xee"                 # mov al, [esp+4] (page); out
    code += b"\x42\x8a\x44\x24\x08\xee"             # inc edx; mov al, [esp+8] (index); out
    code += b"\x42\x8a\x44\x24\x0c\xee"             # inc edx; mov al, [esp+12] (value); out
    code += b"\xba" + d32(HWM) + b"\xb0\xff\xee"    # close the access
    code += b"\xc3"
    code[call_at + 1:call_at + 5] = rel32(t + call_at, t + helper)
    return te_image(bytes(code), init_table_bytes())


def fan_module():
    """IA-32 PEIM with a fan channel table passed to a loop that strides 0x21 bytes."""
    t, data_va = TE_BASE + TEXT_RVA, TE_BASE + DATA_RVA
    stride, count = 0x21, 2
    presets_a = data_va + stride * count
    presets_b = presets_a + 44
    data = fan_table_bytes(stride, count, presets_a, presets_b, 4)
    data += bytes(sum(FAN_PRESETS_A, [])) + bytes(sum(FAN_PRESETS_B, []))
    code, calls = bytearray(), []        # calls: (offset of the e8, target label)

    def call(label):
        calls.append((len(code), label))
        code.extend(b"\xe8\0\0\0\0")

    code += bytes([0x6A, count])                    # push count
    code += b"\x8d\x45\xc0"                         # lea eax, [ebp-0x40] (setup buffer)
    code += b"\x68" + d32(data_va)                  # push table
    code += b"\x50"                                 # push eax
    call("loop")
    code += b"\x83\xc4\x0c\xc3"
    labels = {"loop": len(code)}
    code += b"\x8b\x74\x24\x08"                     # mov esi, [esp+8]
    code += b"\x83\xc6\x0f"                         # add esi, 0x0f
    code += b"\x83\xc6\x21"                         # add esi, 0x21 (stride)
    call("writer")
    code += b"\xc3"
    # Curve writer: channel number in al, curve address in ecx.
    labels["writer"] = len(code)
    code += b"\x88\xc3\x89\xce"                     # mov bl, al; mov esi, ecx
    code += b"\x0f\xb6\xfb\xc1\xe7\x04"             # movzx edi, bl; shl edi, 4
    for k in range(5):                              # temperature points
        code += bytes([0x0F, 0xB6, 0x46, k, 0x50, 0x8D, 0x47, k, 0x50, 0x6A, 0x0B])
        call("helper")
        code += b"\x83\xc4\x0c"
    for j in range(4):                              # duty points, percent -> 0..255
        code += bytes([0x0F, 0xB6, 0x46, 5 + j]) + b"\x69\xc0\xff\0\0\0\x99\x6a\x64\x59\xf7\xf9"
        code += bytes([0x50, 0x8D, 0x47, 8 + j, 0x50, 0x6A, 0x0B])
        call("helper")
        code += b"\x83\xc4\x0c"
    code += b"\x80\xfb\x02\x73\x0e"                 # cmp bl, 2; jae skip (channels 0 and 1 only)
    code += b"\x6a\x5a\x6a\x40\x6a\x0a"             # ec_write(0x0A, 0x40, 0x5A)
    call("helper")
    code += b"\x83\xc4\x0c\xc3"                     # skip: ret
    labels["helper"] = len(code)
    code += ec_write_helper()
    for at, label in calls:
        code[at + 1:at + 5] = rel32(t + at, t + labels[label])
    return te_image(bytes(code), bytes(data))


def fan_table_bytes(stride, count, preset_a, preset_b, pointer_size):
    """Channel entries {pad[3], PTR a, PTR b, u16 selector, u16 mode, u8 fan} plus the presets."""
    fmt = "<II" if pointer_size == 4 else "<QQ"
    data = bytearray()
    for fan in range(count):
        entry = bytearray(stride)
        struct.pack_into(fmt, entry, 3, preset_a, preset_b)
        struct.pack_into("<HHB", entry, 3 + 2 * pointer_size, SETUP_SELECTOR, SETUP_MODE, fan)
        data += entry
    return data


def dxe_module():
    """x64 driver: an EC write helper taking page/index/value in cl/dl/r8b, and a fan
    table whose count and address the code stores into adjacent globals."""
    t = PE_BASE + TEXT_RVA
    count_rva, table_rva, stride, count = DATA_RVA, DATA_RVA + 0x10, 0x31, 2
    presets_rva = table_rva + stride * count
    data = bytearray(0x10) + fan_table_bytes(stride, count, presets_rva, presets_rva + 44, 8)
    data += bytes(sum(FAN_PRESETS_A, [])) + bytes(sum(FAN_PRESETS_B, []))
    code = bytearray()
    code += b"\x4c\x8d\x1d" + struct.pack("<i", table_rva - (TEXT_RVA + 7))        # lea r11, [rip+table]
    code += b"\xc6\x05" + struct.pack("<i", count_rva - (TEXT_RVA + 14)) + bytes([count])  # mov byte [rip+count], N
    code += b"\x4c\x89\x1d" + struct.pack("<i", count_rva + 1 - (TEXT_RVA + 21))   # mov [rip+count+1], r11
    code += b"\x48\x83\xc3\x31"                       # add rbx, 0x31 (stride)
    code += b"\xb1\x0c\xb2\x22\x41\xb0\x5a"         # mov cl, 0x0c; mov dl, 0x22; mov r8b, 0x5a
    call_at = len(code)
    code += b"\xe8\0\0\0\0\xc3"
    helper = len(code)
    code += b"\x41\x88\xca\x41\x88\xd1"             # mov r10b, cl; mov r9b, dl
    code += b"\xba" + d32(HWM) + b"\xb0\xff\xee"    # mov edx, base; mov al, 0xff; out
    code += b"\x44\x88\xd0\xee"                     # mov al, r10b; out
    code += b"\xff\xc2\x44\x88\xc8\xee"             # inc edx; mov al, r9b; out
    code += b"\xff\xc2\x44\x88\xc0\xee"             # inc edx; mov al, r8b; out
    code += b"\xc3"
    code[call_at + 1:call_at + 5] = rel32(t + call_at, t + helper)
    return pe64_image(bytes(code), bytes(data))


def section(kind, body):
    return struct.pack("<I", (len(body) + 4) | kind << 24) + body


def ffs_file(name_guid, ftype, sections):
    body = b"".join(s + b"\0" * (-len(s) % 4) for s in sections)
    size = 24 + len(body)
    return g(name_guid) + b"\0\0" + bytes([ftype, 0]) + size.to_bytes(3, "little") + b"\xf8" + body


def volume(files, size):
    header = bytearray(b"\0" * 16 + g(FFS2_GUID) + struct.pack("<Q", size) + b"_FVH"
                       + struct.pack("<IHHHBB", 0x0004FEFF, 0x48, 0, 0, 0, 2)
                       + struct.pack("<IIII", size // 0x1000, 0x1000, 0, 0))
    header[0x32:0x34] = struct.pack("<H", (-sum(struct.unpack("<36H", bytes(header)))) & 0xFFFF)
    body = bytearray(header)
    for f in files:
        body += f + b"\xff" * (-len(f) % 8)
    return bytes(body) + b"\xff" * (size - len(body))


def ui(name):
    return section(0x15, name.encode("utf-16-le") + b"\0\0")


def lzma_section(inner):
    """GUID-defined LZMA section, laid out as EDK2 LzmaCompress writes it."""
    data = bytearray(lzma.compress(inner, format=lzma.FORMAT_ALONE))
    data[5:13] = struct.pack("<Q", len(inner))
    return section(0x02, g(LZMA_GUID) + struct.pack("<HH", 24, 0x01) + bytes(data))


def build_image():
    """64 KiB image: one volume holding the PEIM (TE, stored plain) and the driver
    (PE32+, stored in an LZMA section like the board image's DXE modules)."""
    dxe_sections = section(0x10, dxe_module())
    dxe_sections += b"\0" * (-len(dxe_sections) % 4) + ui("FanTuningDxe")
    files = [ffs_file(PEI_GUID, 0x06, [section(0x12, pei_module()), ui("NCT6686DPeiInit")]),
             ffs_file(DXE_GUID, 0x07, [lzma_section(dxe_sections)])]
    image = bytearray(b"\xff" * 0x10000)
    image[0x1000:0x9000] = volume(files, 0x8000)
    return bytes(image)
