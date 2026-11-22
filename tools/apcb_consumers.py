"""Read-only static trace of which host firmware code writes or reads APCB parameters.

Finds the protocol the AMD APCB library driver installs, the modules that locate
it, and in each caller the two functions that build the buffer it passes: an
attribute builder (one APCB parameter attribute word per setting: time point,
13-bit token, size - 1) and a value builder (the matching values, copied from
the setup varstore buffer). The result is a code-found map from varstore
offset to APCB token, including whether the token is always written or only
when the setting differs from its Auto value. It also extracts the library's
parameter-type to group/token-range table.

Method (static only; no firmware is executed or emulated). It reuses the
bounds-checked x86 decoder in tools/setting_deps.py. Shapes recognized in x64
code, all of which must agree or the trace reports UNKNOWN:

* protocol install: ``lea rdx, [rip+GUID]`` ... ``call [rax+0x80]``
  (EFI_BOOT_SERVICES.InstallProtocolInterface) in a module holding the APCB
  library strings;
* protocol use: ``lea rcx, [rip+GUID]`` ... ``call [rax+0x140]`` (LocateProtocol),
  then ``call [rax+0x10]`` on the located interface;
* attribute word: ``mov byte [rdx], 1`` followed by AND/OR (or BTS) on the
  dword at [rdx] or in a register stored there; a compare against the varstore
  buffer (r8) since the previous word marks the word as gated on that offset;
* value: a load from [r8 + offset] followed by a store to [rdx].

A write found in code shows which setting feeds which APCB token. It does not
show what firmware reading the APCB (the PSP ABLs) does with it.
"""
import argparse
import importlib.util
import json
import sys
import uuid
from pathlib import Path

TRACER = {"tool": "tools/apcb_consumers.py", "version": "0.1"}
INSTALL_PROTOCOL = 0x80
LOCATE_PROTOCOL = 0x140
APCB_LIBRARY_MARKER = b"[APCBLib]"
GROUP_IDS = {0x1701, 0x1702, 0x1703, 0x1704, 0x1705, 0x1706, 0x1707}
R8, RDX, RAX = 8, 2, 0


def _load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sd = _load("setting_deps")


def _rip_target(mod, ins):
    if not ins.mem or ins.mem.get("base") != "rip":
        return None
    va = mod.off_to_va(ins.off)
    return None if va is None else mod.va_to_off(va + ins.length + ins.mem["disp"])


def _guid_at(mod, off):
    if off is None or off + 16 > len(mod.data):
        return None
    return str(uuid.UUID(bytes_le=bytes(mod.data[off:off + 16])))


def _calls_through(ins, disp):
    return ins.op == 0xFF and ins.reg == 2 and ins.mem and ins.mem.get("disp") == disp \
        and ins.mem.get("base") not in (None, "rip")


def installed_interfaces(mod):
    """[(guid, interface_offset)] passed in rdx/r9 to InstallProtocolInterface."""
    insns, _ = sd.sweep(mod)
    out = []
    for k, ins in enumerate(insns):
        if not _calls_through(ins, INSTALL_PROTOCOL):
            continue
        guid = iface = None
        for prev in reversed(insns[max(0, k - 8):k]):
            target = _rip_target(mod, prev) if prev.op == 0x8D else None
            if target is None:
                continue
            if prev.reg == RDX and guid is None:
                guid = _guid_at(mod, target)
            elif prev.reg == 9 and iface is None:
                iface = target
        if guid:
            out.append((guid, iface))
    return out


def member_type_rule(mod, iface, member=0x10):
    """(base, flag_increment) from the member's ``and edx, N; add edx, BASE`` type computation."""
    if iface is None or iface + member + 8 > len(mod.data):
        return None
    va = int.from_bytes(mod.data[iface + member:iface + member + 8], "little")
    start = mod.va_to_off(va)
    if start is None:
        return None
    insns, _ = sd.function_insns(mod, start)
    ands = [i for i in insns if i.op == 0x83 and i.mem is None and i.reg == 4 and i.rm == RDX]
    adds = [i for i in insns if i.op == 0x83 and i.mem is None and i.reg == 0 and i.rm == RDX]
    if len(ands) == 1 and len(adds) == 1 and ands[0].off < adds[0].off:
        return {"member_offset": start, "base": adds[0].imm, "flag_increment": ands[0].imm}
    return None


def protocol_calls(mod, guid):
    """Offsets of ``call [rax+0x10]`` made on the interface located with ``guid``."""
    insns, _ = sd.sweep(mod)
    sites = []
    for k, ins in enumerate(insns):
        if not _calls_through(ins, LOCATE_PROTOCOL):
            continue
        if not any(p.op == 0x8D and p.reg == 1 and _guid_at(mod, _rip_target(mod, p)) == guid
                   for p in insns[max(0, k - 6):k]):
            continue
        for nxt in insns[k + 1:k + 12]:
            if _calls_through(nxt, 0x10):
                sites.append((k, nxt.off))
                break
    return insns, sites


