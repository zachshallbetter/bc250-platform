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
# Compressed bytes (and so image/module hashes) depend on the local liblzma build;
# everything the simulator consumes must not.
SEMANTIC_KEYS = ("setup_menus", "top_level_tabs", "nvram", "default_consistency", "label")


def stock():
    return bp.profile_bytes(fx.build_image(), "synthetic-stock.rom", "synthetic-stock")


def modified(base):
    return bp.profile_bytes(fx.build_image(True), "synthetic-modified.rom", "synthetic-modified", base)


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
