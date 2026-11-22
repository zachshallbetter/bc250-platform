"""Wholly synthetic IA-32 PEIMs for tests/test_sio_exec.py.

Every instruction here was written for these tests; none is copied from vendor
firmware. Register numbers and values are arbitrary test data, not settings for
any board. The TE container comes from tests/sio_fixture.py.
"""
import struct

import sio_fixture as fx

TABLE_VA = fx.TE_BASE + fx.DATA_RVA
DATA_VA = fx.TE_BASE + fx.DATA_RVA
TEXT_VA = fx.TE_BASE + fx.TEXT_RVA

# Port helpers: mov dx, imm16; mov al, imm8; out dx, al; in al, dx.
MOV_DX_2E = b"\x66\xba\x2e\x00"
OUT = b"\xee"
IN = b"\xec"
INC_DX, DEC_DX = b"\x66\x42", b"\x66\x4a"
RET0 = b"\x31\xc0\xc3"                     # xor eax, eax; ret


def mov_al(v):
    return bytes([0xB0, v])


def sio_write(reg, value):
    return mov_al(reg) + OUT + INC_DX + mov_al(value) + OUT + DEC_DX


def sio_read(reg):
    return mov_al(reg) + OUT + INC_DX + IN + DEC_DX


def module(code, data=b"\0" * 16):
    return fx.te_image(bytes(code), data)


def walker_module(table=None):
    """Walk {u16 port, u8 and, u8 or} entries: write `or` if `and` is 0, else read-modify-write."""
    table = fx.INIT_TABLE if table is None else table
    data = b"".join(struct.pack("<HBB", *e) for e in table)
    code = bytearray()
    code += b"\xbe" + struct.pack("<I", TABLE_VA)        # mov esi, table
    code += b"\xb9" + struct.pack("<I", len(table))      # mov ecx, count
    loop = len(code)
    code += b"\x0f\xb7\x16"                              # movzx edx, word [esi]
    code += b"\x8a\x5e\x02\x8a\x7e\x03"                  # mov bl, [esi+2]; mov bh, [esi+3]
    code += b"\x84\xdb\x74\x08"                          # test bl, bl; jz direct
    code += b"\xec\x20\xd8\x08\xf8\xee"                  # in al, dx; and al, bl; or al, bh; out dx, al
    code += b"\xeb\x03"                                  # jmp next
    code += b"\x88\xf8\xee"                              # direct: mov al, bh; out dx, al
    code += b"\x83\xc6\x04\x49"                          # next: add esi, 4; dec ecx
    code += bytes([0x75, (loop - (len(code) + 2)) & 0xFF])  # jnz loop
    code += RET0
    return module(code, data)


def config_module():
    """Unlock, program LDN 0x0B, read the chip ID and a written register back, lock, return 0."""
    code = MOV_DX_2E + mov_al(0x87) + OUT + OUT
    code += sio_write(0x07, 0x0B) + sio_write(0x60, 0x0A) + sio_write(0x61, 0x20) + sio_write(0x30, 0x01)
    code += sio_read(0x20) + sio_read(0x30)
    code += mov_al(0xAA) + OUT + RET0
    return module(code)


# Expected Super I/O port sequence of config_module() with read_default 0.
CONFIG_PORTS = ([["out", 0x2E, 0x87]] * 2
                + [x for r, v in ((0x07, 0x0B), (0x60, 0x0A), (0x61, 0x20), (0x30, 0x01))
                   for x in (["out", 0x2E, r], ["out", 0x2F, v])]
                + [["out", 0x2E, 0x20], ["in", 0x2F, 0xD4], ["out", 0x2E, 0x30], ["in", 0x2F, 0x01],
                   ["out", 0x2E, 0xAA]])


def unexpected_port_module():
    """Unlock the Super I/O, then write a POST code to port 0x80, which the model does not provide."""
    return module(MOV_DX_2E + mov_al(0x87) + OUT + OUT + b"\xe6\x80" + RET0)


def service_module(index=2):
    """Call PEI service `index` (2 = LocatePpi) through EFI_PEI_SERVICES ** at [esp+8]."""
    code = b"\x8b\x44\x24\x08\x8b\x00"                   # mov eax, [esp+8]; mov eax, [eax]
    code += bytes([0xFF, 0x50, 24 + 4 * index])           # call [eax + 24 + 4*index]
    return module(code + RET0)


def unmapped_read_module():
    return module(b"\xa1\x10\x00\x00\x00" + RET0)        # mov eax, [0x10]


def code_write_module():
    return module(b"\xa3" + struct.pack("<I", TEXT_VA) + RET0)   # mov [text], eax


def data_write_module():
    return module(b"\xa3" + struct.pack("<I", DATA_VA) + RET0)   # mov [data], eax


def rdmsr_module():
    return module(b"\xb9\x1b\x00\x00\x00\x0f\x32" + RET0)   # mov ecx, 0x1b; rdmsr


def spin_module(prefix=b""):
    return module(bytes(prefix) + b"\xeb\xfe")               # jmp $


def mmio_module(offset, write=False):
    """One dword access to the modeled FCH LPC bridge page at `offset`."""
    addr = 0xE00A3000 + offset
    code = (b"\xa3" if write else b"\xa1") + struct.pack("<I", addr)
    return module(code + RET0)


