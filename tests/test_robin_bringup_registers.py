"""Robin pre-flash bring-up register spec (VIRT-014 / #183): schema and provenance.

Offline and metadata-only: no firmware image, ROM byte, PSP payload or key is
read. The spec records registers transcribed from recorded emulation and pinned
public sources; this test enforces that each record stays graded and sourced and
that the spec does not overclaim (nothing physically validated, nothing
re-derived here, the 0x03210000 silicon effect left open).
"""
import json
import re
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/robin-bringup-registers.schema.json").read_text(encoding="utf-8"))
SPEC_TEXT = (ROOT / "research/virt/robin-bringup-registers.json").read_text(encoding="utf-8")
SPEC = json.loads(SPEC_TEXT)
BOOT_CHAIN = json.loads((ROOT / "research/firmware/psp-boot-chain.json").read_text(encoding="utf-8"))

GRADES = {"code_found", "documented", "source_claimed", "hypothesis"}
EXPECTED_ROM_SHA = "3d77554f5bdf06eea95972c0d508dccb2194a073139e3a614a151cdcb431d3bf"


class RobinBringupRegisterTests(unittest.TestCase):
    def test_schema_valid(self):
        errors = list(Draft202012Validator(SCHEMA).iter_errors(SPEC))
        self.assertEqual(errors, [], "\n".join(str(e) for e in errors))

    def test_not_overclaimed(self):
        # The whole point of the spec is to stay honest about what was observed.
        self.assertFalse(SPEC["board_physically_validated"])
        self.assertFalse(SPEC["derivation"]["rederived_in_this_session"])
        self.assertEqual(SPEC["derivation"]["method"], "transcribed_from_recorded_emulation")

    def test_every_register_is_graded_and_sourced(self):
        source_ids = set(SPEC["sources"])
        self.assertTrue(source_ids)
        for reg in SPEC["registers"]:
            ev = reg["evidence"]
            self.assertIn(ev["grade"], GRADES, reg["id"])
            self.assertIn(ev["source"], source_ids, f"{reg['id']} cites unknown source {ev['source']}")
            self.assertTrue(reg["unresolved"].strip(), f"{reg['id']} must record what is unresolved")

    def test_0x03210000_effect_left_open(self):
        # The write/RMW registers may be measured as instructions, but must not be
        # presented as a flash prerequisite and must defer their silicon effect.
        regs = {r["id"]: r for r in SPEC["registers"]}
        for rid in ("write-0x03210000", "rmw-0x03210010"):
            self.assertIn(rid, regs)
            self.assertFalse(regs[rid]["prerequisite_for_flash_read"], rid)
            self.assertIn("184", regs[rid]["unresolved"], f"{rid} should defer its silicon effect to #184")

    def test_phy_dram_label_is_provisional(self):
        regs = {r["id"]: r for r in SPEC["registers"]}
        mem = regs["memctl-window-0x01a00000"]
        self.assertEqual(mem["evidence"]["grade"], "hypothesis")
        self.assertRegex(mem["role_hypothesis"].lower(), r"provisional")

    def test_flash_offsets_match_boot_chain(self):
        # Cross-check the backward anchor against the CAP-021 flash layout.
        tgt = SPEC["flash_discovery_target"]
        scope = BOOT_CHAIN["image_scope"]
        self.assertEqual(tgt["efs_flash_offset"], scope["efs_offset"])
        self.assertEqual(tgt["psp_directory_offset"], scope["psp_directory_offset"])
        self.assertEqual(tgt["bios_directory_offset"], scope["bios_directory_offset"])

    def test_prerequisite_chain_reaches_flash(self):
        regs = {r["id"]: r for r in SPEC["registers"]}
        self.assertTrue(regs["flash-device-0x44000000"]["prerequisite_for_flash_read"])
        self.assertTrue(regs["aperture-config-0x03220000"]["prerequisite_for_flash_read"])
        self.assertTrue(regs["counter-0x03200420"]["prerequisite_for_flash_read"])

    def test_implementation_plan_is_ordered_and_unique(self):
        priorities = [p["priority"] for p in SPEC["implementation_plan"]]
        self.assertEqual(len(priorities), len(set(priorities)), "duplicate priorities")
        nums = sorted(int(p[1:]) for p in priorities)
        self.assertEqual(nums, list(range(nums[0], nums[0] + len(nums))), "priorities not contiguous")

    def test_no_firmware_bytes_leaked(self):
        # The only 64-hex string allowed is the recorded ROM digest; nothing that
        # looks like a payload/key blob may be present.
        for match in re.findall(r"[0-9a-f]{64}", SPEC_TEXT):
            self.assertEqual(match, EXPECTED_ROM_SHA, f"unexpected 64-hex blob: {match}")
        # No long raw-hex runs beyond digests/addresses.
        self.assertIsNone(re.search(r"[0-9a-f]{72,}", SPEC_TEXT), "suspiciously long hex run")


if __name__ == "__main__":
    unittest.main()
