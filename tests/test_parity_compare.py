"""VIRT-013 paired comparison: contract, observation records and comparator verdicts (offline, synthetic)."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import parity_compare as parity

PARITY = ROOT / "research/virt/parity"
VIRTUAL = PARITY / "virtual-robin-enumeration.json"
ROBIN_REPORT = ROOT / "research/virt/robin-pci/report.json"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class ContractTests(unittest.TestCase):
    def test_schemas_and_contract_are_valid(self):
        for path in parity.SCHEMAS.values():
            Draft202012Validator.check_schema(load(path))
        contract = parity.load_contract()
        ids = [o["id"] for o in contract["observations"]]
        self.assertEqual(len(ids), len(set(ids)))

    def test_reference_profile_matches_the_pinned_inputs(self):
        profile = parity.load_contract()["reference_profile"]
        stock = load(ROOT / profile["bios"]["export"])
        self.assertEqual(profile["bios"]["image_sha256"], stock["source"]["sha256"])
        report = load(ROBIN_REPORT)
        self.assertEqual(profile["guest"]["image_sha256"], report["inputs"]["image_sha256"])
        self.assertEqual(profile["guest"]["kernel_sha256"], report["inputs"]["kernel_sha256"])
        self.assertEqual(profile["guest"]["initrd_sha256"], report["inputs"]["initrd_sha256"])
        with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
            import robin_pci_boot
        self.assertEqual(profile["guest"]["kernel_args"], list(robin_pci_boot.KERNEL_ARGS))

    def test_virtual_record_is_regenerated_from_the_archived_report(self):
        contract = parity.load_contract()
        self.assertEqual(parity.observe_robin_report(ROBIN_REPORT, contract), load(VIRTUAL))

    def test_virtual_record_covers_every_required_observation(self):
        contract, virtual = parity.load_contract(), load(VIRTUAL)
        required = {o["id"] for o in contract["observations"] if o["required"]}
        self.assertLessEqual(required, set(virtual["observations"]))


class VerdictTests(unittest.TestCase):
    def setUp(self):
        self.contract = parity.load_contract()
        self.virtual = load(VIRTUAL)

    def fixture(self, name):
        return load(PARITY / "fixtures" / f"physical-{name}.json")

    def compare(self, physical, virtual=None):
        return parity.compare(physical, virtual or self.virtual, self.contract)

    def rows(self, report):
        return {r["id"]: r for r in report["rows"]}

    def test_synthetic_match_allows_address_differences_but_is_not_evidence(self):
        report = self.compare(self.fixture("match"))
        self.assertEqual((report["verdict"], report["differing"], report["missing"]), ("match", [], []))
        rows = self.rows(report)
        self.assertEqual(rows["gpu.bdf"]["outcome"], "allowed_difference")
        self.assertNotEqual(rows["gpu.bdf"]["physical"], rows["gpu.bdf"]["virtual"])
        self.assertEqual(rows["gpu.bar_addresses"]["outcome"], "allowed_difference")
        self.assertEqual(rows["platform.other_pci_functions"]["outcome"], "not_compared")
        self.assertFalse(report["counts_as_evidence"])
        self.assertEqual(report["gates_promoted"], [])

    def test_synthetic_mismatch_names_each_differing_field(self):
        report = self.compare(self.fixture("mismatch"))
        self.assertEqual(report["verdict"], "mismatch")
        self.assertEqual(report["differing"], ["gpu.subsystem", "gpu.bar5.size_bytes"])
        self.assertEqual(self.rows(report)["gpu.bar5.size_bytes"]["physical"], 1048576)

    def test_missing_evidence_is_incomplete_never_a_match(self):
        report = self.compare(self.fixture("missing"))
        self.assertEqual(report["verdict"], "incomplete")
        self.assertEqual(report["missing"], ["gpu.bar4.size_bytes", "gpu.bar4.type", "guest.drm_nodes"])
        virtual = copy.deepcopy(self.virtual)
        del virtual["observations"]["gpu.revision"]
        self.assertEqual(self.compare(self.fixture("match"), virtual)["missing"], ["gpu.revision"])

    def test_a_difference_outranks_missing_evidence(self):
        physical = self.fixture("mismatch")
        del physical["observations"]["guest.drm_nodes"]
        report = self.compare(physical)
        self.assertEqual(report["verdict"], "mismatch")
        self.assertEqual(report["missing"], ["guest.drm_nodes"])

    def test_community_capture_is_inadmissible_for_this_profile(self):
        community = parity.observe_community_capture(self.contract)
        report = self.compare(community)
        self.assertEqual(report["verdict"], "inadmissible")
        reasons = " | ".join(report["admissibility"]["physical"])
        for reason in ("not a project board capture", "no project board fingerprint", "installed BIOS hash unknown",
                       "driver amdgpu bound", "kernel arguments unknown"):
            self.assertIn(reason, reasons)
        self.assertEqual(self.rows(report)["guest.kernel_release"]["outcome"], "differs")
        self.assertFalse(report["counts_as_evidence"])

    def test_provenance_failures_outrank_equal_observations(self):
        cases = {
            "installed_bios_sha256": ("0" * 64, "installed BIOS hash differs from stock P3.00"),
            "board_fingerprint": (None, "no project board fingerprint"),
            "boot": ("warm", "boot is not recorded as cold"),
            "kernel_sha256": ("1" * 64, "kernel_sha256 differs from the profile"),
        }
        for key, (value, reason) in cases.items():
            with self.subTest(key=key):
                physical = self.fixture("match")
                physical["provenance"][key] = value
                report = self.compare(physical)
                self.assertEqual(report["verdict"], "inadmissible")
                self.assertIn(reason, report["admissibility"]["physical"])
        virtual = copy.deepcopy(self.virtual)
        virtual["provenance"]["stub_discovery"] = "on"
        self.assertIn("stub discovery must be off for this scenario",
                      self.compare(self.fixture("match"), virtual)["admissibility"]["virtual"])

    def test_only_a_board_capture_against_a_qemu_run_can_count_as_evidence(self):
        physical = self.fixture("match")
        physical["origin"] = "board_capture"
        report = self.compare(physical)
        self.assertEqual(report["verdict"], "match")
        self.assertTrue(report["counts_as_evidence"])
        self.assertEqual(report["gates_promoted"], [])
        synthetic_virtual = copy.deepcopy(self.virtual)
        synthetic_virtual["origin"] = "synthetic_fixture"
        self.assertFalse(self.compare(physical, synthetic_virtual)["counts_as_evidence"])

    def test_reports_keep_both_input_digests(self):
        report = self.compare(self.fixture("match"))
        self.assertEqual(report["inputs"]["virtual"]["record_sha256"], parity.canonical_sha256(self.virtual))
        self.assertEqual(report["contract_sha256"], parity.canonical_sha256(self.contract))

    def test_records_must_be_one_physical_and_one_virtual(self):
        with self.assertRaises(parity.ParityError):
            parity.compare(self.fixture("match"), self.fixture("match"), self.contract)
        bad = self.fixture("match")
        bad["observations"]["Not An Id"] = 1
        with self.assertRaises(parity.ParityError):
            self.compare(bad)


class CliTests(unittest.TestCase):
    def test_compare_exit_codes_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.json"
            self.assertEqual(parity.main(["compare", "--physical", str(PARITY / "fixtures/physical-match.json"),
                                          "--virtual", str(VIRTUAL), "--out", str(out)]), 0)
            self.assertEqual(load(out)["verdict"], "match")
            with self.assertRaises(SystemExit):
                parity.main(["compare", "--physical", str(PARITY / "fixtures/physical-match.json"),
                             "--virtual", str(VIRTUAL), "--out", str(out)])
            mismatch = Path(tmp) / "mismatch.json"
            self.assertEqual(parity.main(["compare", "--physical", str(PARITY / "fixtures/physical-mismatch.json"),
                                          "--virtual", str(VIRTUAL), "--out", str(mismatch)]), 1)


if __name__ == "__main__":
    unittest.main()
