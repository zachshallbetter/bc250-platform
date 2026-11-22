"""Sandboxed worker: run one IA-32 PEIM in Unicorn against a modeled Super I/O.

Started by tools/sio_exec.py inside the platform sandbox (macOS sandbox-exec with
network, file writes, fork and exec denied) with CPU, file-size and descriptor
rlimits; the parent enforces wall-clock and resident-memory limits. It reads one
JSON job on stdin and writes JSON lines on stdout: one ``event`` line per
intercepted access as it happens, then one ``result`` line. Events are flushed
as they occur so that a run the parent kills still leaves its trace.

Self-contained on purpose: it runs with ``python -I`` and imports only the
standard library and ``unicorn``.

Execution environment (versions in ENVIRONMENT, recorded in every trace):

- 32-bit flat protected mode. The PEIM is mapped at its linked address (TE image
  base + stripped size - 40) without relocation; writes are allowed only inside
  its non-executable sections.
- A 64 KiB stack, a read-only PEI services table whose every function pointer is
  a trap, and a return trap. Calling a service listed in SUPPORTED_SERVICES runs
  its stub; calling any other stops the run (``unsupported_service``).
- Port I/O: 0x2E/0x2F go to the NCT6686D configuration model. Any other port
  stops the run (``unexpected_io``).
- MMIO: only the registers in ECAM_MODEL are modeled; another offset inside a
  modeled page, or any access to unmapped memory, stops the run.
- Instructions that touch machine state the model does not provide (MSRs, CPUID,
  TSC, control/debug registers, descriptor tables, string I/O, software
  interrupts, far transfers, segment loads, HLT) stop the run
  (``unsupported_instruction``).

A stop is never reported as success: ``status`` is ``returned`` only when the
PEIM's entry point returns to the return trap.
"""
import base64
import hashlib
import json
import os
import struct
import sys

WORKER_VERSION = "0.1"
ENVIRONMENT = {
    "pei_services": "0.1",   # table layout, trap addresses, SUPPORTED_SERVICES
    "sio_model": "nct6686d-config-0.1",
    "ecam_model": "fch-lpc-d14f3-0.1",
    "cpu_environment": "ia32-flat-0.1",
}

STACK_BASE, STACK_SIZE = 0x00100000, 0x10000
TABLE_BASE = 0x00200000        # PEI services table, PPI structs, file handle (read-only)
TRAP_BASE = 0x00201000         # one 16-byte slot per service: RET; return trap: HLT
TRAP_SLOT = 16
PAGE = 0x1000

PEI_SERVICES_SIGNATURE = 0x5652455320494550  # "PEI SERV"
PEI_SERVICES_REVISION = (1 << 16) | 70       # stub value; the PEIM's use of it is traced, not assumed
PEI_SERVICES = (
    "InstallPpi", "ReInstallPpi", "LocatePpi", "NotifyPpi", "GetBootMode", "SetBootMode",
    "GetHobList", "CreateHob", "FfsFindNextVolume", "FfsFindNextFile", "FfsFindSectionData",
    "InstallPeiMemory", "AllocatePages", "AllocatePool", "CopyMem", "SetMem", "ReportStatusCode",
    "ResetSystem", "@CpuIo", "@PciCfg", "FfsFindFileByName", "FfsGetFileInfo", "FfsGetVolumeInfo",
    "RegisterForShadow", "FindSectionData3", "FfsGetFileInfo2", "ResetSystem2", "FreePages",
)
CPU_IO_PPI = ("Mem.Read", "Mem.Write", "Io.Read", "Io.Write",
              "IoRead8", "IoRead16", "IoRead32", "IoRead64", "IoWrite8", "IoWrite16", "IoWrite32", "IoWrite64",
              "MemRead8", "MemRead16", "MemRead32", "MemRead64",
              "MemWrite8", "MemWrite16", "MemWrite32", "MemWrite64")
PCI_CFG2_PPI = ("Read", "Write", "Modify")
SUPPORTED_SERVICES = ()  # none: NCT6686DPeiInit calls no PEI service on the path it takes

