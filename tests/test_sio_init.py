"""Super I/O init recovery tests on wholly synthetic code; no vendor firmware is included."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("sio_init", ROOT / "tools/sio_init.py")
si = importlib.util.module_from_spec(spec)
spec.loader.exec_module(si)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sio_fixture as fx  # noqa: E402

SCHEMA = json.loads((ROOT / "schemas/sio-init.schema.json").read_text(encoding="utf-8"))


def fields(rec):
    return {k: rec.get(k) for k in ("kind", "ldn", "register", "page", "index", "value") if k in rec}


class DecoderTests(unittest.TestCase):
    def test_lengths_of_mixed_instructions(self):
        cases = [
            (32, "0fb751fd", 4), (32, "8a4424 0c", 4), (32, "6a2e", 2), (32, "b920 0a0000", 5),
            (32, "66 89 15 90300ae0", 7), (32, "69c066010000", 6), (32, "f6c104", 3),
            (64, "48 b8 1122334455667788", 10), (64, "41 88 ca", 3), (64, "8a05 d5020000", 6),
            (64, "0f b6 45 0c", 4), (64, "48 8b 4424 30", 5), (64, "c5f877", 3),
        ]
        for bits, hexcode, length in cases:
            code = bytes.fromhex(hexcode.replace(" ", ""))
            insn = si.decode(code, 0, 0, bits)
            self.assertIsNotNone(insn, hexcode)
            self.assertEqual(insn.length, length, hexcode)

    def test_truncated_instruction_is_not_decoded(self):
        self.assertIsNone(si.decode(b"\xb8\x01\x02", 0, 0, 32))

    def test_constant_tracking_resets_at_branch_targets(self):
        # mov edx, 0x2e; jmp L; L: out dx, al -> port unknown at the branch target.
        code = bytes.fromhex("ba2e000000" "eb00" "ee" "c3")
        img = {"bits": 32, "base": 0, "entry": 0, "data": code,
               "sections": [{"va": 0, "size": len(code), "raw": 0, "exec": True}]}
        _, functions, _ = si.trace(img)
        outs = [e for evs in functions.values() for e in evs if e["kind"] == "out"]
        self.assertEqual([o["port"] for o in outs], [None])


class ModuleTests(unittest.TestCase):
    def analyze(self, payload, kind, name, hwm=None):
        return si.analyze_module(name, fx.PEI_GUID, kind, payload, b"", 0, True, hwm)

    def test_init_table_replay_and_hwm_base(self):
        img, meta, ops, tables, hwm = self.analyze(fx.pei_module(), "te", "NCT6686DPeiInit")
        self.assertEqual(meta["bits"], 32)
        self.assertEqual(len(tables), 1)
        self.assertEqual(len(tables[0]["entries"]), len(fx.INIT_TABLE))
        self.assertEqual(hwm, fx.HWM)
        recs = si.build_records(img, meta, ops, [], {})
        table = [fields(r) for r in recs if r["via"] == "table" and r["kind"] == "sio_config_write"]
        self.assertIn({"kind": "sio_config_write", "ldn": 0x0B, "register": 0x60, "value": 0x0A}, table)
        self.assertIn({"kind": "sio_config_write", "ldn": 0x0B, "register": 0x30, "value": 0x01}, table)
        masked = next(r for r in recs if r.get("register") == 0x2A)
        self.assertEqual((masked["value"], masked["mask"]), (None, {"and": 0xF0, "or": 0x03}))
        self.assertEqual(masked["evidence_grade"], "code_found")

    def test_helper_call_binds_immediate_arguments(self):
        img, meta, ops, _, _ = self.analyze(fx.pei_module(), "te", "NCT6686DPeiInit")
        recs = si.build_records(img, meta, ops, [], {})
        ec = [r for r in recs if r["kind"] == "ec_write"]
        self.assertEqual([fields(r) for r in ec],
                         [{"kind": "ec_write", "page": 0x0B, "index": 0x10, "value": 0x55}])
        self.assertEqual((ec[0]["via"], ec[0]["evidence_grade"]), ("helper_call", "inferred"))

    def test_direct_config_writes_are_code_found(self):
        img, meta, ops, _, _ = self.analyze(fx.pei_module(), "te", "NCT6686DPeiInit")
        recs = si.build_records(img, meta, ops, [], {})
        direct = [r for r in recs if r["via"] == "direct" and r["kind"] == "sio_config_write"]
        self.assertEqual([fields(r) for r in direct],
                         [{"kind": "sio_config_write", "ldn": 8, "register": 0xF5, "value": 0x40}])
        self.assertTrue(all(r["evidence_grade"] == "code_found" for r in direct))

    def test_x64_register_arguments(self):
        img, meta, ops, _, _ = self.analyze(fx.dxe_module(), "pe32", "FanTuningDxe", fx.HWM)
        self.assertEqual(meta["bits"], 64)
        recs = si.build_records(img, meta, ops, [], {})
        self.assertEqual([fields(r) for r in recs if r["kind"] == "ec_write"],
                         [{"kind": "ec_write", "page": 0x0C, "index": 0x22, "value": 0x5A}])

    def test_fan_table_and_setup_selection(self):
        img = si.load_image(fx.fan_module(), "te")
        insns, _, _ = si.trace(img)
        tables = si.find_fan_tables(img, insns, setup_size=0x40)
        self.assertEqual(len(tables), 1)
        self.assertEqual((tables[0]["stride"], tables[0]["count"]), (0x21, 2))
        questions = {fx.SETUP_SELECTOR: [{"question_id": 1, "prompt": "Synthetic fan setting",
                                          "varstore": "Setup", "offset": fx.SETUP_SELECTOR,
                                          "form_id": 7}]}
        setup = bytearray(0x40)
        setup[fx.SETUP_SELECTOR] = 2          # preset 1
        setup[fx.SETUP_MODE] = 1              # second preset table
        meta = {"name": "FanTuningPei", "payload_image_offset": None}
        recs = si.build_records(img, meta, [], tables, questions, bytes(setup))
        self.assertEqual([r["fan"] for r in recs], [0, 1])
        eff = recs[0]["effective_with_stored_setup"]
        self.assertEqual((eff["preset_table"], eff["preset"]), (1, 1))
        self.assertEqual(eff["temperature_points"], fx.FAN_PRESETS_B[1][:5])
        self.assertEqual(eff["duty_points_percent"], fx.FAN_PRESETS_B[1][5:9])
        setup[fx.SETUP_SELECTOR] = 0          # custom curve from the Setup bytes
        setup[fx.SETUP_SELECTOR + 2:fx.SETUP_SELECTOR + 11] = bytes(range(1, 10))
        custom = si.build_records(img, meta, [], tables, questions, bytes(setup))[0]
        self.assertEqual(custom["effective_with_stored_setup"]["temperature_points"], [1, 2, 3, 4, 5])
        self.assertEqual(recs[0]["setup"]["selector"][0]["question_id"], 1)
        self.assertTrue(all(r["evidence_grade"] == "inferred" for r in recs))


    def test_x64_fan_table_from_global_stores(self):
        img = si.load_image(fx.dxe_module(), "pe32")
        insns, _, _ = si.trace(img)
        tables = si.find_fan_tables(img, insns, setup_size=0x40)
        self.assertEqual([(t["stride"], t["count"]) for t in tables], [(0x31, 2)])
        entry = tables[0]["entries"][1]
        self.assertEqual((entry["fan"], entry["selector_offset"], entry["mode_offset"]),
                         (1, fx.SETUP_SELECTOR, fx.SETUP_MODE))
        presets = si.decode_presets(img, entry["preset_tables"][0])
        self.assertEqual(presets[3]["duty_points_percent"], fx.FAN_PRESETS_A[3][5:9])


class ImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = si.recover(fx.build_image(), "synthetic-sio.rom")
        for n, rec in enumerate(cls.doc["records"]):
            rec.setdefault("id", f"sio-{n:04d}")

    def test_conforms_to_schema(self):
        Draft202012Validator.check_schema(SCHEMA)
        errors = list(Draft202012Validator(SCHEMA).iter_errors(self.doc))
        self.assertEqual(errors, [], [e.message for e in errors[:3]])

    def test_modules_and_cross_module_hwm_base(self):
        names = [m["name"] for m in self.doc["modules"]]
        self.assertEqual(names, ["NCT6686DPeiInit", "FanTuningDxe"])
        self.assertEqual(self.doc["target"]["hwm_base"], fx.HWM)
        self.assertEqual(self.doc["target"]["config_ports"], [0x2E, 0x2F])
        self.assertIn("SioDxeInit", self.doc["missing_modules"])
        self.assertTrue(self.doc["target"]["sio_program"].startswith("UNKNOWN"))
        dxe = [fields(r) for r in self.doc["records"]
               if r["module"] == "FanTuningDxe" and r["kind"] != "fan_channel_table"]
        self.assertEqual(dxe, [{"kind": "ec_write", "page": 0x0C, "index": 0x22, "value": 0x5A}])

    def test_uncompressed_payload_has_image_offsets(self):
        pei = next(m for m in self.doc["modules"] if m["name"] == "NCT6686DPeiInit")
        self.assertIsNotNone(pei["payload_image_offset"])
        image = fx.build_image()
        for rec in self.doc["records"]:
            loc = rec["location"]
            if rec["module"] == "NCT6686DPeiInit" and rec["via"] == "table":
                port = int.from_bytes(image[loc["image_offset"]:loc["image_offset"] + 2], "little")
                self.assertEqual(port, rec["port"])

    def test_refuses_partial_images(self):
        with self.assertRaises(si.bp.ImageError):
            si.recover(b"\0" * 1000, "partial.rom")

    def test_records_are_unverified_and_carry_limits(self):
        self.assertEqual(self.doc["evidence"]["verification"], "unverified")
        self.assertTrue(any("not safe operating limits" in x for x in self.doc["limitations"]))


if __name__ == "__main__":
    unittest.main()
