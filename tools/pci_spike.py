"""Smallest safe PCI/MMIO device spike: a guest drives QEMU's edu test device through an allowlist (VIRT-003).

The device is QEMU's own educational PCI device (``-device edu``, ID 1234:11e8), so no QEMU
rebuild is needed. Its identity, BAR and registers are QEMU fixtures. They are not Robin
or BC-250 values, and nothing here makes amdgpu recognize a GPU.

Flow:
1. ``research/virt/pci-spike/edu-register-map.json`` lists the allowlisted registers, one
   reset/read/write sequence, deliberate negative probes, and requests that must be refused.
   ``validate_request`` refuses unknown, unmapped, misaligned, wrongly sized or read-only
   requests with a fixed error code before anything reaches the guest.
2. ``build_probe`` turns the validated plan into a tiny static x86-64 Linux program (assembled
   with an installed llvm-mc, no linker). It maps BAR0 through sysfs ``resource0`` and performs
   exactly the planned accesses, printing one trace line per access.
3. The guest boots under TCG (tools/qemu_smoke.py) with the edu device and a read-only virtual
   FAT drive holding the probe. A fixed shell script enumerates the device, runs the probe and
   powers off. Every result is compared with the map; any mismatch, timeout or missing line fails.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "research/virt/pci-spike/edu-register-map.json"
TOOL = {"tool": "tools/pci_spike.py", "version": "0.1"}
LABEL = "QEMU edu test device (1234:11e8); NOT a Robin GPU or BC-250 register"
WIDTHS = (1, 2, 4, 8)
KINDS = {"read": 0, "write": 1, "poll_clear": 2}
BEGIN, END = "@@SPIKE-BEGIN@@", "@@SPIKE-END@@"
PROBE_NAME = "eduprobe"
ELF_BASE = 0x400000
OP_LINE = re.compile(r"^OP ([0-9a-f]{2}) ([RWPT]) ([0-9a-f]) ([0-9a-f]{5}) ([0-9a-f]{16})$", re.M)

_spec = importlib.util.spec_from_file_location("qemu_smoke", Path(__file__).with_name("qemu_smoke.py"))
SMOKE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SMOKE)

# Fixed guest script: find edu by ID, report it, run the probe from the read-only drive, power off.
GUEST_SCRIPT = (
    "printf '@@%s@@\\n' SPIKE-BEGIN; D=; for d in /sys/bus/pci/devices/*; do "
    "[ \"$(cat $d/vendor)\" = 0x1234 ] && [ \"$(cat $d/device)\" = 0x11e8 ] && D=$d; done; "
    "[ -n \"$D\" ] && echo ENUM $(basename $D) $(cat $D/vendor) $(cat $D/device) $(cat $D/revision) "
    "$(cat $D/class) $(head -1 $D/resource) && echo 1 > $D/enable && mkdir -p /mnt/probe && "
    "mount -t vfat -o ro /dev/vda1 /mnt/probe && /mnt/probe/" + PROBE_NAME + " $D/resource0; "
    "echo PROBE-EXIT $?; printf '@@%s@@\\n' SPIKE-END"
)


def load_map(path=MAP):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_request(reg_map, request, in_sequence=False):
    """Return None if the access may be issued, else a fixed error code. Pure; never touches a device."""
    width = request.get("width")
    if request.get("kind") not in KINDS:
        return "INVALID_KIND"
    if width not in WIDTHS:
        return "INVALID_WIDTH"
    registers = {r["id"]: r for r in reg_map["registers"]}
    if "register" in request:
        reg = registers.get(request["register"])
        if reg is None:
            return "NOT_ALLOWLISTED"
        offset = reg["offset"]
    else:
        offset = request.get("offset")
        reg = next((r for r in reg_map["registers"] if r["offset"] == offset), None)
    if not isinstance(offset, int) or offset < 0:
        return "INVALID_OFFSET"
    if offset + width > reg_map["device"]["bar0_bytes"] or offset + width > reg_map["device"]["probe_mapping_bytes"]:
        return "UNMAPPED_OFFSET"
    if offset % width:
        return "MISALIGNED"
    negative_offsets = {(p["offset"], p["width"], p["kind"]) for p in reg_map["negative_probes"]}
    if reg is None:
        return None if (offset, width, request["kind"]) in negative_offsets and not in_sequence else "NOT_ALLOWLISTED"
    if in_sequence:
        if width not in reg["widths"]:
            return "INVALID_WIDTH"
        if request["kind"] in ("write",) and reg["access"] == "RO":
            return "READ_ONLY"
        if request["kind"] in ("read", "poll_clear") and reg["access"] == "WO":
            return "WRITE_ONLY"
    elif (offset, width, request["kind"]) not in negative_offsets:
        return "NOT_ALLOWLISTED"
    return None


def plan(reg_map):
    """Validated, ordered operations: the sequence, then the negative probes. Raises on any refusal."""
    registers = {r["id"]: r for r in reg_map["registers"]}
    ops = []
    for step in reg_map["sequence"]:
        error = validate_request(reg_map, step, in_sequence=True)
        if error:
            raise ValueError(f"sequence step {step['id']}: {error}")
        reg = registers[step["register"]]
        ops.append({"id": step["id"], "phase": "sequence", "kind": step["kind"], "width": step["width"],
                    "offset": reg["offset"], "value": step.get("value", 0), "expect": step.get("expect"),
                    "register": reg["id"], "backing": reg["backing"], "contract_link": reg["contract_link"]})
    for probe in reg_map["negative_probes"]:
        error = validate_request(reg_map, probe)
        if error:
            raise ValueError(f"negative probe {probe['id']}: {error}")
        ops.append({"id": probe["id"], "phase": "negative", "kind": probe["kind"], "width": probe["width"],
                    "offset": probe["offset"], "value": probe.get("value", 0), "expect": probe.get("expect"),
                    "register": None, "backing": "negative_probe", "class": probe["class"],
                    "contract_link": "gpu.bars"})
    if len(ops) > 255:
        raise ValueError("too many operations")
    return ops


def probe_asm(ops):
    """x86-64 Linux assembly (Intel syntax) that maps resource0 and performs exactly ``ops``."""
    table = "\n".join(f"    .byte {KINDS[o['kind']]}, {o['width']}\n    .short {o['offset']}\n    .long 0\n"
                      f"    .quad {o['value'] & 0xFFFFFFFFFFFFFFFF}" for o in ops)
    return f""".intel_syntax noprefix