def builders_before(insns, k):
    """Direct call targets in the same function before instruction index ``k``."""
    targets = []
    for ins in reversed(insns[:k]):
        if ins.op in (0xC3, 0xCC):
            break
        if ins.op == 0xE8 and ins.target is not None:
            targets.append(ins.target)
    return list(dict.fromkeys(reversed(targets)))


def attribute_words(mod, start):
    """[(gate_offset|None, token, size)] built by the attribute builder at ``start``.

    ``auto_values`` (attribute) maps a gate offset to the value it is compared with (the
    setting's Auto value) when that value is an immediate or a register loaded with one.
    """
    insns, err = sd.function_insns(mod, start)
    words, cur, gate = [], None, None
    byte_regs, auto = {}, {}

    def close():
        attr = ((cur["and"] if cur["and"] is not None else 0) & 0x00FFFF00) | cur["or"]
        words.append((cur["gate"], attr >> 8 & 0x1FFF, (attr >> 21 & 0x7) + 1))

    for ins in insns:
        mem = ins.mem or {}
        if 0xB0 <= ins.op <= 0xB7 and ins.imm is not None and ins.mem is None:
            byte_regs[ins.op - 0xB0 + (8 if mod.data[ins.off] == 0x41 else 0)] = ins.imm
        if mem.get("base") == R8 and ins.op in (0x38, 0x39, 0x3A, 0x3B, 0x80, 0x81, 0x83):
            gate = mem["disp"]
            value = ins.imm if ins.op in (0x80, 0x81, 0x83) else byte_regs.get(ins.reg)
            if ins.op == 0x83 and value is not None and value & 0x80:   # imm8 sign-extends to the operand
                value |= 0xFFFFFF00 if not ins.opsize16 else 0xFF00
            if value is not None:
                auto[gate] = value
        if ins.op == 0xC6 and mem.get("base") == RDX and ins.imm == 1:
            if cur:
                close()
            cur, gate = {"gate": gate, "and": None, "or": 0}, None
        elif cur and ins.op == 0x25 or (cur and ins.op == 0x81 and ins.reg == 4):
            cur["and"] = ins.imm
        elif cur and (ins.op == 0x0D or (ins.op == 0x81 and ins.reg == 1)):
            cur["or"] |= ins.imm
        elif cur and ins.op == 0x0FBA and ins.reg == 5:
            cur["or"] |= 1 << ins.imm
        elif cur and ins.op == 0x03 and ins.reg == RDX:
            close()
            cur = None
    if cur:
        close()
    attribute_words.auto_values = auto
    return [w for w in words if w[1] != 0x1FFF], err


def value_sources(mod, start):
    """[(varstore_offset, width)] in store order for the value builder at ``start``."""
    insns, err = sd.function_insns(mod, start)
    out, last = [], None
    for ins in insns:
        mem = ins.mem or {}
        if ins.op in (0x8A, 0x8B, 0x0FB6, 0x0FB7) and mem.get("base") == R8:
            width = 1 if ins.op in (0x8A, 0x0FB6) else 2 if (ins.opsize16 or ins.op == 0x0FB7) else 4
            last = (mem["disp"], width)
        elif ins.op in (0x88, 0x89) and mem.get("base") == RDX and not mem.get("disp") and last:
            out.append(last)
    return out, err


def _is_jump(ins):
    return ins.op in (0xE9, 0xEB) or 0x70 <= ins.op <= 0x7F or 0x0F80 <= ins.op <= 0x0F8F


def library_ranges(mod):
    """Cases of the library's parameter-type switch: group, first token, last defined token, limit.

    Register roles as compiled here: ebp = first token, r13d = last defined token
    (an immediate, or lea r13d, [rbp+n]), r12d = token limit (in the case block or at
    the block it jumps to). A role not set by an immediate in the block is None.
    """
    insns, _ = sd.sweep(mod)
    index = {ins.off: n for n, ins in enumerate(insns)}
    out = []
    for k, ins in enumerate(insns):
        if not (ins.op == 0xB8 and ins.imm in GROUP_IDS and mod.data[ins.off] == 0xB8):
            continue
        lo = k
        while lo > 0 and not _is_jump(insns[lo - 1]) and k - lo < 4:
            lo -= 1
        hi = k
        while hi + 1 < len(insns) and not _is_jump(insns[hi]) and hi - k < 6:
            hi += 1
        block = insns[lo:hi + 1]
        if block[-1].op in (0xE9, 0xEB) and block[-1].target in index:
            j = index[block[-1].target]
            block = block + insns[j:j + 2]
        case = {"group": ins.imm, "first_token": None, "last_token": None, "token_limit": None}
        for i in block:
            rex_b = i.off > 0 and mod.data[i.off] == 0x41
            if 0xB8 <= i.op <= 0xBF and i.imm is not None:
                reg = (i.op - 0xB8) + (8 if rex_b else 0)
                if reg == 5:
                    case["first_token"] = i.imm
                elif reg == 13:
                    case["last_token"] = i.imm
                elif reg == 12 and case["token_limit"] is None:
                    case["token_limit"] = i.imm
            elif i.op == 0x8D and i.mem and i.mem.get("base") == 5 and i.reg == 13 \
                    and case["first_token"] is not None:
                case["last_token"] = case["first_token"] + i.mem["disp"]
        out.append(case)
    return out


