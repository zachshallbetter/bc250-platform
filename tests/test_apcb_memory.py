"""APCB decoder and memory-configuration model tests (CAP-022). Synthetic data only."""
import copy
import importlib.util
import json
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("apcb_decode", ROOT / "tools/apcb_decode.py")
ad = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ad)
spec = importlib.util.spec_from_file_location("abl_readers", ROOT / "tools/abl_readers.py")
ar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ar)
spec = importlib.util.spec_from_file_location("apcb_consumers", ROOT / "tools/apcb_consumers.py")
ac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ac)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import apcb_fixture as fx  # noqa: E402
import firmware_fixture  # noqa: E402

SCHEMA = json.loads((ROOT / "schemas/memory-config.schema.json").read_text(encoding="utf-8"))
MODEL = json.loads((ROOT / "research/firmware/memory-config.json").read_text(encoding="utf-8"))
# Which source kinds may carry each grade.
GRADE_KINDS = {"decoded": {"project_tool"}, "code_found": {"project_tool"}, "hypothesis": {"project_record"},
               "documented": {"public_code", "public_documentation", "project_record"},
               "source_claimed": {"community_tool", "community_documentation", "project_record"}}


def all_claims(node):
    if isinstance(node, dict):
        if {"source", "grade", "statement"} <= node.keys():
            yield node
        for value in node.values():
            yield from all_claims(value)
    elif isinstance(node, list):
        for value in node:
            yield from all_claims(value)


def errors(doc):
    return [e.message for e in Draft202012Validator(SCHEMA).iter_errors(doc)]


