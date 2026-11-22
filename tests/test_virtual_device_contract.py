"""VIRT-002 Robin virtual-device contract: schema, per-field provenance and QEMU reconciliation.

Metadata-only: no firmware, board access or network fetch.
"""
import copy
import json
import re
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/virtual-device-contract.schema.json").read_text(encoding="utf-8"))
CONTRACT = json.loads((ROOT / "research/virt/robin-device-contract.json").read_text(encoding="utf-8"))
FIXTURE = json.loads((ROOT / "fixtures/virtual-device-contract.example.json").read_text(encoding="utf-8"))
BOOT_CHAIN = json.loads((ROOT / "research/firmware/psp-boot-chain.json").read_text(encoding="utf-8"))
HEX_ID = re.compile(r"^0x[0-9a-f]+$")


def errors(document):
    return list(Draft202012Validator(SCHEMA).iter_errors(document))


class SchemaTests(unittest.TestCase):
    def test_schema_is_valid(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_contract_and_fixture_validate(self):
        self.assertEqual(errors(CONTRACT), [])
        self.assertEqual(errors(FIXTURE), [])

    def test_physical_claims_cannot_be_marked_verified(self):
        for key in ("physical_silicon_verified", "bios_version_verified", "fuse_state_verified"):
            doc = copy.deepcopy(CONTRACT)
            doc[key] = True
            self.assertTrue(errors(doc), key)
        doc = copy.deepcopy(CONTRACT)
        doc["classification"]["verification"] = "independently_verified"
        self.assertTrue(errors(doc))

    def test_uncited_identifier_is_rejected_outside_fixtures(self):
        doc = copy.deepcopy(CONTRACT)
        target = next(f for f in doc["fields"] if f["id"] == "pci.gpu")
        target["claims"] = []
        self.assertTrue(errors(doc))
        doc = copy.deepcopy(CONTRACT)
        doc["fields"][0]["synthetic_test_only"] = True
        self.assertTrue(errors(doc))

    def test_fixture_fields_must_all_be_synthetic(self):
        doc = copy.deepcopy(FIXTURE)
        doc["fields"][0]["synthetic_test_only"] = False
        self.assertTrue(errors(doc))

    def test_conflict_and_unknown_keep_value_null(self):
        doc = copy.deepcopy(CONTRACT)
        target = next(f for f in doc["fields"] if f["status"] == "conflict")
        target["value"] = "picked one"
        self.assertTrue(errors(doc))
        doc = copy.deepcopy(CONTRACT)
        target = next(f for f in doc["fields"] if f["status"] == "unknown")
        target["value"] = "guess"
        self.assertTrue(errors(doc))

    def test_missing_observation_required_without_physical_observation(self):
        doc = copy.deepcopy(CONTRACT)
        doc["fields"][0]["missing_observation"] = None
        self.assertTrue(errors(doc))


class ProvenanceTests(unittest.TestCase):
    fields = {f["id"]: f for f in CONTRACT["fields"]}

    def test_ids_unique_and_references_resolve(self):
        ids = [f["id"] for f in CONTRACT["fields"]]
        self.assertEqual(len(ids), len(set(ids)))
        for field in CONTRACT["fields"]:
            for claim in field["claims"]:
                self.assertIn(claim["source"], CONTRACT["sources"], field["id"])
        for row in CONTRACT["qemu_reconciliation"]:
            for ref in row["field_refs"]:
                self.assertIn(ref, self.fields, row["id"])
            for ref in row["qemu_refs"]:
                self.assertIn(ref["source"], CONTRACT["sources"], row["id"])
        for item in CONTRACT["minimum_viable_device_surface"]:
            self.assertIn(item["field"], self.fields)

    def test_every_identifier_and_address_is_cited(self):
        for field in CONTRACT["fields"]:
            if field["is_identifier"]:
                self.assertTrue(field["claims"] or field["status"] == "unknown", field["id"])
            for claim in field["claims"]:
                self.assertTrue(claim["locator"], field["id"])

    def test_hex_values_in_fields_come_from_claims(self):
        """Every hex ID/address in a field value must appear in one of its claims."""
        def hexes(value):
            text = json.dumps(value)
            return set(re.findall(r'"(0x[0-9a-f]+)"', text))
        for field in CONTRACT["fields"]:
            claimed = set().union(*(hexes(c["value"]) for c in field["claims"])) if field["claims"] else set()
            self.assertLessEqual(hexes(field["value"]), claimed, field["id"])

    def test_field_level_matches_a_claim(self):
        for field in CONTRACT["fields"]:
            if field["status"] in ("single_source", "agreeing_sources") and field["evidence_level"] != "inferred":
                self.assertIn(field["evidence_level"], {c["evidence_level"] for c in field["claims"]}, field["id"])

    def test_no_project_physical_observation_yet(self):
        levels = {f["evidence_level"] for f in CONTRACT["fields"]}
        levels |= {c["evidence_level"] for f in CONTRACT["fields"] for c in f["claims"]}
        self.assertNotIn("project_physical_observation", levels)

    def test_silicon_bios_and_fuse_stay_unverified(self):
        for fid in ("silicon.stepping_opn", "silicon.fuse_harvest_state", "firmware.bios_version_installed"):
            self.assertIsNone(self.fields[fid]["value"], fid)
            self.assertIn(self.fields[fid]["status"], ("unknown", "conflict"), fid)
        self.assertEqual(self.fields["silicon.die_identity"]["status"], "conflict")

    def test_skillfish2_ip_versions_are_not_taken_from_the_hardcoded_list(self):
        for fid in ("gpu.uvd_vcn_version", "gpu.mp1_smu_version"):
            self.assertIsNone(self.fields[fid]["value"], fid)
            for claim in self.fields[fid]["claims"]:
                if claim["source"] == "linux-amdgpu-discovery" and claim["applicability"]["scope"] == "cyan_skillfish_non_skillfish2":
                    self.assertIn("non-Skillfish2", claim["applicability"]["condition"])

    def test_pci_ids_are_lowercase_hex(self):
        for field in CONTRACT["fields"]:
            if field["group"] == "pci" and isinstance(field["value"], dict):
                for key in ("vendor", "device"):
                    if field["value"].get(key) is not None:
                        self.assertRegex(field["value"][key], HEX_ID, field["id"])

    def test_boot_chain_reference_matches_model(self):
        ref = self.fields["firmware.psp_boot_chain"]["value"]
        self.assertEqual(ref["stages"], len(BOOT_CHAIN["stages"]))
        self.assertTrue((ROOT / ref["model"]).is_file())


class ReconciliationTests(unittest.TestCase):
    rows = {r["id"]: r for r in CONTRACT["qemu_reconciliation"]}

    def test_matrix_covers_every_status_needed(self):
        statuses = {r["qemu_status"] for r in CONTRACT["qemu_reconciliation"]}
        self.assertIn("stock_model_differs", statuses)
        self.assertIn("custom_device_required", statuses)
        self.assertIn("physical_capture_required", statuses)
        self.assertNotIn("stock_model_matches", statuses)

    def test_every_field_is_reconciled(self):
        covered = {ref for r in CONTRACT["qemu_reconciliation"] for ref in r["field_refs"]}
        self.assertEqual(covered, {f["id"] for f in CONTRACT["fields"]})

    def test_epyc_rome_is_not_presented_as_robin(self):
        self.assertEqual(self.rows["recon.cpu"]["qemu_status"], "stock_model_differs")
        self.assertIn("EPYC-Rome", self.rows["recon.cpu"]["qemu_refs"][0]["locator"])

    def test_gpu_needs_custom_device(self):
        self.assertEqual(self.rows["recon.gpu"]["qemu_status"], "custom_device_required")

    def test_every_row_needs_physical_capture(self):
        for row in CONTRACT["qemu_reconciliation"]:
            self.assertTrue(row["needs_physical_capture"], row["id"])


if __name__ == "__main__":
    unittest.main()
