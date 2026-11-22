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
  its stub; calling any other stops the run (``unsupported_service``). NotifyPpi
  records notify descriptors; after the entry point returns, each notify whose
  PPI is installed is called in order, as a PEI core would. LocatePpi answers
  only for installed PPIs (``unsupported_ppi`` otherwise). ReadOnlyVariable2 is
  installed only when the job supplies a Setup fixture, and GetVariable stops on
  a variable the fixture lacks (``missing_variable``). A job may also install
  the PPIs in TRAP_PPIS, whose every function is a stopping trap.
- Port I/O: 0x2E/0x2F go to the NCT6686D configuration model; the EC window
  (page/index/data) decodes at the LDN 0x0B base only while that LDN is active;
  the ACPI PM timer at 0x408 advances in virtual time. Any other port stops the
  run (``unexpected_io``).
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

WORKER_VERSION = "0.3"
ENVIRONMENT = {
    "pei_services": "0.3",   # table layout, trap addresses, SUPPORTED_SERVICES, notify dispatch, TRAP_PPIS
    "sio_model": "nct6686d-config-0.1",
    "ec_model": "nct6686d-ec-window-0.1",
    "pm_timer_model": "acpi-pm-timer-0x408-0.1",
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
READ_ONLY_VARIABLE2_PPI = ("GetVariable", "NextVariableName")
# Stubbed services (pei_services 0.2). Every other table or PPI slot stops the run.
SUPPORTED_SERVICES = ("NotifyPpi", "LocatePpi", "ReadOnlyVariable2.GetVariable")
PPI_NAMES = {
    "2ab86ef5-ecb5-4134-b556-3854ca1fe1b4": "ReadOnlyVariable2",
    "f894643d-c449-42d1-8ea8-85bdd8c65bde": "MemoryDiscovered",
    "605ea650-c65c-42e1-ba80-91a52ab618c6": "EndOfPei",
    "9ca93627-b65b-4324-a202-c0b461764543": "Smbus2",
}
# PPIs a job may install with every function a stopping trap, so notify callbacks registered
# on them are dispatched but any use of the interface stops the run (unsupported_service).
# Layouts follow EDK2 MdePkg (edk2-stable202405, 3e722403). EFI_PEI_SMBUS2_PPI ends with a
# 16-byte controller Identifier GUID, left zero: the model does not invent one.
TRAP_PPIS = {
    "Smbus2": {"guid": "9ca93627-b65b-4324-a202-c0b461764543",
               "functions": ("Execute", "ArpDevice", "GetArpMap", "Notify"), "trailer": 16},
}
EFI_SUCCESS, EFI_BUFFER_TOO_SMALL = 0, 0x80000005
PPI_TERMINATE, PPI_NOTIFY_MASK = 0x80000000, 0x60   # EFI_PEI_PPI_DESCRIPTOR_TERMINATE_LIST, NOTIFY_*
MAX_NOTIFY_DESCRIPTORS = 16

# NCT6686D EC window (Linux nct6683 driver: page, index, data at base+0..2; page 0xFF closes).
# It decodes only while LDN 0x0B is active and its base registers are written.
EC_PAGE, EC_INDEX, EC_DATA = 0, 1, 2
# ACPI PM timer at I/O 0x408 (24-bit, 3.579545 MHz). Virtual time: each read advances the
# counter by PM_TIMER_STEP ticks (about 100 us), so delay loops end deterministically.
PM_TIMER_PORT, PM_TIMER_STEP = 0x408, 358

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

    def ec_base(self):
        """EC window base while LDN 0x0B is active with both base registers written, else None."""
        bank = self.ldns.get(0x0B, {})
        if bank.get(0x30, 0) & 1 and 0x60 in bank and 0x61 in bank:
            return bank[0x60] << 8 | bank[0x61]
        return None

    def state(self):
        return {"unlocked": self.unlocked,
                "globals": {f"{k:#04x}": v for k, v in sorted(self.globals.items())},
                "ldns": {f"{l:#04x}" if l is not None else "none": {f"{k:#04x}": v for k, v in sorted(b.items())}
                         for l, b in sorted(self.ldns.items(), key=lambda kv: -1 if kv[0] is None else kv[0])}}


class EcModel:
    """Register file behind the EC page/index/data window; reads of unwritten registers are assumptions."""

    def __init__(self, read_default):
        self.read_default = read_default
        self.page, self.index, self.regs = 0xFF, 0, {}

    def write(self, off, value):
        if off == EC_PAGE:
            self.page = value
            return {"reg": "page", "closed": value == 0xFF}
        if off == EC_INDEX:
            self.index = value
            return {"reg": "index", "page": self.page}
        self.regs[(self.page, self.index)] = value
        return {"reg": "data", "page": self.page, "index": self.index, "closed": self.page == 0xFF}

    def read(self, off):
        if off == EC_PAGE:
            return self.page, {"reg": "page", "value_source": "model_latch"}
        if off == EC_INDEX:
            return self.index, {"reg": "index", "value_source": "model_latch"}
        note = {"reg": "data", "page": self.page, "index": self.index, "closed": self.page == 0xFF}
        if (self.page, self.index) in self.regs:
            return self.regs[(self.page, self.index)], dict(note, value_source="model_written")
        return self.read_default, dict(note, value_source="model_read_default")

    def state(self):
        return {f"{p:02x}:{i:02x}": v for (p, i), v in sorted(self.regs.items())}


def guid_text(raw):
    a, b, c = struct.unpack_from("<IHH", raw)
    d = raw[8:]
    return f"{a:08x}-{b:04x}-{c:04x}-{d[:2].hex()}-{d[2:].hex()}"


def guid_bytes(text):
    h = text.replace("-", "")
    a, b, c = int(h[:8], 16), int(h[8:12], 16), int(h[12:16], 16)
    return struct.pack("<IHH", a, b, c) + bytes.fromhex(h[16:])


class Run:
    def __init__(self, job):
        import unicorn as U
        import unicorn.x86_const as X
        self.U, self.X = U, X
        self.limits = job["limits"]
        self.seq, self.instructions, self.stop = 0, 0, None
        self.sio = SioModel(job["model"]["read_default"])
        self.ec = EcModel(job["model"].get("ec_read_default", job["model"]["read_default"]))
        self.pm_ticks = 0
        self.notifies, self.phase = [], "entry"
        self.variables = {}
        for var in (job.get("ppis") or {}).get("ReadOnlyVariable2", {}).get("variables", []):
            self.variables[(var["name"], var["guid"])] = (var["attributes"], bytes.fromhex(var["data_hex"]))
        self.installed = {}  # PPI GUID -> (descriptor address, interface address)
        self.trap_ppis = list(job.get("install_ppis") or [])
        unknown = [n for n in self.trap_ppis if n not in TRAP_PPIS]
        if unknown:
            raise Stop(f"unknown PPI(s) to install: {unknown}")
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
        if self.variables:  # ReadOnlyVariable2 is installed only when the job supplies a fixture
            guid = "2ab86ef5-ecb5-4134-b556-3854ca1fe1b4"
            iface, desc, gaddr = TABLE_BASE + 0x400, TABLE_BASE + 0x420, TABLE_BASE + 0x440
            uc.mem_write(iface, struct.pack("<2I", *[trap("ReadOnlyVariable2." + n) for n in READ_ONLY_VARIABLE2_PPI]))
            uc.mem_write(gaddr, guid_bytes(guid))
            uc.mem_write(desc, struct.pack("<III", PPI_TERMINATE | 0x10, gaddr, iface))
            self.installed[guid] = (desc, iface)
        for k, name in enumerate(self.trap_ppis):
            layout = TRAP_PPIS[name]
            base = TABLE_BASE + 0x500 + 0x80 * k        # interface, then GUID, then descriptor
            fns = [trap(f"{name}.{fn}") for fn in layout["functions"]]
            iface, gaddr = base, base + 0x40
            desc = gaddr + 0x10
            uc.mem_write(iface, struct.pack(f"<{len(fns)}I", *fns) + b"\0" * layout["trailer"])
            uc.mem_write(gaddr, guid_bytes(layout["guid"]))
            uc.mem_write(desc, struct.pack("<III", PPI_TERMINATE | 0x10, gaddr, iface))
            self.installed[layout["guid"]] = (desc, iface)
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

    # ------------------------------------------------------------------ PEI service stubs
    def _u32(self, addr):
        return struct.unpack("<I", bytes(self.uc.mem_read(addr, 4)))[0]

    def _guid_at(self, addr):
        return guid_text(bytes(self.uc.mem_read(addr, 16)))

    def _is_writable(self, addr, n):
        ranges = [(STACK_BASE, STACK_BASE + STACK_SIZE)] + list(self.writable)
        return any(a <= addr and addr + n <= b for a, b in ranges)

    def _out_write(self, service, addr, data):
        """Write a service's output into guest memory, only where the PEIM may write itself."""
        if not self._is_writable(addr, len(data)):
            self.halt("unwritable_service_output", f"{service} output at {addr:#x} is not writable memory",
                      address=addr)
            return False
        self.uc.mem_write(addr, data)
        return True

    def _svc_NotifyPpi(self, args):
        _, lst = args(2)
        regs = []
        for k in range(MAX_NOTIFY_DESCRIPTORS):
            flags, gptr, fn = struct.unpack("<III", bytes(self.uc.mem_read(lst + 12 * k, 12)))
            guid = self._guid_at(gptr)
            if not flags & PPI_NOTIFY_MASK:
                self.event("pei_service", name="NotifyPpi", supported=True, notifies=regs)
                self.halt("bad_notify_list", f"descriptor {k} flags {flags:#x} are not a notify type")
                return None
            regs.append({"guid": guid, "ppi": PPI_NAMES.get(guid), "flags": flags})
            self.notifies.append({"guid": guid, "flags": flags, "notify": fn, "descriptor": lst + 12 * k})
            if flags & PPI_TERMINATE:
                self.event("pei_service", name="NotifyPpi", supported=True, notifies=regs, status=EFI_SUCCESS)
                return EFI_SUCCESS
        self.halt("bad_notify_list", f"no terminator in {MAX_NOTIFY_DESCRIPTORS} notify descriptors")
        return None

    def _svc_LocatePpi(self, args):
        _, gptr, instance, descpp, ppipp = args(5)
        guid = self._guid_at(gptr)
        if guid not in self.installed or instance != 0:
            self.event("pei_service", name="LocatePpi", supported=True, guid=guid, ppi=PPI_NAMES.get(guid),
                       instance=instance)
            self.halt("unsupported_ppi", f"LocatePpi for {guid} instance {instance}: not provided by the model",
                      guid=guid)
            return None
        desc, iface = self.installed[guid]
        if descpp and not self._out_write("LocatePpi", descpp, struct.pack("<I", desc)):
            return None
        if not self._out_write("LocatePpi", ppipp, struct.pack("<I", iface)):
            return None
        self.event("pei_service", name="LocatePpi", supported=True, guid=guid, ppi=PPI_NAMES.get(guid),
                   instance=instance, status=EFI_SUCCESS)
        return EFI_SUCCESS

    def _svc_ReadOnlyVariable2_GetVariable(self, args):
        _, nptr, gptr, attrp, sizep, datap = args(6)
        raw = bytes(self.uc.mem_read(nptr, 256))
        name = ""
        for k in range(0, len(raw), 2):
            ch = raw[k] | raw[k + 1] << 8
            if ch == 0:
                break
            name += chr(ch)
        guid = self._guid_at(gptr)
        size = self._u32(sizep)
        fields = {"name": "ReadOnlyVariable2.GetVariable", "supported": True, "variable": name, "guid": guid,
                  "requested_size": size}
        if (name, guid) not in self.variables:
            self.event("pei_service", **fields)
            self.halt("missing_variable", f"variable {name} {guid} is not in the fixture", variable=name)
            return None
        attrs, data = self.variables[(name, guid)]
        if size < len(data):
            if not self._out_write("GetVariable", sizep, struct.pack("<I", len(data))):
                return None
            self.event("pei_service", **fields, returned_size=len(data), status=EFI_BUFFER_TOO_SMALL)
            return EFI_BUFFER_TOO_SMALL
        if not (self._out_write("GetVariable", datap, data)
                and self._out_write("GetVariable", sizep, struct.pack("<I", len(data)))
                and (not attrp or self._out_write("GetVariable", attrp, struct.pack("<I", attrs)))):
            return None
        self.event("pei_service", **fields, returned_size=len(data), status=EFI_SUCCESS,
                   data_sha256=hashlib.sha256(data).hexdigest())
        return EFI_SUCCESS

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
            if name not in SUPPORTED_SERVICES:
                self.event("pei_service", name=name, supported=False)
                self.halt("unsupported_service", f"PEI service {name} is not stubbed", service=name)
                return
            handler = getattr(self, "_svc_" + name.replace(".", "_"))
            esp = uc.reg_read(self.X.UC_X86_REG_ESP)
            try:
                status = handler(lambda n: struct.unpack("<%dI" % n, bytes(uc.mem_read(esp + 4, 4 * n))))
            except self.U.UcError as exc:  # a service argument points at unmapped memory
                self.event("pei_service", name=name, supported=True, fault=str(exc))
                self.halt("unmapped_memory", f"{name}: argument points at unmapped memory ({exc})", service=name)
                return
            if status is not None:
                uc.reg_write(self.X.UC_X86_REG_EAX, status)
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
        base = self.sio.ec_base()
        if base is not None and base <= port <= base + EC_DATA and size == 1:
            value, note = self.ec.read(port - base)
            self.event("io", dir="in", port=port, size=size, value=value, eip=self.eip(), device="ec_window", ec=note)
            return value
        if port == PM_TIMER_PORT and size == 4:
            self.pm_ticks += PM_TIMER_STEP
            value = self.pm_ticks & 0xFFFFFF
            self.event("io", dir="in", port=port, size=size, value=value, eip=self.eip(), device="acpi_pm_timer")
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
        base = self.sio.ec_base()
        if base is not None and base <= port <= base + EC_DATA and size == 1:
            note = self.ec.write(port - base, value)
            self.event("io", dir="out", port=port, size=size, value=value, eip=self.eip(), device="ec_window", ec=note)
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
    def _call(self, address, args):
        """Call `address` (EFIAPI/cdecl) with the return trap; True when it returned."""
        U, X, uc = self.U, self.X, self.uc
        self.stop = None
        esp = STACK_BASE + STACK_SIZE - 0x100
        uc.mem_write(esp, struct.pack(f"<{1 + len(args)}I", self.return_trap, *args))
        uc.reg_write(X.UC_X86_REG_ESP, esp)
        remaining = self.limits["max_instructions"] - self.instructions
        try:
            uc.emu_start(address, 0xFFFFFFFF, count=max(remaining, 0) + 2)
        except U.UcError as exc:
            if self.stop is None:
                self.stop = {"reason": "emulator_error", "detail": str(exc), "eip": self.eip()}
        if self.stop is None:
            self.stop = {"reason": "instruction_limit", "detail": "emulator instruction count exhausted",
                         "eip": self.eip()}
        return self.stop["reason"] == "returned"

    def run(self):
        U, X, uc = self.U, self.X, self.uc
        phases = []
        # EFIAPI entry: (EFI_PEI_FILE_HANDLE FileHandle, const EFI_PEI_SERVICES **PeiServices)
        ok = self._call(self.entry, [self.file_handle, self.services_ptr])
        phases.append({"phase": "entry", "returned": ok,
                       "return_status": uc.reg_read(X.UC_X86_REG_EAX) if ok else None})
        # Then, as a PEI core would, call each registered notify whose PPI is installed, in order.
        done = 0
        while ok and done < len(self.notifies):
            n = self.notifies[done]
            done += 1
            if n["guid"] not in self.installed:
                continue
            self.event("notify_dispatch", guid=n["guid"], ppi=PPI_NAMES.get(n["guid"]))
            ok = self._call(n["notify"], [self.services_ptr, n["descriptor"], self.installed[n["guid"]][1]])
            phases.append({"phase": "notify", "guid": n["guid"], "returned": ok,
                           "return_status": uc.reg_read(X.UC_X86_REG_EAX) if ok else None})
        pending = [{"guid": n["guid"], "ppi": PPI_NAMES.get(n["guid"])} for n in self.notifies
                   if n["guid"] not in self.installed]
        return {"status": "returned" if ok else "stopped",
                "stop": None if ok else self.stop,
                "return_status": phases[-1]["return_status"],
                "phases": phases,
                "pending_notifies": pending,
                "instructions": self.instructions,
                "emulator": {"name": "unicorn", "binding_version": U.__version__,
                             "core_version": "{}.{}.{}".format(*U.uc_version()[2].to_bytes(4, "big")[:3])},
                "guest_mapped_bytes": self.mapped,
                "load_address": self.load, "entry": self.entry, "image_base": self.base,
                "sio_state": self.sio.state(),
                "ec_state": self.ec.state(),
                "pm_timer_ticks": self.pm_ticks,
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