class DecoderTests(unittest.TestCase):
    def test_decodes_groups_entries_and_parameters(self):
        blob = fx.build_apcb()
        out = ad.decode_apcb(blob, base_offset=0x1000)
        self.assertEqual(out["status"], "decoded")
        self.assertTrue(out["header"]["checksum_valid"])
        self.assertEqual([g["source_name"] for g in out["groups"]], ["Memory", "Cbs"])
        params_entry, struct_entry = out["groups"][0]["entries"]
        self.assertEqual((params_entry["source_name"], params_entry["format_basis"]), ("Parameters", "source_entry_id"))
        got = [(p["token"], p["size"], p["value"]) for p in params_entry["parameters"]]
        self.assertEqual(got, list(fx.MEMORY_PARAMS))
        first = params_entry["parameters"][0]
        self.assertEqual(first["source_name"], "MemClockValue")
        self.assertEqual(first["attribute_offset"], 0x1000 + params_entry["apcb_offset"] + 0x10)
        value_at = first["value_offset"] - 0x1000
        self.assertEqual(blob[value_at], 0x00)
        last = params_entry["parameters"][-1]
        self.assertEqual(int.from_bytes(blob[last["value_offset"] - 0x1000:][:8], "little"), 0x1122334455667788)
        self.assertEqual((struct_entry["source_name"], struct_entry["status"]), ("DimmInfoSmbus", "UNKNOWN"))

    def test_unnamed_entry_is_decoded_only_as_an_exact_parameter_list(self):
        out = ad.decode_apcb(fx.build_apcb())
        (cbs,) = out["groups"][1]["entries"]
        self.assertEqual((cbs["source_name"], cbs["format_basis"], cbs["status"]), ("UNKNOWN", "structure_only", "decoded"))
        self.assertEqual([p["source_name"] for p in cbs["parameters"]], ["Cbs14", "UNKNOWN"])
        junk = fx.group(b"CBSG", fx.CBS_GROUP, [fx.entry(fx.CBS_GROUP, 0x0F, b"\x01\x02\x03\x04" * 5)])
        (entry,) = ad.decode_apcb(fx.build_apcb([junk]))["groups"][0]["entries"]
        self.assertEqual((entry["format"], entry["status"]), ("UNKNOWN", "UNKNOWN"))

    def test_failures_are_recorded_as_unknown(self):
        self.assertEqual(ad.decode_apcb(b"NOPE" + b"\0" * 60)["status"], "UNKNOWN")
        unterminated = fx.entry(fx.MEMORY_GROUP, 0x08, struct.pack("<I", fx.attribute(0x0705, 1)) + b"\0")
        out = ad.decode_apcb(fx.build_apcb([fx.group(b"MEMG", fx.MEMORY_GROUP, [unterminated])]))
        (entry,) = out["groups"][0]["entries"]
        self.assertEqual(entry["status"], "UNKNOWN")
        self.assertIn("terminator", entry["reason"])
        odd_size = fx.entry(fx.MEMORY_GROUP, 0x08, fx.parameter_body(((0x0705, 3, 1),)))
        (entry,) = ad.decode_apcb(fx.build_apcb([fx.group(b"MEMG", fx.MEMORY_GROUP, [odd_size])]))["groups"][0]["entries"]
        self.assertEqual(entry["parameters"][0]["status"], "UNKNOWN")
        broken = bytearray(fx.build_apcb())
        struct.pack_into("<I", broken, 0x20 + 12, 0x7FFFFFFF)  # first group's size
        out = ad.decode_apcb(bytes(broken))
        self.assertEqual((out["status"], out["groups"][0]["status"]), ("UNKNOWN", "UNKNOWN"))
        self.assertFalse(out["header"]["checksum_valid"])

    def test_fixed_layout_entries_decode_or_say_why_not(self):
        ext = struct.pack("<B3x6IB3x", 1, 0x84, 0x80, 4, 4, 6, 6, 0)
        dimm = bytes([1, 0, 0, 0, 0xA0, 0xFF, 0xFF, 0xFF, 1, 0, 1, 0, 0xA2, 0xFF, 0xFF, 0xFF])
        naples = bytes([0, 0, 0, 0]) + struct.pack("<I", 0x80) + bytes([1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        newer = bytes([1, 0, 0, 0, 0, 0, 0, 0]) + bytes(12)
        memory = fx.group(b"MEMG", fx.MEMORY_GROUP, [fx.entry(fx.MEMORY_GROUP, 0x53, ext), fx.entry(fx.MEMORY_GROUP, 0x31, dimm),
                                                       fx.entry(fx.MEMORY_GROUP, 0x50, naples), fx.entry(fx.MEMORY_GROUP, 0x50, newer),
                                                       fx.entry(fx.MEMORY_GROUP, 0x52, bytes(108))])
        odd = fx.group(b"UNKN", 0x0B07, [fx.entry(0x0B07, 0xFFFF, bytes(8), context_type=3)])
        out = ad.decode_apcb(fx.build_apcb([memory, odd]))
        ext_e, dimm_e, naples_e, newer_e, error_e = out["groups"][0]["entries"]
        self.assertEqual((ext_e["format"], ext_e["fields"]["input_port"], ext_e["fields"]["output_port_type"]), ("struct", 0x84, 6))
        self.assertEqual([d["dimm_smbus_address"] for d in dimm_e["fields"]], [0xA0, 0xA2])
        self.assertEqual((naples_e["fields"]["abl_console_port"], naples_e["fields"]["enable_mem_flow_logging"]), (0x80, 1))
        self.assertIn("Naples", naples_e["layout"])
        self.assertEqual(newer_e["status"], "UNKNOWN")
        self.assertIn("112", error_e["reason"])
        group = out["groups"][1]
        self.assertIn("not defined by the source", group["reason"])
        self.assertIn("context type 3", group["entries"][0]["reason"])

    def test_image_slots_come_from_the_bios_directory(self):
        result = ad.decode_image(firmware_fixture.build_image())
        (slot,) = result["slots"]                   # the synthetic $BHD has APCB but no 0x63
        self.assertEqual((slot["type"], slot["offset"]), (0x60, 0x23100))
        self.assertEqual(slot["apcb"]["status"], "UNKNOWN")  # 'APCB' followed by zeros: header size 0

    def test_cli_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "image.rom"
            out = Path(directory) / "apcb.json"
            image.write_bytes(firmware_fixture.build_image())
            self.assertEqual(ad.main([str(image), "--output", str(out)]), 0)
            with self.assertRaises(FileExistsError):
                ad.main([str(image), "--output", str(out)])


class FakeModule:
    """A flat x64 code buffer standing in for a PE image (offset == virtual address)."""
    x64 = True

    def __init__(self, data):
        self.data = data

    def code_ranges(self):
        return [(0, len(self.data))]

    def code_end(self, off):
        return len(self.data)

    def in_code(self, off):
        return True

    def off_to_va(self, off):
        return off

    def va_to_off(self, va):
        return va if 0 <= va < len(self.data) else None


# Hand-assembled x64, mimicking only the shapes the tracer looks for. Attribute builder: token 5
# (1 byte) gated on [r8+0x10] != dil, then token 0x30 (2 bytes) always, written with AND/OR on [rdx].
ATTRIBUTE_BUILDER = bytes.fromhex(
    "40b703" "4138b810000000" "740a" "c60201" "8b02" "25ff0500ff" "0d00050000" "8902" "4903d2"
    "c60201" "8122ff3020ff" "810a00302000" "4903d2" "c3")
VALUE_BUILDER = bytes.fromhex("418a8010000000" "8802" "4903d3" "66418b8020000000" "668902" "c3")
# One case of a parameter-type switch: ebp = first token, eax = group, r12d = limit, r13d = rbp + 0x1b.
LIBRARY_CASE = bytes.fromhex("83ff08" "7f10" "bd01070000" "b804170000" "41bcff170000" "448d6d1b" "eb00" "c3")


class TracerTests(unittest.TestCase):
    def test_attribute_and_value_builders(self):
        words, err = ac.attribute_words(FakeModule(ATTRIBUTE_BUILDER), 0)
        self.assertIsNone(err)
        self.assertEqual(words, [(0x10, 0x05, 1), (None, 0x30, 2)])
        values, _ = ac.value_sources(FakeModule(VALUE_BUILDER), 0)
        self.assertEqual(values, [(0x10, 1), (0x20, 2)])

    def test_library_switch_case_and_type_rule(self):
        self.assertEqual(ac.library_ranges(FakeModule(LIBRARY_CASE)),
                         [{"group": 0x1704, "first_token": 0x701, "last_token": 0x71C, "token_limit": 0x17FF}])
        data = bytearray(64)
        data[0x10:0x18] = (0x20).to_bytes(8, "little")            # interface member +0x10 -> 0x20
        data[0x20:0x27] = bytes.fromhex("83e202" "83c20d" "c3")   # and edx, 2; add edx, 0xd
        self.assertEqual(ac.member_type_rule(FakeModule(bytes(data)), 0),
                         {"member_offset": 0x20, "base": 0x0D, "flag_increment": 2})

    def test_no_library_means_unknown(self):
        result = ac.trace(firmware_fixture.build_image())
        self.assertEqual((result["status"], result["writers"]), ("UNKNOWN", []))


def thumb_bl(at, target):
    """Hand-encoded Thumb-2 ``bl target`` placed at offset ``at``."""
    off = target - (at + 4)
    s = 1 if off < 0 else 0
    off &= (1 << 25) - 1
    i1, i2 = off >> 23 & 1, off >> 22 & 1
    j1, j2 = (1 - i1) ^ s, (1 - i2) ^ s
    return struct.pack("<HH", 0xF000 | s << 10 | off >> 12 & 0x3FF, 0xD000 | j1 << 13 | j2 << 11 | off >> 1 & 0x7FF)


def synthetic_abl():
    """Thumb plaintext: a getter whose callee holds the APCB group ids and 0x1fff, and three callers."""
    code = bytearray(0x400)
    walker = 0x200
    for n, value in enumerate(ar.GROUP_IDS + (ar.TERMINATOR,)):
        code[walker + 4 * n:walker + 4 * n + 4] = ar.movw_r0(value)
    getter = 0x100
    code[getter:getter + 4] = ar.movw_r0(0x1FFE)
    code[getter + 4:getter + 8] = thumb_bl(getter + 4, walker)
    sites = [(0x10, 0x070B, b"\x02\x21"),      # movw r0,#0x70b; movs r1,#2; bl getter   -> code_found
             (0x20, 0x0712, b"\x02\x20"),      # movw r0,#0x712; movs r0,#2; bl getter   -> r0 overwritten
             (0x30, 0x0002, b"\x02\x21")]      # movs r0,#2; movs r1,#2; bl getter        -> small token
    for at, token, middle in sites:
        load = ar.movw_r0(token) if token >= 0x100 else ar.movs_r0(token)
        code[at:at + len(load)] = load
        code[at + len(load):at + len(load) + 2] = middle
        code[at + len(load) + 2:at + len(load) + 6] = thumb_bl(at + len(load) + 2, getter)
    return bytes(code), getter


class AblReaderTests(unittest.TestCase):
    def test_sites_are_graded_by_r0_and_token_size(self):
        code, getter = synthetic_abl()
        self.assertTrue(ar.verify_getter(code, getter)["verified"])
        (site,) = ar.call_sites(code, 0x070B)
        self.assertEqual((site[0], site[2], site[3]), (0x10, getter, True))
        (clobbered,) = ar.call_sites(code, 0x0712)
        self.assertFalse(clobbered[3])
        self.assertTrue(any(s[2] == getter for s in ar.call_sites(code, 0x0002)))

    def test_bodies_are_opened_in_memory_or_left_closed(self):
        import zlib
        plain = b"\x70\x47" * 64
        packed = zlib.compress(plain)
        header = bytearray(0x100)
        struct.pack_into("<I", header, 0x50, len(plain))
        struct.pack_into("<I", header, 0x54, len(packed))
        image = bytes(header) + packed
        entry = {"content_status": "hashed", "offset": 0, "size": len(image),
                 "header": {"status": "parsed", "encrypted": False, "compressed": True, "size_signed": len(packed)}}
        body, status, _ = ar.open_body(image, entry)
        self.assertEqual((body, status), (plain, "decompressed"))
        entry["header"]["encrypted"] = True
        self.assertEqual(ar.open_body(image, entry)[:2], (None, "encrypted"))
        entry["header"]["encrypted"] = False
        struct.pack_into("<I", header, 0x50, len(plain) + 1)
        self.assertEqual(ar.open_body(bytes(header) + packed, entry)[1], "UNKNOWN")


class ModelTests(unittest.TestCase):
    def test_schema_is_valid_and_model_conforms(self):
        Draft202012Validator.check_schema(SCHEMA)
        self.assertEqual(errors(MODEL), [])

    def test_every_claim_cites_a_known_source_with_an_allowed_grade(self):
        kinds = {name: source["kind"] for name, source in MODEL["sources"].items()}
        claims = list(all_claims(MODEL))
        self.assertGreater(len(claims), 100)
        for claim in claims:
            with self.subTest(claim=claim["statement"][:60]):
                self.assertIn(kinds[claim["source"]], GRADE_KINDS[claim["grade"]])
                if claim["grade"] == "hypothesis":
                    self.assertEqual(claim["source"], "this-model")
                if claim["grade"] == "decoded":
                    self.assertEqual(claim["source"], "apcb-decode")
                if claim["grade"] == "code_found":
                    self.assertIn(claim["source"], ("apcb-consumers", "abl-readers"))

    def test_no_training_outcome_is_claimed(self):
        fields = {f["id"]: f for f in MODEL["memory"]}
        self.assertIs(MODEL["training_outcome_observed"], False)
        self.assertEqual(fields["memory.training.outcome"]["status"], "UNKNOWN")
        broken = copy.deepcopy(MODEL)
        broken["training_outcome_observed"] = True
        self.assertTrue(errors(broken))
        broken = copy.deepcopy(MODEL)
        next(f for f in broken["memory"] if f["id"] == "memory.training.outcome").update(value="passed")
        self.assertTrue(errors(broken))
        broken = copy.deepcopy(MODEL)
        broken["memory"][0]["value"] = None          # 'known' needs a value
        self.assertTrue(errors(broken))

    def test_fields_and_layout_are_consistent(self):
        params = {p["id"]: p for p in MODEL["parameters"]}
        for field in MODEL["memory"]:
            for pid in field.get("parameters", []):
                self.assertIn(pid, params, field["id"])
        clock = next(f for f in MODEL["memory"] if f["id"] == "memory.clock")
        self.assertTrue(all(params[p]["value"] == clock["value"] for p in clock["parameters"]))
        listed = sum(e["parameter_count"] for g in MODEL["apcb_layout"]["groups"] for e in g["entries"])
        self.assertEqual(listed, len(params) + sum(w["parameter_count"] for w in MODEL["cbs_parameter_lists"]))
        image = MODEL["images"][0]
        for p in params.values():
            self.assertTrue(image["apcb_offset"] <= p["image_offset"] < image["apcb_offset"] + image["apcb_size"])
        for withheld in MODEL["cbs_parameter_lists"]:
            self.assertEqual(len(withheld["tokens"]), withheld["parameter_count"])
            self.assertTrue(all("value" not in t for t in withheld["tokens"]))
        broken = copy.deepcopy(MODEL)
        broken["cbs_parameter_lists"][0]["tokens"][0]["value"] = 1
        self.assertTrue(errors(broken))

    def test_consumer_links_are_graded_and_explained(self):
        statuses = {p["consumer"]["status"] for p in MODEL["parameters"]}
        self.assertLessEqual(statuses, {"code_found", "inferred", "source_claimed", "UNKNOWN"})
        for p in MODEL["parameters"]:
            consumer = p["consumer"]
            if consumer["status"] == "UNKNOWN":
                self.assertTrue(consumer["reason"])
            if consumer["status"] == "code_found":
                self.assertEqual(p["group"], "CBSG")
                self.assertIn("code_found", {c["grade"] for c in consumer["claims"]})
        broken = copy.deepcopy(MODEL)
        next(p for p in broken["parameters"] if p["consumer"]["status"] == "UNKNOWN")["consumer"].pop("reason")
        self.assertTrue(errors(broken))
        writers = {w["entry_type"]: w for w in MODEL["apcb_writers"]}
        self.assertEqual(set(writers), {0x0D, 0x0F})
        (withheld,) = MODEL["cbs_parameter_lists"]
        self.assertEqual(writers[0x0F]["tokens_always"], withheld["parameter_count"])
        self.assertTrue(all(t["written"] == "always" and t["setup_question"] for t in withheld["tokens"]))
        present = {(0x0F, t["token"]) for t in withheld["tokens"]} | \
            {(0x0D, p["token"]) for p in MODEL["parameters"] if p["group"] == "CBSG"}
        self.assertTrue(all((t["entry_type"], t["token"]) not in present for t in MODEL["setup_only_tokens"]))
        self.assertEqual(len(MODEL["setup_only_tokens"]),
                         sum(w["tokens_when_not_auto"] for w in writers.values()))

    def test_readers_are_graded_and_explained(self):
        for p in MODEL["parameters"]:
            reader = p["reader"]
            if reader["status"] == "UNKNOWN":
                self.assertTrue(reader["reason"])
                self.assertEqual(reader["sites"], [])
            if reader["status"] == "code_found":
                self.assertIn("code_found", {s["grade"] for s in reader["sites"]})
            if p["token"] < 0x100 and p["group"] != "CBSG":
                self.assertNotEqual(reader["status"], "code_found")
        self.assertTrue(all(not a["header"]["encrypted"] for a in MODEL["abl_inventory"]))
        self.assertTrue(all(a["getter"]["verified"] for a in MODEL["abl_inventory"] if a["getter"]))
        broken = copy.deepcopy(MODEL)
        next(p for p in broken["parameters"] if p["reader"]["status"] == "UNKNOWN")["reader"].pop("reason")
        self.assertTrue(errors(broken))
        self.assertNotIn("plaintext", json.dumps(MODEL["abl_inventory"]).replace("plaintext_size", "").replace("plaintext_sha256", ""))

    def test_name_conflicts_are_flagged_not_trusted(self):
        conflicts = {p["token"] for p in MODEL["parameters"] if p["name_fit"] == "conflicts"}
        self.assertEqual(conflicts, {0x070B, 0x0712, 0x0717})
        self.assertIn("naples-token-names", {d["id"] for d in MODEL["disagreements"]})

    @unittest.skipUnless(os.environ.get("BC250_FIRMWARE_DUMPS"), "private firmware-dumps not available")
    def test_model_matches_private_decode(self):
        dumps = Path(os.environ["BC250_FIRMWARE_DUMPS"])
        for image in MODEL["images"]:
            rom = dumps / "roms" / {"stock-p3.00": "BC250_3.00.ROM",
                                    "chipset-menu-p3.00": "BC250_3.00_CHIPSETMENU.ROM"}[image["label"]]
            data = rom.read_bytes()
            self.assertEqual(ad.sha256(data), image["sha256"])
            apcb = ad.decode_apcb(data[image["apcb_offset"]:image["apcb_offset"] + 0x2000], image["apcb_offset"])
            self.assertEqual(apcb["sha256"], image["apcb_sha256"])
            decoded = {(e["entry_id"], p["token"], p["value_offset"]): p["value"]
                       for g in apcb["groups"] for e in g["entries"] for p in e.get("parameters", [])}
            for p in MODEL["parameters"]:
                self.assertEqual(decoded[(p["entry_id"], p["token"], p["image_offset"])], p["value"], p["id"])
            traced = ac.trace(data)
            self.assertEqual(traced["status"], "code_found")
            links = {(w["entry_type"], t["token"]): (t["varstore_offset"], t["written"])
                     for w in traced["writers"] for t in w["tokens"]}
            for t in MODEL["cbs_parameter_lists"][0]["tokens"]:
                self.assertEqual(links[(0x0F, t["token"])], (t["varstore_offset"], t["written"]))
            for t in MODEL["setup_only_tokens"]:
                self.assertEqual(links[(t["entry_type"], t["token"])], (t["varstore_offset"], t["written"]))
            tokens = {p["token"]: p["group"] for p in MODEL["parameters"] if p["group"] != "CBSG"}
            searched = ar.search(data, tokens)
            got = {(x["type"], s["token"], s["load_offset"], s["grade"]) for x in searched["abls"] for s in x["sites"]}
            want = {(s["abl_type"], p["token"], s["load_offset"], s["grade"]) for p in MODEL["parameters"]
                    for s in p["reader"]["sites"]}
            self.assertEqual(got, want)
            self.assertEqual([(x["type"], x.get("plaintext_sha256")) for x in searched["abls"]],
                             [(a["type"], a.get("plaintext_sha256")) for a in MODEL["abl_inventory"]])


if __name__ == "__main__":
    unittest.main()