.text
.globl _start
_start:
    mov rdi, qword ptr [rsp + 16]
    test rdi, rdi
    jz fail
    mov esi, 0x101002
    xor edx, edx
    mov eax, 2
    syscall
    test rax, rax
    js fail
    mov r8, rax
    xor edi, edi
    mov esi, 4096
    mov edx, 3
    mov r10d, 1
    xor r9d, r9d
    mov eax, 9
    syscall
    cmp rax, -4096
    ja fail
    mov rbx, rax
    lea r12, [rip + table]
    mov r13d, {len(ops)}
    xor r14d, r14d
next:
    movzx eax, byte ptr [r12]
    movzx ecx, byte ptr [r12 + 1]
    movzx edx, word ptr [r12 + 2]
    mov rsi, qword ptr [r12 + 8]
    lea rdi, [rbx + rdx]
    mov bpl, 0x52
    cmp eax, 1
    je do_write
    cmp eax, 2
    je do_poll
    cmp ecx, 1
    je r1
    cmp ecx, 2
    je r2
    cmp ecx, 4
    je r4
    mov r15, qword ptr [rdi]
    jmp emit
r1:
    movzx r15d, byte ptr [rdi]
    jmp emit
r2:
    movzx r15d, word ptr [rdi]
    jmp emit
r4:
    mov r15d, dword ptr [rdi]
    jmp emit
do_write:
    mov bpl, 0x57
    cmp ecx, 1
    je w1
    cmp ecx, 2
    je w2
    cmp ecx, 4
    je w4
    mov qword ptr [rdi], rsi
    jmp wdone
w1:
    mov byte ptr [rdi], sil
    jmp wdone
w2:
    mov word ptr [rdi], si
    jmp wdone
w4:
    mov dword ptr [rdi], esi
wdone:
    mov r15, rsi
    jmp emit
do_poll:
    mov bpl, 0x50
    mov r9d, 50000000
