"""Setting-dependency tracer tests on wholly synthetic modules; no vendor firmware or code is included.

The IA32 and x64 snippets below were hand-assembled for these tests. They mimic only the
shapes the tracer looks for: a GetVariable-style call, reads of the returned buffer, a PCD
setter thunk, an IDS NV table builder and a DXE PCD lookup.
"""
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("setting_deps", ROOT / "tools/setting_deps.py")
sd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sd)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import firmware_fixture as fx  # noqa: E402

SCHEMA = json.loads((ROOT / "schemas/setting-dependency.schema.json").read_text(encoding="utf-8"))
CLAIMS = json.loads((ROOT / "research/firmware/setting-claims.json").read_text(encoding="utf-8"))
PEIM_GUID = "12121212-3434-4565-8787-a9a9a9a9a9a9"
DXE_GUID = "13131313-3535-4666-8888-b0b0b0b0b0b0"
BASE = 0x00100000  # synthetic PEIM image base
TOKEN = 0xD3


def g(text):
    return uuid.UUID(text).bytes_le


class Asm:
    """Tiny two-pass assembler: bytes, ("label", n), ("call", n) rel32, ("abs", n) imm32 address."""

    def __init__(self, parts, origin, symbols=None):
        self.parts, self.origin, self.symbols = parts, origin, dict(symbols or {})

    def assemble(self):
        for _ in range(2):
            out = bytearray()
            for part in self.parts:
                if isinstance(part, bytes):
                    out += part
                elif part[0] == "label":
                    self.symbols[part[1]] = self.origin + len(out)
                elif part[0] == "call":
                    target = self.symbols.get(part[1], 0)
                    out += b"\xe8" + struct.pack("<i", target - (self.origin + len(out) + 5))
                elif part[0] == "abs":
                    out += struct.pack("<I", self.symbols.get(part[1], 0))
                elif part[0] == "rip":  # disp32 for an instruction whose remaining length is part[2]
                    target = self.symbols.get(part[1], 0)
                    out += struct.pack("<i", target - (self.origin + len(out) + 4 + part[2]))
        return bytes(out)


def peim_code(data_va):
    """IA32 code: GetVariable(Setup) -> compare byte 0; esi -> helper reads word 2 into PcdSetBool."""
    syms = {"guid": data_va, "name": data_va + 16, "pcd_guid": data_va + 32}
    parts = [
        ("label", "getvar"),
        b"\x55\x8b\xec",                      # push ebp; mov ebp, esp
        b"\x81\xec\x20\x00\x00\x00",          # sub esp, 0x20
        b"\xc7\x45\xf8\x08\x00\x00\x00",      # mov dword [ebp-8], 8 (DataSize)
        b"\x8d\x45\xe0", b"\x50",             # lea eax, [ebp-0x20]; push eax (Data)
        b"\x8d\x4d\xf8", b"\x51",             # lea ecx, [ebp-8]; push ecx (DataSize)
        b"\x6a\x00",                          # push 0 (Attributes)
        b"\x68", ("abs", "guid"),             # push VariableGuid
        b"\x68", ("abs", "name"),             # push VariableName
        b"\xff\x75\x08",                      # push dword [ebp+8] (This)
        b"\x8b\x45\x08", b"\xff\x10",         # mov eax, [ebp+8]; call [eax]
        b"\x83\xc4\x18",                      # add esp, 0x18
        b"\x0f\xb6\x45\xe0",                  # movzx eax, byte [ebp-0x20]   <- offset 0
        b"\x3c\x01",                          # cmp al, 1
        b"\x8d\x75\xe0",                      # lea esi, [ebp-0x20]
        ("call", "helper"),
        b"\x8b\xe5\x5d\xc3",                  # mov esp, ebp; pop ebp; ret
        b"\xcc" * 4,
        ("label", "helper"),
        b"\x55\x8b\xec",
        b"\x0f\xb7\x46\x02",                  # movzx eax, word [esi+2]      <- offset 2
        b"\x50",                              # push eax
        b"\x68" + struct.pack("<I", TOKEN),   # push token
        ("call", "thunk"),
        b"\x83\xc4\x08\x5d\xc3",
        b"\xcc" * 3,
        ("label", "thunk"),
        ("call", "getppi"),
        b"\xff\x74\x24\x08\xff\x74\x24\x08",  # push [esp+8] x2
        b"\xff\x50\x50",                      # call [eax+0x50]  (PCD_PPI.SetBool)
        b"\x59\x59\xc3",
        b"\xcc" * 2,
        ("label", "getppi"),
        b"\x55\x8b\xec",
        b"\x68", ("abs", "pcd_guid"),         # push &gPcdPpiGuid
        b"\x58\x5d\xc3",                      # pop eax; pop ebp; ret
        b"\xcc" * 2,
        ("label", "builder"),
        b"\x55\x8b\xec\x51",                  # push ebp; mov ebp, esp; push ecx
        b"\x8b\x45\x08\x89\x45\xfc",          # mov eax, [ebp+8]; mov [ebp-4], eax
        b"\x8b\x4d\x0c",                      # mov ecx, [ebp+0xc]
        b"\xc7\x01\x24\x49\x4e\x56",          # mov dword [ecx], '$INV'
        b"\xba\x00\x10\x00\x00",              # mov edx, 0x1000
        b"\x8b\x45\xfc\x8a\x40\x01",          # mov eax, [ebp-4]; mov al, [eax+1]   <- id 0x1000, offset 1
        b"\x88\x41\x23",                      # mov [ecx+0x23], al
        b"\xba\x01\x10\x00\x00\x80\xca\x01",  # mov edx, 0x1001; or dl, 1 (2-byte value)
        b"\x8b\x45\xfc\x66\x8b\x40\x02",      # mov eax, [ebp-4]; mov ax, [eax+2]   <- id 0x1001, offset 2
        b"\x66\x89\x41\x27",                  # mov [ecx+0x27], ax
        b"\x8b\xe5\x5d\xc3",
    ]
    return parts, syms