def trace(image):
    """Code-found APCB writers in ``image``; every inconsistency is reported, never smoothed over."""
    modules = list(sd.iter_module_images(image))
    library = [m for m in modules if m.x64 and APCB_LIBRARY_MARKER in m.data]
    result = {"tracer": dict(TRACER), "library_modules": [], "writers": [], "status": "UNKNOWN",
              "reason": "no APCB library module found"}
    for lib in library:
        installs = installed_interfaces(lib)
        result["library_modules"].append({"name": lib.name, "sha256": lib.sha256,
                                          "installed_guids": [g for g, _ in installs],
                                          "parameter_type_ranges": library_ranges(lib)})
        for guid, iface in installs:
            rule = member_type_rule(lib, iface)
            for mod in modules:
                if mod is lib or not mod.x64 or uuid.UUID(guid).bytes_le not in mod.data:
                    continue
                insns, sites = protocol_calls(mod, guid)
                for k, call_off in sites:
                    writer = _writer(mod, insns, k, call_off, guid, lib.name, rule)
                    if writer:
                        result["writers"].append(writer)
    if result["writers"]:
        bad = [w for w in result["writers"] if w["status"] != "code_found"]
        result["status"] = "code_found" if not bad else "UNKNOWN"
        result["reason"] = None if not bad else "a writer's builders disagree"
    return result


def _call_flag(insns, k):
    """Immediate in r9b at the protocol call: ``mov r9b, imm`` or ``xor r9d, r9d``; None if not set."""
    for ins in reversed(insns[max(0, k - 12):k]):
        if ins.op == 0xB1 and ins.imm is not None:
            return ins.imm
        if ins.op == 0x33 and ins.reg == 9 and ins.rm == 9:
            return 0
    return None


def _writer(mod, insns, k, call_off, guid, library_name, rule=None):
    targets = builders_before(insns, k)
    scored = []
    for t in targets:
        words, _ = attribute_words(mod, t)
        values, _ = value_sources(mod, t)
        scored.append((t, words, values))
    attr = max(scored, key=lambda s: len(s[1]), default=None)
    auto = {}
    if attr:
        attribute_words(mod, attr[0])
        auto = dict(attribute_words.auto_values)
    vals = max((s for s in scored if s is not attr), key=lambda s: len(s[2]), default=None)
    if not attr or not attr[1] or not vals:
        return None
    words, values = attr[1], vals[2]
    out = {"module": mod.name, "module_sha256": mod.sha256, "protocol_guid": guid, "library": library_name,
           "protocol_call_offset": call_off, "attribute_builder_offset": attr[0],
           "value_builder_offset": vals[0], "status": "code_found", "reason": None, "tokens": []}
    flag = _call_flag(insns, next(n for n, i in enumerate(insns) if i.off == call_off))
    out["call_flag"] = flag
    out["entry_type"] = None if rule is None or flag is None else rule["base"] + (rule["flag_increment"] if flag else 0)
    if out["entry_type"] is None:
        out.update(status="UNKNOWN", reason="APCB entry type for this call not resolved")
    if len(words) != len(values):
        out.update(status="UNKNOWN", reason=f"{len(words)} attribute words but {len(values)} values")
        return out
    for (gate, token, size), (offset, width) in zip(words, values):
        if width != size or (gate is not None and gate != offset):
            out.update(status="UNKNOWN", reason=f"token {token:#x}: value width/gate disagree with attribute")
        item = {"token": token, "size": size, "varstore_offset": offset,
                "written": "always" if gate is None else "when_not_auto"}
        if gate is not None:
            item["auto_value"] = auto.get(gate)
        out["tokens"].append(item)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="new file to create (never overwritten)")
    args = parser.parse_args(argv)
    result = trace(args.image.read_bytes())
    with open(args.output, "x", encoding="utf-8") as handle:
        handle.write(json.dumps(result, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