ploop:
    mov r15d, dword ptr [rdi]
    test r15d, esi
    jz emit
    dec r9d
    jnz ploop
    mov bpl, 0x54
emit:
    sub rsp, 64
    mov byte ptr [rsp], 0x4f
    mov byte ptr [rsp + 1], 0x50
    mov byte ptr [rsp + 2], 0x20
    mov rax, r14
    mov ecx, 2
    lea rdi, [rsp + 3]
    call hex
    mov byte ptr [rsp + 5], 0x20
    mov byte ptr [rsp + 6], bpl
    mov byte ptr [rsp + 7], 0x20
    movzx eax, byte ptr [r12 + 1]
    mov ecx, 1
    lea rdi, [rsp + 8]
    call hex
    mov byte ptr [rsp + 9], 0x20
    movzx eax, word ptr [r12 + 2]
    mov ecx, 5
    lea rdi, [rsp + 10]
    call hex
    mov byte ptr [rsp + 15], 0x20
    mov rax, r15
    mov ecx, 16
    lea rdi, [rsp + 16]
    call hex
    mov byte ptr [rsp + 32], 10
    mov edi, 1
    mov rsi, rsp
    mov edx, 33
    mov eax, 1
    syscall
    add rsp, 64
    add r12, 16
    inc r14
    dec r13d
    jnz next
    xor edi, edi
    mov eax, 60
    syscall
fail:
    lea rsi, [rip + errmsg]
    mov edi, 1
    mov edx, 12
    mov eax, 1
    syscall
    mov edi, 1
    mov eax, 60
    syscall
hex:
    lea r11, [rip + hexchars]
    lea rdi, [rdi + rcx - 1]
hloop:
    mov edx, eax
    and edx, 15
    mov dl, byte ptr [r11 + rdx]
    mov byte ptr [rdi], dl
    dec rdi
    shr rax, 4
    dec ecx
    jnz hloop
    ret
hexchars:
    .ascii "0123456789abcdef"
errmsg:
    .ascii "PROBE-ERROR\\n"
    .p2align 4