def te_image(varstore_guid):
    """Synthetic IA32 TE PEIM holding peim_code() and its data (GUIDs, variable name)."""
    stripped = 0x120
    hdr_end = 40 + 2 * 40
    code_off = 0x80
    code_rva = code_off - 40 + stripped
    probe = Asm(*peim_code(0)[:1], BASE + code_rva).assemble()  # size the code, then place data after it
    data_off = code_off + ((len(probe) + 15) & ~15)
    data_rva = data_off - 40 + stripped
    data_va = BASE + data_rva
    code_parts, syms = peim_code(data_va)
    code = Asm(code_parts, BASE + code_rva, syms).assemble()
    data = g(varstore_guid) + "Setup".encode("utf-16-le") + b"\0\0" + b"\0" * 4 + g(sd.PCD_PPI_GUID)
    data += b"\0" * (-len(data) % 16)
    header = (b"VZ" + struct.pack("<HBBHIIQ", 0x14C, 2, 0x0B, stripped, code_rva, code_rva, BASE) + b"\0" * 16)
    sec = lambda name, rva, size, raw, chars: name.ljust(8, b"\0") + struct.pack(
        "<IIIIIIHHI", size, rva, size, raw - 40 + stripped, 0, 0, 0, 0, chars)
    header += sec(b".text", code_rva, len(code), code_off, 0x60000020)
    header += sec(b".data", data_rva, len(data), data_off, 0xC0000040)
    body = bytearray(header + b"\0" * (code_off - hdr_end))
    body += code + b"\xcc" * (data_off - code_off - len(code)) + data
    return bytes(body)


