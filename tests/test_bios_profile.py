"""Firmware profiler tests on a wholly synthetic image; no vendor firmware is included."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bios_profile", ROOT / "tools/bios_profile.py")
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import firmware_fixture as fx  # noqa: E402

SCHEMA = json.loads((ROOT / "schemas/bios-profile.schema.json").read_text(encoding="utf-8"))
SERVER_FIXTURES = ROOT / "apps/bc250-cloud/python/fixtures/firmware"
BUNDLED_PROFILES = ROOT / "apps/bc250-cloud/python/profiles"
# Compressed bytes (and so image/module hashes) depend on the local liblzma build;
# everything the simulator consumes must not.
SEMANTIC_KEYS = ("setup_menus", "top_level_tabs", "nvram", "default_consistency", "label", "amd_layout")


def stock():
    return bp.profile_bytes(fx.build_image(), "synthetic-stock.rom", "synthetic-stock")


def modified(base):
    return bp.profile_bytes(fx.build_image(True), "synthetic-modified.rom", "synthetic-modified", base)


def assert_public_export(case, doc):
    errors = list(Draft202012Validator(SCHEMA).iter_errors(doc))
    case.assertEqual(errors, [], [e.message for e in errors[:3]])
    case.assertEqual(doc["export"]["kind"], "workbench")
    nvram = doc["nvram"]
    case.assertEqual((nvram["variable_inventory"], nvram["defaults"]), ([], {}))
    for var in nvram["current"].values():
        case.assertEqual(var["provenance"], "reconstructed_from_ifr_defaults")


class BiosProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = stock()
        cls.modified = modified(cls.stock)

    def test_profiles_conform_to_schema(self):
        Draft202012Validator.check_schema(SCHEMA)
        for doc in (self.stock, self.modified):
            errors = list(Draft202012Validator(SCHEMA).iter_errors(doc))
            self.assertEqual(errors, [], [e.message for e in errors[:3]])

    def test_layout_and_modules(self):
        layout = self.stock["amd_layout"]
        self.assertEqual(layout["efs_offset"], 0x20000)
        self.assertEqual(layout["directories"][0]["signature"], "$PSP")
        self.assertEqual(layout["directories"][0]["entries"][0]["offset"], 0x22000)
        names = [m["name"] for m in self.stock["modules"]]
        self.assertIn("Setup", names)   # found inside an LZMA guid-defined section
        self.assertIn("AMITSE", names)
        self.assertEqual(self.stock["evidence"]["verification"], "unverified")

    def test_directory_entry_inventory(self):
        psp, bhd = self.stock["amd_layout"]["directories"]
        self.assertEqual(len(psp["entries"]), len(fx.PSP_ENTRIES))   # nothing dropped
        smu, key, bad, erased, past_end, relative, packed = psp["entries"]
        image = fx.build_image()
        self.assertEqual(smu["sha256"], bp.sha256(image[0x22000:0x22200]))
        self.assertEqual((smu["source_name"], smu["address_mode"]), ("SMU_OFFCHIP_FW", "physical"))
        self.assertEqual(smu["header"], {
            "status": "parsed", "magic": b"$PS1".hex(), "version": "0.58.6.0", "version_bytes": "00580600",
            "size_signed": 0x100, "rom_size": 0x200, "encrypted": False, "compressed": False,
            "signed": True, "signature_type": "SHA256", "signature_key_id": fx.HEADER_KEY_ID.hex()})
        self.assertEqual((key["entry_class"], key["header"]), ("public_key", {"status": "not_expected"}))
        self.assertEqual(bad["header"]["status"], "UNKNOWN")
        self.assertIn("0xdeadbeef", bad["header"]["reason"])
        self.assertEqual((erased["source_name"], erased["header"]), ("UNKNOWN", {"status": "erased"}))
        self.assertEqual((past_end["content_status"], past_end["sha256"]), ("out_of_bounds", None))
        self.assertEqual(past_end["header"]["status"], "UNKNOWN")
        self.assertEqual((relative["address_mode"], relative["offset"], relative["content_status"]),
                         ("relative_to_directory", None, "UNKNOWN"))
        self.assertEqual(packed["header"]["rom_size"], 0x200)
        self.assertEqual(packed["following_headers"], [smu["header"]])
        self.assertEqual(packed["bytes_after_headers"], 0)
        self.assertNotIn("following_headers", smu)
        apob, apcb = bhd["entries"]
        self.assertEqual((apob["content_status"], apob["destination"]), ("no_location", 0x1000))
        self.assertEqual((apcb["source_name"], apcb["header"]), ("APCB", {"status": "not_expected"}))
        self.assertEqual(apcb["sha256"], bp.sha256(image[0x23100:0x23140]))
        self.assertIn("bf7f6bde711f51d1c2d4716bb6de10ad83bc865f", self.stock["amd_layout"]["source_names"])

    def test_entry_inventory_copies_no_entry_bytes(self):
        text = json.dumps(self.stock["amd_layout"])
        self.assertNotIn((b"APCB" + b"\0" * 8).hex(), text)
        self.assertNotIn((b"\x01" * 16).hex(), text)

    def test_menu_questions_defaults_and_conditions(self):
        (menu,) = self.stock["setup_menus"]
        self.assertEqual(menu["formset"]["title"], "Synthetic Setup")
        items = {i["prompt"]: i for i in menu["forms"][0]["items"]}
        mode, level, feature = items["Mode"], items["Level"], items["Feature"]
        self.assertEqual((mode["offset"], mode["width"], mode["default_value"]), (0, 1, 1))
        self.assertEqual([o["text"] for o in mode["options"]], ["Off", "On"])
        self.assertEqual((level["minimum"], level["maximum"], level["step"]), (10, 100, 10))
        self.assertEqual(level["default_value"], 40)  # Default opcode beats flags
        self.assertEqual(level["conditions"], [{"kind": "suppress_if", "expression": [
            {"op": "eq_id_val", "question_id": 0x10, "value": 1}, {"op": "not"}]}])
        self.assertIs(feature["default_value"], True)
        self.assertEqual(items["Child page"]["target_form_id"], 2)
        self.assertEqual([f["id"] for f in menu["forms"]], [1, 2, 3])

    def test_nvram_follows_update_chain_and_keeps_only_setup_data(self):
        nvram = self.stock["nvram"]
        key = f"Setup:{fx.VARSTORE_GUID}"
        self.assertEqual(nvram["current"][key]["data"], "0100280001000000")
        self.assertEqual(nvram["defaults"]["standard"][key]["guid_resolution"], "name_and_size")
        self.assertNotIn("keep-out".encode().hex(), json.dumps(nvram))
        self.assertIn("Secret", [v["name"] for v in nvram["variable_inventory"]])
        for row in self.stock["default_consistency"]:
            self.assertEqual((row["matching"], row["differing"]), (3, 0))

    def test_tabs_and_modification_diff(self):
        self.assertEqual([t["title"] for t in self.stock["top_level_tabs"]], ["Main", "Child", "Main"])
        mod = self.modified["modification"]
        self.assertEqual(mod["top_level_tabs"]["other"], ["Main", "Child page", "Main"])
        self.assertEqual(mod["changed_modules"], ["AMITSE", "Setup"])
        (change,) = mod["menu_reference_changes"]
        self.assertEqual(change["base_refs"][0]["target_form_id"], 2)
        self.assertEqual(change["other_refs"][0]["target_form_id"], 3)
        self.assertIsNone(self.stock["modification"])

    def test_rejects_partial_or_corrupt_images(self):
        with self.assertRaises(bp.ImageError):
            bp.profile_bytes(fx.build_image()[:-1], "short.rom")
        corrupt = bytearray(fx.build_image())
        file_size_at = 0x4000 + 0x48 + 0x14   # first FFS file in the main volume
        corrupt[file_size_at:file_size_at + 3] = (0x7FFFFF).to_bytes(3, "little")
        with self.assertRaises(bp.ImageError):
            bp.profile_bytes(bytes(corrupt), "corrupt.rom")

    def test_cli_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "image.rom"
            out = Path(directory) / "profile.json"
            image.write_bytes(fx.build_image())
            self.assertEqual(bp.main([str(image), "--label", "synthetic-stock", "--output", str(out)]), 0)
            self.assertEqual(json.loads(out.read_text())["label"], "synthetic-stock")
            with self.assertRaises(FileExistsError):
                bp.main([str(image), "--output", str(out)])

    def test_workbench_export_drops_image_nvram(self):
        export = bp.export_workbench(self.stock)
        assert_public_export(self, export)
        text = json.dumps(export)
        self.assertNotIn("keep-out".encode().hex(), text)
        self.assertNotIn("Secret", text)
        # Question bytes come from IFR defaults, so they equal the image here; nothing else is kept.
        self.assertEqual(export["nvram"]["current"][f"Setup:{fx.VARSTORE_GUID}"]["data"], "0100280001000000")
        self.assertEqual(export["setup_menus"], self.stock["setup_menus"])
        with self.assertRaises(bp.ImageError):
            bp.export_workbench(export)

    def test_bundled_workbench_profiles_are_reviewed_exports(self):
        bundled = sorted(BUNDLED_PROFILES.glob("*.json"))
        self.assertEqual([p.name for p in bundled], ["chipset-menu-p3.00.json", "stock-p3.00.json"])
        for path in bundled:
            with self.subTest(path=path.name):
                doc = json.loads(path.read_text(encoding="utf-8"))
                assert_public_export(self, doc)
                self.assertEqual(doc["extractor"]["tool"], "tools/bios_profile.py")
        chipset = json.loads((BUNDLED_PROFILES / "chipset-menu-p3.00.json").read_text(encoding="utf-8"))
        self.assertEqual(chipset["source"]["sha256"][:12], "48fbe5d366e6")
        self.assertEqual(chipset["modification"]["base_sha256"][:12], "07595ca3aecf")
        self.assertEqual(chipset["modification"]["top_level_tabs"]["other"][2], "Chipset")

    def test_committed_server_fixtures_match_the_profiler(self):
        for doc in (self.stock, self.modified):
            committed = json.loads((SERVER_FIXTURES / f"{doc['label']}.json").read_text())
            for key in SEMANTIC_KEYS:
                self.assertEqual(committed[key], doc[key], key)
        committed = json.loads((SERVER_FIXTURES / "synthetic-modified.json").read_text())
        for key in ("top_level_tabs", "changed_modules", "menu_reference_changes"):
            self.assertEqual(committed["modification"][key], self.modified["modification"][key])


if __name__ == "__main__":
    unittest.main()
