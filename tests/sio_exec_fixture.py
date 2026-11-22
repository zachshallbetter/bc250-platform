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