def dxe_image(varstore_guid):
    """x64 PE32+: rip-relative GUID reference and a PCD_PROTOCOL GetBool(TOKEN) lookup."""
    text_rva, data_rva = 0x200, 0x400
    syms = {"vs_guid": data_rva, "pcd_guid": data_rva + 16}
    parts = [
        b"\x48\x8d\x15", ("rip", "vs_guid", 0),   # lea rdx, [rip+vs_guid]
        ("call", "getpcd"),
        b"\xb9" + struct.pack("<I", TOKEN),       # mov ecx, TOKEN
        b"\xff\x50\x30",                          # call [rax+0x30] (PCD_PROTOCOL.GetBool)
        b"\xc3", b"\xcc" * 3,
        ("label", "getpcd"),
        b"\x48\x8d\x0d", ("rip", "pcd_guid", 0),  # lea rcx, [rip+pcd_guid]
        b"\x48\x8b\x01\xc3",                      # mov rax, [rcx]; ret
    ]
    code = Asm(parts, text_rva, syms).assemble()
    data = g(varstore_guid) + g(sd.PCD_PROTOCOL_GUID)
    opt = struct.pack("<H", 0x20B) + b"\0" * (0xF0 - 2)
    pe = 0x40
    head = bytearray(b"MZ" + b"\0" * 58 + struct.pack("<I", pe) + b"PE\0\0"
                     + struct.pack("<HHIIIHH", 0x8664, 2, 0, 0, 0, len(opt), 0x22) + opt)
    sec = lambda name, rva, size, chars: name.ljust(8, b"\0") + struct.pack(
        "<IIIIIIHHI", size, rva, size, rva, 0, 0, 0, 0, chars)
    head += sec(b".text", text_rva, len(code), 0x60000020) + sec(b".data", data_rva, len(data), 0xC0000040)
    body = bytes(head) + b"\0" * (text_rva - len(head)) + code + b"\0" * (data_rva - text_rva - len(code)) + data
    return body


def module_file(name_guid, ftype, kind, payload, name):
    return fx.ffs_file(name_guid, ftype, [fx.section(kind, payload),
                                          fx.section(0x15, name.encode("utf-16-le") + b"\0\0")])


def synthetic_image():
    image = bytearray(fx.build_image())
    peim = te_image(fx.VARSTORE_GUID)
    files = [module_file(PEIM_GUID, 0x06, 0x12, peim, "SynthPei"),
             module_file(DXE_GUID, 0x07, 0x10, dxe_image(fx.VARSTORE_GUID), "SynthDxe")]
    image[0x10000:0x18000] = fx.volume(files, 0x8000)
    return bytes(image)


def peim_module():
    return sd.ModuleImage("SynthPei", PEIM_GUID, "te", te_image(fx.VARSTORE_GUID))


def claims(prompt="Level"):
    return {"schema_version": "0.1", "claims_kind": "bc250_setting_claims",
            "sources": [{"id": "synthetic", "kind": "repository", "locator": "synthetic",
                         "revision": "0" * 40, "retrieved": "2026-11-21"}],
            "questions": [{"varstore": "Setup", "offset": 2, "prompt": prompt,
                           "claimed_effects": [{"claim": "synthetic effect", "grade": "source_claimed",
                                                "citations": [{"source_id": "synthetic"}]}],
                           "offset_comparisons": [{"source_id": "synthetic", "varstore": "Setup", "offset": 2,
                                                   "width": 2, "grade": "source_claimed"}],
                           "registry_edges": [], "unknowns": []}]}


class DecoderTests(unittest.TestCase):
    def check(self, hexes, x64=False, **expect):
        ins = sd.decode(bytes.fromhex(hexes), 0, x64)
        self.assertIsNotNone(ins, hexes)
        self.assertEqual(ins.length, len(bytes.fromhex(hexes)), hexes)
        for key, value in expect.items():
            self.assertEqual(getattr(ins, key), value, (hexes, key))
        return ins

    def test_ia32_memory_operands(self):
        ins = self.check("8a8264020000", op=0x8A, reg=0)
        self.assertEqual(ins.mem, {"base": 2, "index": None, "scale": 1, "disp": 0x264})
        self.assertEqual(self.check("0fb6866402000000"[:14], op=0x0FB6).mem["disp"], 0x264)
        self.assertTrue(self.check("668b4210", op=0x8B).opsize16)
        self.assertEqual(self.check("8b4424f8").mem, {"base": 4, "index": None, "scale": 1, "disp": -8})
        self.assertEqual(self.check("8b048510000000").mem["base"], None)

    def test_ia32_immediates_and_branches(self):
        self.assertEqual(self.check("c70224494e56", op=0xC7).imm, sd.INV_SIGNATURE)
        self.assertEqual(self.check("e810000000").target, 0x15)
        self.assertEqual(self.check("74fe").target, 0)
        self.assertEqual(self.check("f6c101").imm, 1)
        self.assertEqual(self.check("f7d0").imm, None)
        self.check("66b80100", imm=1)
        self.check("0f32")
        self.check("0f3a0fc108")

    def test_x64_rex_and_rip_relative(self):
        ins = self.check("488d1510000000", x64=True, op=0x8D)
        self.assertEqual(ins.mem["base"], "rip")
        self.assertTrue(self.check("48b80100000000000000", x64=True).rex_w)
        self.assertEqual(self.check("4c8b4108", x64=True).reg, 8)

    def test_rejects_unsupported_and_truncated(self):
        self.assertIsNone(sd.decode(b"\x0f\x0f\x00", 0))
        self.assertIsNone(sd.decode(b"\x8b\x85\x00", 0))
        self.assertIsNone(sd.decode(b"\x06", 0, x64=True))
        self.assertIsNone(sd.decode(b"\x67\x8b\x00", 0))
        self.assertIsNone(sd.decode(b"\x66" * 15 + b"\x90", 0))