SIO_INDEX, SIO_DATA = 0x2E, 0x2F
SIO_KEY, SIO_EXIT = 0x87, 0xAA
# Chip ID registers 0x20/0x21 read 0xD440 for the NCT6686D in the Linux nct6683 driver
# (NCT6686D_ID); every other register reads the job's read_default (a model assumption).
SIO_ID = {0x20: 0xD4, 0x21: 0x40}

# PCIe ECAM pages modeled, keyed by page address: {offset: (register name, reset value)}.
# FCH LPC bridge, bus 0 device 0x14 function 3, under ECAM base 0xE0000000. Reset values
# are model assumptions (0), not datasheet values; reads report them as such.
ECAM_BASE = 0xE0000000
ECAM_MODEL = {
    ECAM_BASE + (0x14 << 15) + (3 << 12): {
        0x44: ("lpc_io_port_decode_enable", 0x00000000),
        0x48: ("lpc_io_mem_port_decode_enable", 0x00000000),
        0x64: ("lpc_wide_io_0_1", 0x00000000),
    },
}

PREFIXES = {0x66, 0x67, 0xF0, 0xF2, 0xF3, 0x2E, 0x36, 0x3E, 0x26, 0x64, 0x65}
DENY_ONE = {0x6C: "insb", 0x6D: "insd", 0x6E: "outsb", 0x6F: "outsd", 0x8E: "mov sreg",
            0x9A: "call far", 0xCA: "retf", 0xCB: "retf", 0xCC: "int3", 0xCD: "int", 0xCE: "into",
            0xCF: "iret", 0xEA: "jmp far", 0xF1: "int1", 0xF4: "hlt", 0x07: "pop es", 0x17: "pop ss",
            0x1F: "pop ds"}
DENY_TWO = {0x00: "sldt/ltr group", 0x01: "lgdt/lidt group", 0x05: "syscall", 0x06: "clts", 0x07: "sysret",
            0x08: "invd", 0x09: "wbinvd", 0x0B: "ud2", 0x20: "mov from cr", 0x21: "mov from dr",
            0x22: "mov to cr", 0x23: "mov to dr", 0x30: "wrmsr", 0x31: "rdtsc", 0x32: "rdmsr",
            0x33: "rdpmc", 0x34: "sysenter", 0x35: "sysexit", 0xA1: "pop fs", 0xA2: "cpuid",
            0xA9: "pop gs", 0xAA: "rsm", 0xB2: "lss", 0xB4: "lfs", 0xB5: "lgs"}


class Stop(Exception):
    pass