# ------------------------------------------------------------------ VIRT-012: notify + variable service
SMBUS2_GUID = "9ca93627-b65b-4324-a202-c0b461764543"   # EFI_PEI_SMBUS2_PPI (EDK2 MdePkg)
VARIABLE_PPI_GUID = "2ab86ef5-ecb5-4134-b556-3854ca1fe1b4"  # EFI_PEI_READ_ONLY_VARIABLE2_PPI (PI spec)
SETUP_GUID = "ec87d643-eba4-4bb5-a1e5-3f3e36b20da9"
SELECTOR = 19          # byte the synthetic callback copies to EC page 0x0B index 0x05
SYN_SIZE = 32


def _guid(text):
    import uuid
    return uuid.UUID(text).bytes_le


def synthetic_setup(selector=2, name="Setup", variant="synthetic"):
    """A 32-byte synthetic Setup variable in the shape tools/sio_exec.py setup_fixture() returns."""
    import hashlib
    data = bytearray(SYN_SIZE)
    data[SELECTOR] = selector
    return {"fixture_version": "synthetic-test", "variant": variant, "name": name, "guid": SETUP_GUID,
            "attributes": 7, "size": SYN_SIZE, "data_hex": data.hex(),
            "sha256": hashlib.sha256(bytes(data)).hexdigest(), "export_sha256": "0" * 64, "changes": []}


def notify_variable_module(size=SYN_SIZE, name="Setup"):
    """Entry registers a notify on the SMBus2 PPI. The callback locates ReadOnlyVariable2, reads the
    variable `name` into .data, programs LDN 0x0B to base 0x0A20 and writes Setup[19] to EC 0B:05."""
    d = DATA_VA
    desc, notify_guid, vguid, sguid, vname, ppi_slot, size_slot, buf = (d, d + 0x10, d + 0x20, d + 0x30, d + 0x40,
                                                                    d + 0x50, d + 0x54, d + 0x60)
    p32 = lambda v: struct.pack("<I", v)
    text = bytearray()
    # entry(FileHandle, PeiServices**): NotifyPpi(PeiServices, &desc)
    text += b"\x8b\x44\x24\x08" + b"\x68" + p32(desc) + b"\x50" + b"\x8b\x00" + b"\xff\x50\x24"
    text += b"\x83\xc4\x08\xc3"
    callback = TEXT_VA + len(text)
    # callback(PeiServices**, NotifyDescriptor*, Ppi*)
    text += b"\x8b\x5c\x24\x04"                                   # mov ebx, [esp+4]
    text += b"\x68" + p32(ppi_slot) + b"\x6a\x00\x6a\x00" + b"\x68" + p32(vguid) + b"\x53"
    text += b"\x8b\x03\xff\x50\x20\x83\xc4\x14"                   # LocatePpi; add esp, 20
    text += b"\xc7\x05" + p32(size_slot) + p32(size)              # mov dword [size], size
    text += b"\xa1" + p32(ppi_slot)                               # mov eax, [ppi]
    text += b"\x68" + p32(buf) + b"\x68" + p32(size_slot) + b"\x6a\x00"
    text += b"\x68" + p32(sguid) + b"\x68" + p32(vname) + b"\x50"
    text += b"\xff\x10\x83\xc4\x18"                               # call [eax] (GetVariable); add esp, 24
    text += b"\x0f\xb6\x0d" + p32(buf + SELECTOR)                 # movzx ecx, byte [buf+19]
    text += MOV_DX_2E + mov_al(0x87) + OUT + OUT
    text += sio_write(0x07, 0x0B) + sio_write(0x60, 0x0A) + sio_write(0x61, 0x20) + sio_write(0x30, 0x01)
    text += mov_al(0xAA) + OUT
    text += b"\x66\xba\x20\x0a" + mov_al(0x0B) + OUT + INC_DX + mov_al(0x05) + OUT + INC_DX
    text += b"\x88\xc8" + OUT                                     # mov al, cl; out
    text += b"\x66\xba\x20\x0a" + mov_al(0xFF) + OUT + RET0
    data = bytearray(0x60 + SYN_SIZE)
    data[0:12] = struct.pack("<III", 0x80000020, notify_guid, callback)
    data[0x10:0x20] = _guid(SMBUS2_GUID)
    data[0x20:0x30] = _guid(VARIABLE_PPI_GUID)
    data[0x30:0x40] = _guid(SETUP_GUID)
    encoded = (name + "\0").encode("utf-16-le")
    data[0x40:0x40 + len(encoded)] = encoded
    return module(text, bytes(data))


def smbus_call_module():
    """Entry registers a notify on the SMBus2 PPI; the callback calls the PPI's Execute (slot 0)."""
    p32 = lambda v: struct.pack("<I", v)
    text = bytearray(b"\x8b\x44\x24\x08" + b"\x68" + p32(DATA_VA) + b"\x50" + b"\x8b\x00" + b"\xff\x50\x24")
    text += b"\x83\xc4\x08\xc3"
    callback = TEXT_VA + len(text)
    text += b"\x8b\x44\x24\x0c\xff\x10" + RET0              # mov eax, [esp+12] (Ppi); call [eax]
    data = bytearray(0x20)
    data[0:12] = struct.pack("<III", 0x80000020, DATA_VA + 0x10, callback)
    data[0x10:0x20] = _guid(SMBUS2_GUID)
    return module(text, bytes(data))