class ModuleTests(unittest.TestCase):
    def test_te_section_map(self):
        mod = peim_module()
        self.assertEqual((mod.arch, mod.kind), ("ia32", "te"))
        start = mod.code_ranges()[0][0]
        self.assertEqual(mod.va_to_off(mod.off_to_va(start)), start)
        self.assertEqual(sd.function_start(mod, start + 20), start)

    def test_rejects_malformed_headers(self):
        with self.assertRaises(sd.ImageError):
            sd.ModuleImage("bad", PEIM_GUID, "te", b"VZ" + b"\0" * 10)
        bad = bytearray(peim_module().data)
        bad[4] = 40  # section count past the payload
        with self.assertRaises(sd.ImageError):
            sd.ModuleImage("bad", PEIM_GUID, "te", bytes(bad))

    def test_getvariable_trace_and_context(self):
        mod = peim_module()
        a = sd.analyze_module(mod, {"Setup": {"guid": fx.VARSTORE_GUID, "size": 8}})
        entry = a["varstores"]["Setup"]
        self.assertEqual(len(entry["getvariable_sites"]), 1)
        self.assertEqual(entry["getvariable_sites"][0]["buffer_frame_offset"], -0x20)
        self.assertEqual(entry["getvariable_sites"][0]["declared_size"], 8)
        reads = {(x["offset"], x["width"]): x for x in entry["accesses"]}
        self.assertEqual(set(reads), {(0, 1), (2, 2)})
        self.assertEqual(reads[(0, 1)]["context"], {"compared_with": 1})
        call = reads[(2, 2)]["context"]["passed_to"]
        self.assertEqual(call["arguments"], [TOKEN, "value"])
        self.assertEqual(call["pcd_ppi"]["member"], "SetBool")
        self.assertEqual(len(reads[(2, 2)]["path"]), 2)  # followed into the helper via esi

    def test_ids_nv_builder(self):
        mod = peim_module()
        a = sd.analyze_module(mod, {"AmdSetup": {"guid": fx.VARSTORE_GUID, "size": 8}})
        self.assertEqual(len(a["ids_nv_builders"]), 1)
        got = [(e["ids_nv_id"], e["offset"], e["width"], e["ids_nv_size_code"]) for e in a["ids_nv_builders"][0]["entries"]]
        self.assertEqual(got, [(0x1000, 1, 1, 0), (0x1001, 2, 2, 1)])

    def test_trace_ignores_unrelated_reads(self):
        mod = peim_module()
        a = sd.analyze_module(mod, {"Setup": {"guid": fx.VARSTORE_GUID, "size": 1}})
        self.assertEqual([x["offset"] for x in a["varstores"]["Setup"]["accesses"]], [0])

    def test_te_as_pe_header_fits(self):
        mod = peim_module()
        pe = sd.te_as_pe(mod.data)
        self.assertEqual(pe[:2], b"MZ")
        self.assertEqual(len(pe), len(mod.data) - 40 + 0x120)


class BuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = synthetic_image()
        cls.doc = sd.build(cls.image, "synthetic.rom", None, claims())

    def test_output_validates(self):
        errors = list(Draft202012Validator(SCHEMA).iter_errors(self.doc))
        self.assertEqual(errors, [], [e.message for e in errors[:3]])
        self.assertEqual(self.doc["evidence"]["origin"], "derived_analysis")
        self.assertIsNone(self.doc["method"]["cross_check"])

    def test_record_links(self):
        (rec,) = self.doc["records"]
        self.assertEqual(rec["question"]["prompt"], "Level")
        self.assertEqual((rec["storage"]["offset"], rec["storage"]["width"]), (2, 2))
        roles = sorted(c["role"] for c in rec["consumers"])
        self.assertEqual(roles, ["direct_read", "pcd_consumer"])
        dxe = next(c for c in rec["consumers"] if c["role"] == "pcd_consumer")
        self.assertEqual((dxe["module"], dxe["pcd_token"], dxe["pcd_call"]["member"]), ("SynthDxe", TOKEN, "GetBool"))
        self.assertTrue(rec["offset_comparisons"][0]["agrees"])
        self.assertEqual(rec["effect_grade"], "source_claimed")
        self.assertFalse(rec["workbench"]["may_change_simulated_state"])
        self.assertTrue(any("SynthDxe" in u for u in rec["unknowns"]))

    def test_explicit_and_all_selection(self):
        doc = sd.build(self.image, "synthetic.rom", [("Setup", 0)])
        (rec,) = doc["records"]
        self.assertEqual(rec["consumers"][0]["context"], {"compared_with": 1})
        self.assertEqual(rec["effect_grade"], "hypothesis")
        everything = sd.build(self.image, "synthetic.rom", "all")
        self.assertEqual(sorted(r["storage"]["offset"] for r in everything["records"]), [0, 2, 4])
        self.assertEqual([c for c in everything["records"][2]["consumers"]], [])

    def test_prompt_mismatch_drops_claims(self):
        doc = sd.build(self.image, "synthetic.rom", None, claims(prompt="Not this"))
        (rec,) = doc["records"]
        self.assertEqual((rec["claimed_effects"], rec["offset_comparisons"]), ([], []))
        self.assertTrue(any("Not this" in u for u in rec["unknowns"]))

    def test_cli_writes_new_file_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "img.rom", Path(tmp) / "deps.json"
            src.write_bytes(self.image)
            self.assertEqual(sd.main([str(src), "--question", "Setup:2", "--output", str(out)]), 0)
            self.assertEqual(json.loads(out.read_text())["records"][0]["storage"]["offset"], 2)
            with self.assertRaises(FileExistsError):
                sd.main([str(src), "--question", "Setup:2", "--output", str(out)])


class ContractTests(unittest.TestCase):
    def test_schema_and_claims_file(self):
        Draft202012Validator.check_schema(SCHEMA)
        validator = Draft202012Validator({**SCHEMA["$defs"]["claims_document"], "$defs": SCHEMA["$defs"]})
        errors = list(validator.iter_errors(CLAIMS))
        self.assertEqual(errors, [], [e.message for e in errors[:3]])
        ids = {s["id"] for s in CLAIMS["sources"]}
        for q in CLAIMS["questions"]:
            for effect in q["claimed_effects"]:
                self.assertTrue({c["source_id"] for c in effect["citations"]} <= ids)
                self.assertNotEqual(effect["grade"], "measured", "no board measurement exists yet")
            for cmp_ in q["offset_comparisons"]:
                self.assertIn(cmp_["source_id"], ids)

    def test_unmeasured_link_cannot_change_simulated_state(self):
        doc = sd.build(synthetic_image(), "synthetic.rom", [("Setup", 2)])
        doc["records"][0]["workbench"]["may_change_simulated_state"] = True
        self.assertTrue(list(Draft202012Validator(SCHEMA).iter_errors(doc)))

    def test_tool_is_static_only(self):
        src = (ROOT / "tools/setting_deps.py").read_text(encoding="utf-8")
        for forbidden in ("ctypes", "mmap", "/dev/", "flashrom", "socket", "urllib"):
            self.assertNotIn(forbidden, src)


if __name__ == "__main__":
    unittest.main()