def emit(obj):
    sys.stdout.write(json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def load_te(payload):
    """IA-32 TE image: (load address of byte 0, entry VA, image base, sections, writable ranges)."""
    if payload[:2] != b"VZ" or len(payload) < 40:
        raise Stop("not a TE image")
    _, machine, nsec, _, stripped, entry, _, base = struct.unpack_from("<HHBBHIIQ", payload, 0)
    if machine != 0x14C:
        raise Stop(f"unsupported machine {machine:#x}")
    load = base + stripped - 40
    sections, writable = [], []
    for i in range(nsec):
        o = 40 + 40 * i
        name = payload[o:o + 8].rstrip(b"\0").decode("ascii", "replace")
        vsize, va, rsize, raw = struct.unpack_from("<IIII", payload, o + 8)
        flags = struct.unpack_from("<I", payload, o + 36)[0]
        rng = (base + va, base + va + max(vsize, rsize))
        sections.append({"name": name, "start": rng[0], "end": rng[1], "exec": bool(flags & 0x20000000)})
        if not flags & 0x20000000:
            writable.append(rng)
    return load, base + entry, base, sections, writable


class SioModel:
    """NCT6686D configuration interface at 0x2E/0x2F (index/data, 0x87 0x87 unlock, 0xAA lock)."""

    def __init__(self, read_default):
        self.read_default = read_default
        self.unlocked, self.keys, self.index, self.ldn = False, 0, None, None
        self.globals, self.ldns = {}, {}

    def write(self, port, value):
        note = {"locked": not self.unlocked}
        if port == SIO_INDEX:
            if not self.unlocked:
                self.keys = self.keys + 1 if value == SIO_KEY else 0
                if self.keys == 2:
                    self.unlocked, self.keys = True, 0
                note["phase"] = "key"
                return note
            if value == SIO_EXIT:
                self.unlocked, self.index = False, None
                note["phase"] = "exit"
                return note
            self.index = value
            note["phase"] = "index"
            return note
        note["phase"] = "data"
        if not self.unlocked or self.index is None:
            note["ignored"] = True
            return note
        note["register"] = self.index
        if self.index == 0x07:
            self.ldn = value
        if self.index < 0x30:
            self.globals[self.index] = value
        else:
            note["ldn"] = self.ldn
            self.ldns.setdefault(self.ldn, {})[self.index] = value
        return note

    def read(self, port):
        if port == SIO_INDEX:
            return (self.index if self.unlocked and self.index is not None else 0xFF), \
                {"phase": "index", "locked": not self.unlocked, "value_source": "model_index_latch"}
        if not self.unlocked or self.index is None:
            return 0xFF, {"phase": "data", "locked": True, "value_source": "model_floating_bus"}
        r = self.index
        note = {"phase": "data", "locked": False, "register": r}
        if r < 0x30:
            if r in self.globals:
                return self.globals[r], dict(note, value_source="model_written")
            if r in SIO_ID:
                return SIO_ID[r], dict(note, value_source="linux_nct6683_chip_id")
            return self.read_default, dict(note, value_source="model_read_default")
        note["ldn"] = self.ldn
        bank = self.ldns.get(self.ldn, {})
        if r in bank:
            return bank[r], dict(note, value_source="model_written")
        return self.read_default, dict(note, value_source="model_read_default")

    def state(self):
        return {"unlocked": self.unlocked,
                "globals": {f"{k:#04x}": v for k, v in sorted(self.globals.items())},
                "ldns": {f"{l:#04x}" if l is not None else "none": {f"{k:#04x}": v for k, v in sorted(b.items())}
                         for l, b in sorted(self.ldns.items(), key=lambda kv: -1 if kv[0] is None else kv[0])}}


class Run:
    def __init__(self, job):
        import unicorn as U
        import unicorn.x86_const as X
        self.U, self.X = U, X
        self.limits = job["limits"]
        self.seq, self.instructions, self.stop = 0, 0, None
        self.sio = SioModel(job["model"]["read_default"])
        self.ecam = {page: {} for page in ECAM_MODEL}
        self.mapped = 0
        payload = base64.b64decode(job["payload_b64"])
        if hashlib.sha256(payload).hexdigest() != job["payload_sha256"]:
            raise Stop("payload hash does not match the pinned SHA-256")
        self.load, self.entry, self.base, self.sections, self.writable = load_te(payload)
        uc = self.uc = U.Uc(U.UC_ARCH_X86, U.UC_MODE_32)
        lo = self.load & ~(PAGE - 1)
        end = max([self.load + len(payload)] + [s["end"] for s in self.sections])
        hi = (end + PAGE - 1) & ~(PAGE - 1)
        self.image_range = (lo, hi)
        self._map(lo, hi - lo, U.UC_PROT_ALL)
        uc.mem_write(self.load, payload)
        self._map(STACK_BASE, STACK_SIZE, U.UC_PROT_READ | U.UC_PROT_WRITE)
        self._map(TABLE_BASE, PAGE, U.UC_PROT_READ)
        self._map(TRAP_BASE, PAGE, U.UC_PROT_READ | U.UC_PROT_EXEC)
        self.traps = {}
        self._build_tables()
        for page in ECAM_MODEL:
            uc.mmio_map(page, PAGE, self._mmio_read, page, self._mmio_write, page)
            self.mapped += PAGE
        if self.mapped > self.limits["max_guest_bytes"]:
            raise Stop(f"guest memory map {self.mapped} exceeds max_guest_bytes")
        uc.hook_add(U.UC_HOOK_CODE, self._code)
        uc.hook_add(U.UC_HOOK_INSN, self._in, None, 1, 0, X.UC_X86_INS_IN)
        uc.hook_add(U.UC_HOOK_INSN, self._out, None, 1, 0, X.UC_X86_INS_OUT)
        uc.hook_add(U.UC_HOOK_MEM_UNMAPPED, self._unmapped)
        uc.hook_add(U.UC_HOOK_MEM_PROT, self._prot)
        uc.hook_add(U.UC_HOOK_MEM_WRITE, self._image_write, None, lo, hi - 1)

    def _map(self, addr, size, prot):
        self.uc.mem_map(addr, size, prot)
        self.mapped += size

    def _build_tables(self):
        uc, slot = self.uc, [0]

        def trap(name):
            addr = TRAP_BASE + TRAP_SLOT * slot[0]
            slot[0] += 1
            uc.mem_write(addr, b"\xC3")  # RET: cdecl, the caller pops its arguments
            self.traps[addr] = name
            return addr

        self.return_trap = TRAP_BASE + PAGE - TRAP_SLOT
        uc.mem_write(self.return_trap, b"\xF4")
        cpu_io = TABLE_BASE + 0x200
        pci_cfg = TABLE_BASE + 0x300
        ptrs = []
        for name in PEI_SERVICES:
            ptrs.append(cpu_io if name == "@CpuIo" else pci_cfg if name == "@PciCfg" else trap(name))
        table = struct.pack("<QIIII", PEI_SERVICES_SIGNATURE, PEI_SERVICES_REVISION, 24 + 4 * len(ptrs), 0, 0)
        table += struct.pack(f"<{len(ptrs)}I", *ptrs)
        self.services_table = TABLE_BASE + 0x40
        self.services_ptr = TABLE_BASE           # EFI_PEI_SERVICES ** points here
        self.file_handle = TABLE_BASE + 0x100    # opaque handle the PEIM receives
        uc.mem_write(self.services_table, table)
        uc.mem_write(self.services_ptr, struct.pack("<I", self.services_table))
        uc.mem_write(cpu_io, struct.pack(f"<{len(CPU_IO_PPI)}I", *[trap("CpuIo." + n) for n in CPU_IO_PPI]))
        uc.mem_write(pci_cfg, struct.pack("<3IH", *[trap("PciCfg." + n) for n in PCI_CFG2_PPI], 0))

    # ------------------------------------------------------------------ trace and stops
    def event(self, kind, **fields):
        ev = {"seq": self.seq, "kind": kind, **fields}
        self.seq += 1
        emit({"t": "event", "event": ev})

    def halt(self, reason, detail, **extra):
        if self.stop is None:
            self.stop = {"reason": reason, "detail": detail, "eip": self.eip(), **extra}
        self.uc.emu_stop()

    def eip(self):
        return self.uc.reg_read(self.X.UC_X86_REG_EIP)

    # ------------------------------------------------------------------ hooks
    def _code(self, uc, address, size, _):
        if self.stop is not None:
            uc.emu_stop()
            return
        if address == self.return_trap:
            self.stop = {"reason": "returned", "detail": "entry point returned", "eip": address}
            uc.emu_stop()
            return
        if address in self.traps:
            name = self.traps[address]
            self.event("pei_service", name=name, supported=name in SUPPORTED_SERVICES)
            self.halt("unsupported_service", f"PEI service {name} is not stubbed", service=name)
            return
        self.instructions += 1
        if self.instructions > self.limits["max_instructions"]:
            self.halt("instruction_limit", f"more than {self.limits['max_instructions']} instructions")
            return
        code = bytes(uc.mem_read(address, min(size, 15)))
        k = 0
        while k < len(code) and code[k] in PREFIXES:
            k += 1
        op = code[k] if k < len(code) else None
        name = None
        if op == 0x0F and k + 1 < len(code):
            name = DENY_TWO.get(code[k + 1])
        elif op == 0xFF and k + 1 < len(code) and (code[k + 1] >> 3) & 7 in (3, 5):
            name = "far indirect transfer"
        elif op in DENY_ONE:
            name = DENY_ONE[op]
        if name:
            self.halt("unsupported_instruction", f"{name} is not provided by the model", instruction=name)

    def _in(self, uc, port, size, _):
        if self.stop is not None:
            return 0
        if port in (SIO_INDEX, SIO_DATA) and size == 1:
            value, note = self.sio.read(port)
            self.event("io", dir="in", port=port, size=size, value=value, eip=self.eip(), device="sio_config",
                       sio=note)
            return value
        self.event("io", dir="in", port=port, size=size, value=None, eip=self.eip(), device=None)
        self.halt("unexpected_io", f"IN from unmodeled port {port:#06x} size {size}", port=port)
        return 0

    def _out(self, uc, port, size, value, _):
        if self.stop is not None:
            return
        if port in (SIO_INDEX, SIO_DATA) and size == 1:
            note = self.sio.write(port, value)
            self.event("io", dir="out", port=port, size=size, value=value, eip=self.eip(), device="sio_config",
                       sio=note)
            return
        self.event("io", dir="out", port=port, size=size, value=value, eip=self.eip(), device=None)
        self.halt("unexpected_io", f"OUT to unmodeled port {port:#06x} size {size}", port=port)

    @staticmethod
    def _ecam_reg(page, offset, size):
        """(base offset, name, reset) of the modeled dword that fully contains the access, or None."""
        for base, (name, reset) in ECAM_MODEL[page].items():
            if base <= offset and offset + size <= base + 4 and size in (1, 2, 4):
                return base, name, reset
        return None

    def _mmio_read(self, uc, offset, size, page):
        if self.stop is not None:
            return 0
        reg = self._ecam_reg(page, offset, size)
        if reg is None:
            self.event("mmio", dir="read", address=page + offset, size=size, value=None, eip=self.eip(), device=None)
            self.halt("unexpected_mmio", f"read of unmodeled register {page + offset:#x} size {size}",
                      address=page + offset)
            return 0
        base, name, reset = reg
        dword = self.ecam[page].get(base)
        source = "model_written"
        if dword is None:
            dword, source = reset, "model_reset_assumption"
        value = (dword >> (8 * (offset - base))) & ((1 << (8 * size)) - 1)
        self.event("mmio", dir="read", address=page + offset, size=size, value=value, eip=self.eip(),
                   device="fch_lpc_bridge", register=name, value_source=source)
        return value

    def _mmio_write(self, uc, offset, size, value, page):
        if self.stop is not None:
            return
        reg = self._ecam_reg(page, offset, size)
        if reg is None:
            self.event("mmio", dir="write", address=page + offset, size=size, value=value, eip=self.eip(),
                       device=None)
            self.halt("unexpected_mmio", f"write to unmodeled register {page + offset:#x} size {size}",
                      address=page + offset)
            return
        base, name, reset = reg
        shift, mask = 8 * (offset - base), (1 << (8 * size)) - 1
        dword = self.ecam[page].get(base, reset)
        self.ecam[page][base] = (dword & ~(mask << shift)) | ((value & mask) << shift)
        self.event("mmio", dir="write", address=page + offset, size=size, value=value, eip=self.eip(),
                   device="fch_lpc_bridge", register=name)

    def _unmapped(self, uc, access, address, size, value, _):
        kind = {self.U.UC_MEM_READ_UNMAPPED: "read", self.U.UC_MEM_WRITE_UNMAPPED: "write",
                self.U.UC_MEM_FETCH_UNMAPPED: "fetch"}.get(access, str(access))
        self.event("memory_fault", access=kind, address=address, size=size, eip=self.eip())
        self.halt("unmapped_memory", f"{kind} of unmapped address {address:#x} size {size}", address=address)
        return False

    def _prot(self, uc, access, address, size, value, _):
        kind = {self.U.UC_MEM_WRITE_PROT: "write", self.U.UC_MEM_READ_PROT: "read",
                self.U.UC_MEM_FETCH_PROT: "fetch"}.get(access, str(access))
        self.event("memory_fault", access=kind, address=address, size=size, eip=self.eip())
        self.halt("protected_memory", f"{kind} of protected address {address:#x} size {size}", address=address)
        return False

    def _image_write(self, uc, access, address, size, value, _):
        if self.stop is not None:
            return
        if not any(a <= address and address + size <= b for a, b in self.writable):
            self.event("memory_fault", access="write", address=address, size=size, eip=self.eip())
            self.halt("write_to_code", f"write to non-writable image address {address:#x} size {size}",
                      address=address)

    # ------------------------------------------------------------------ run
    def run(self):
        U, X, uc = self.U, self.X, self.uc
        esp = STACK_BASE + STACK_SIZE - 0x100
        # EFIAPI (cdecl) entry: (EFI_PEI_FILE_HANDLE FileHandle, const EFI_PEI_SERVICES **PeiServices)
        uc.mem_write(esp, struct.pack("<III", self.return_trap, self.file_handle, self.services_ptr))
        uc.reg_write(X.UC_X86_REG_ESP, esp)
        try:
            uc.emu_start(self.entry, 0xFFFFFFFF, count=self.limits["max_instructions"] + 2)
        except U.UcError as exc:
            if self.stop is None:
                self.stop = {"reason": "emulator_error", "detail": str(exc), "eip": self.eip()}
        if self.stop is None:
            self.stop = {"reason": "instruction_limit", "detail": "emulator instruction count exhausted",
                         "eip": self.eip()}
        returned = self.stop["reason"] == "returned"
        return {"status": "returned" if returned else "stopped",
                "stop": None if returned else self.stop,
                "return_status": uc.reg_read(X.UC_X86_REG_EAX) if returned else None,
                "instructions": self.instructions,
                "emulator": {"name": "unicorn", "binding_version": U.__version__,
                             "core_version": "{}.{}.{}".format(*U.uc_version()[2].to_bytes(4, "big")[:3])},
                "guest_mapped_bytes": self.mapped,
                "load_address": self.load, "entry": self.entry, "image_base": self.base,
                "sio_state": self.sio.state(),
                "ecam_state": {f"{p + o:#x}": v for p, regs in sorted(self.ecam.items())
                               for o, v in sorted(regs.items())}}


def probe():
    """Report what the sandbox lets this process do; used by the sandbox tests."""
    import socket
    import subprocess
    out = {}

    def attempt(name, fn):
        try:
            fn()
            out[name] = "allowed"
        except Exception as exc:  # each probe records exactly what the OS refused
            out[name] = f"denied: {type(exc).__name__}"

    def tcp():
        with socket.create_connection(("127.0.0.1", 9), timeout=1):
            pass

    def udp():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b"x", ("127.0.0.1", 53))

    def write_file():
        path = os.path.join(os.environ.get("TMPDIR") or "/tmp", f"sio-exec-probe-{os.getpid()}")
        with open(path, "w") as fh:
            fh.write("x")
        os.unlink(path)

    attempt("network_tcp", tcp)
    attempt("network_udp", udp)
    attempt("file_write", write_file)
    def fork():
        pid = os.fork()
        if pid == 0:
            os._exit(0)
        os.waitpid(pid, 0)

    attempt("fork", fork)
    attempt("exec", lambda: subprocess.run(["/bin/echo", "x"], check=True, capture_output=True))
    attempt("device_open", lambda: open("/dev/mem", "rb").close())
    out["euid"] = os.geteuid()
    return out


def main():
    if os.geteuid() == 0:
        emit({"t": "result", "status": "refused", "detail": "worker refuses to run as root"})
        return 2
    job = json.loads(sys.stdin.read())
    kind = job.get("job")
    if kind == "probe":
        emit({"t": "result", "status": "probe", "probe": probe()})
        return 0
    if kind == "hog":  # sandbox tests: grow resident memory or spin until a limit stops us
        held = []
        while True:
            if job.get("megabytes"):
                block = bytearray(16 << 20)
                block[::4096] = b"\1" * (len(block) // 4096)
                held.append(block)
    if kind != "execute":
        emit({"t": "result", "status": "refused", "detail": f"unknown job {kind!r}"})
        return 2
    try:
        run = Run(job)
    except Stop as exc:
        emit({"t": "result", "status": "stopped", "stop": {"reason": "load_error", "detail": str(exc), "eip": None}})
        return 1
    result = run.run()
    emit({"t": "result", **result})
    return 0 if result["status"] == "returned" else 1


if __name__ == "__main__":
    raise SystemExit(main())