table:
{table}
"""


def elf_wrap(code):
    """Minimal static ELF64 executable: one read+execute PT_LOAD segment, entry right after the headers."""
    header_size = 64 + 56
    total = header_size + len(code)
    ehdr = (b"\x7fELF" + bytes([2, 1, 1, 0]) + bytes(8)
            + struct.pack("<HHIQQQIHHHHHH", 2, 0x3E, 1, ELF_BASE + header_size, 64, 0, 0, 64, 56, 1, 0, 0, 0))
    phdr = struct.pack("<IIQQQQQQ", 1, 5, 0, ELF_BASE, ELF_BASE, total, total, 0x1000)
    return ehdr + phdr + code


def find_llvm_tool(name):
    for candidate in (shutil.which(name), f"/opt/homebrew/opt/llvm/bin/{name}"):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


def build_probe(ops, out_dir):
    """Assemble the probe into ``out_dir/eduprobe``; returns its SHA-256. No linker is used."""
    mc, objcopy = find_llvm_tool("llvm-mc"), find_llvm_tool("llvm-objcopy")
    if not mc or not objcopy:
        raise RuntimeError("llvm-mc and llvm-objcopy are required to build the probe")
    with tempfile.TemporaryDirectory() as tmp:
        src, obj, raw = Path(tmp) / "probe.s", Path(tmp) / "probe.o", Path(tmp) / "probe.bin"
        src.write_text(probe_asm(ops), encoding="ascii")
        subprocess.run([mc, "-triple=x86_64-linux-gnu", "-filetype=obj", str(src), "-o", str(obj)],
                       check=True, capture_output=True, timeout=60)
        relocs = subprocess.run([find_llvm_tool("llvm-readelf") or "llvm-readelf", "-r", str(obj)],
                                capture_output=True, text=True, timeout=60).stdout
        if "R_X86_64" in relocs:
            raise RuntimeError("probe object has relocations; refusing to build without a linker")
        subprocess.run([objcopy, "-O", "binary", "-j", ".text", str(obj), str(raw)],
                       check=True, capture_output=True, timeout=60)
        binary = elf_wrap(raw.read_bytes())
    path = Path(out_dir) / PROBE_NAME
    path.write_bytes(binary)
    return hashlib.sha256(binary).hexdigest()


def parse_guest(text):
    """Enumeration, probe exit status and op lines from the serial log between the markers."""
    text = text.replace("\r", "")
    start = text.rfind(BEGIN)
    end = text.find(END, start + 1) if start >= 0 else -1
    if start < 0 or end < 0:
        return None
    block = text[start + len(BEGIN):end]
    enum = re.search(r"^ENUM (\S+) (0x[0-9a-f]+) (0x[0-9a-f]+) (0x[0-9a-f]+) (0x[0-9a-f]+) (0x[0-9a-f]+) "
                     r"(0x[0-9a-f]+) (0x[0-9a-f]+)$", block, re.M)
    exit_code = re.search(r"^PROBE-EXIT (\d+)$", block, re.M)
    ops = [{"index": int(m.group(1), 16), "mode": m.group(2), "width": int(m.group(3), 16),
            "offset": int(m.group(4), 16), "observed": int(m.group(5), 16)} for m in OP_LINE.finditer(block)]
    return {
        "enumeration": None if not enum else {
            "bdf": enum.group(1), "vendor": enum.group(2), "device": enum.group(3), "revision": enum.group(4),
            "class": enum.group(5), "bar0_start": enum.group(6), "bar0_end": enum.group(7), "bar0_flags": enum.group(8)},
        "probe_exit": None if not exit_code else int(exit_code.group(1)),
        "ops": ops,
        "probe_error": "PROBE-ERROR" in block,
    }


def evaluate(reg_map, ops, guest):
    """Compare every planned access with what the guest reported. Returns (records, failures)."""
    failures, records = [], []
    if guest is None:
        return records, ["no trace block (markers missing)"]
    dev = reg_map["device"]
    enum = guest["enumeration"]
    if not enum:
        failures.append("device not enumerated")
    else:
        for key in ("vendor", "device", "revision", "class"):
            if enum[key] != dev[key]:
                failures.append(f"enumeration {key} {enum[key]} != {dev[key]}")
        size = int(enum["bar0_end"], 16) - int(enum["bar0_start"], 16) + 1
        if size != dev["bar0_bytes"]:
            failures.append(f"BAR0 size {size} != {dev['bar0_bytes']}")
    if guest["probe_error"]:
        failures.append("probe could not open or map resource0")
    if guest["probe_exit"] != 0:
        failures.append(f"probe exit status {guest['probe_exit']}")
    observed = {o["index"]: o for o in guest["ops"]}
    mask = lambda width: (1 << (8 * width)) - 1
    for index, op in enumerate(ops):
        got = observed.get(index)
        record = {k: op[k] for k in ("id", "phase", "kind", "width", "offset", "register", "backing", "contract_link")}
        if "class" in op:
            record["class"] = op["class"]
        record["expected"] = op["expect"]
        if got is None:
            record.update(observed=None, ok=False)
            failures.append(f"{op['id']}: no trace line")
        else:
            ok = got["width"] == op["width"] and got["offset"] == op["offset"]
            if op["kind"] == "write":
                ok = ok and got["mode"] == "W" and got["observed"] == (op["value"] & mask(op["width"]))
            elif op["kind"] == "poll_clear":
                ok = ok and got["mode"] == "P" and (got["observed"] & op["value"]) == 0
            else:
                ok = ok and got["mode"] == "R" and (op["expect"] is None or got["observed"] == op["expect"])
            record.update(observed=got["observed"], ok=ok)
            if not ok:
                failures.append(f"{op['id']}: observed {got['observed']:#x} ({got['mode']})")
        records.append(record)
    if len(guest["ops"]) != len(ops):
        failures.append(f"{len(guest['ops'])} trace lines for {len(ops)} planned accesses")
    return records, failures


def rejected_report(reg_map):
    """Host-side refusals: each request in the map must be refused with exactly its documented error."""
    out = []
    for item in reg_map["rejected_requests"]:
        error = validate_request(reg_map, item["request"], in_sequence="register" in item["request"])
        out.append({"id": item["id"], "expected_error": item["error"], "error": error,
                    "issued_to_guest": False, "ok": error == item["error"]})
    return out


def spike_args(probe_dir):
    """QEMU arguments for the test device and the read-only probe drive (QEMU's vvfat driver)."""
    return ["-device", "edu", "-drive", f"file=fat:ro:{probe_dir},if=none,id=probe,format=raw",
            "-device", "virtio-blk-pci,drive=probe"]


def run_spike(qemu, image, timeout, log, ops, extra_args=(), include_device=True):
    """Build the probe for ``ops`` and boot the guest once. Returns (boot result, exit code, probe SHA-256).

    ``extra_args`` adds QEMU options such as trace events (VIRT-005); ``include_device=False``
    omits ``-device edu`` for the missing-device regression case.
    """
    with tempfile.TemporaryDirectory() as probe_dir:
        probe_sha = build_probe(ops, probe_dir)
        args = spike_args(probe_dir)
        if not include_device:
            args = args[2:]
        session = SMOKE.SerialSession(script=GUEST_SCRIPT, end=END, parse=parse_guest)
        result, code = SMOKE.run(qemu, image, timeout, log, session=session, extra_args=[*args, *extra_args])
    return result, code, probe_sha


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--image-sha256", required=True)
    parser.add_argument("--qemu", default=shutil.which("qemu-system-x86_64"))
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--log", type=Path, required=True, help="serial log path (kept on every outcome)")
    parser.add_argument("--trace", type=Path, help="new trace file to create (never overwritten)")
    args = parser.parse_args(argv)
    if not args.qemu or not Path(args.qemu).is_file():
        parser.error("qemu-system-x86_64 not found")
    if not 30 <= args.timeout <= 3600:
        parser.error("timeout must be between 30 and 3600 seconds")
    if SMOKE.sha256_file(args.image) != args.image_sha256.lower():
        parser.error("image SHA-256 does not match --image-sha256")
    reg_map = load_map()
    rejected = rejected_report(reg_map)
    if not all(r["ok"] for r in rejected):
        parser.error("host-side validator does not refuse every documented request")
    ops = plan(reg_map)
    result, code, probe_sha = run_spike(args.qemu, args.image, args.timeout, args.log, ops)
    records, failures = evaluate(reg_map, ops, result["inventory"])
    if code != 0:
        failures.insert(0, f"boot harness: {result['failure']}")
    passed = not failures
    trace = {
        "schema_version": "0.1", "trace_kind": "bc250_pci_spike_trace", "issue": "VIRT-003",
        "label": LABEL, "amdgpu_binding_claimed": False, "tool": dict(TOOL),
        "register_map": "research/virt/pci-spike/edu-register-map.json",
        "register_map_sha256": hashlib.sha256(MAP.read_bytes()).hexdigest(),
        "qemu": {"version": SMOKE.qemu_version(args.qemu), "binary_sha256": SMOKE.sha256_file(Path(args.qemu).resolve()),
                 "accelerator": "tcg", "device": "edu", "passthrough": "none", "network": "none",
                 "command": ["qemu-system-x86_64"] + ["<image>" if a == str(args.image) else
                             re.sub(r"fat:ro:[^,]+", "fat:ro:<probe-dir>", a) for a in result["command"][1:]]},
        "image": {"file_name": args.image.name, "sha256": args.image_sha256.lower()},
        "probe": {"sha256": probe_sha, "assembler": "llvm-mc", "operations": len(ops)},
        "enumeration": (result["inventory"] or {}).get("enumeration"),
        "operations": records,
        "rejected_requests": rejected,
        "run": {"passed": passed, "failures": failures, "duration_seconds": result["duration_seconds"],
                "timeout_seconds": args.timeout},
        "limitations": [
            "QEMU's edu device stands in for a PCI function; its identity and registers are QEMU fixtures, not Robin values.",
            "No Robin register semantics are source-backed yet (VIRT-002 gpu.bars is unknown); amdgpu does not bind.",
            "Generic q35 guest under TCG; no physical board, real firmware, host privileges or passthrough.",
        ],
    }
    print(json.dumps({"passed": passed, "failures": failures, "duration_seconds": result["duration_seconds"]}, indent=1))
    if args.trace:
        with open(args.trace, "x", encoding="utf-8") as handle:
            handle.write(json.dumps(trace, indent=1, sort_keys=True) + "\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
