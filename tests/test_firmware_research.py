import copy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads((ROOT / path).read_text())


class FirmwareResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = read_json("research/firmware/registry.json")
        cls.schema = read_json("schemas/firmware-research.schema.json")
        cls.validator = Draft202012Validator(cls.schema, format_checker=FormatChecker())

    def test_registry_schema_and_references(self):
        Draft202012Validator.check_schema(self.schema)
        self.validator.validate(self.registry)
        sources = self.registry["sources"]
        subsystems = self.registry["subsystems"]
        for group, identifier in (("artifacts", "artifact_id"), ("dependency_edges", "id"), ("acquisition_gaps", "id")):
            records = self.registry[group]
            self.assertEqual(len(records), len({record[identifier] for record in records}))
        for record in [*subsystems.values(), *self.registry["artifacts"], *self.registry["dependency_edges"]]:
            self.assertLessEqual(set(record["sources"]), set(sources))
        self.assertEqual({artifact["subsystem"] for artifact in self.registry["artifacts"]}, set(subsystems))
        issue_map = self.registry["issue_map"]
        backlog_ids = {issue["id"] for issue in read_json("backlog/issues.json")}
        self.assertLessEqual(set(issue_map.values()), backlog_ids)
        for record in [*subsystems.values(), *self.registry["acquisition_gaps"]]:
            self.assertLessEqual({str(ticket) for ticket in record["tickets"]}, set(issue_map))
        for gap in self.registry["acquisition_gaps"]:
            self.assertLessEqual(set(gap["subsystems"]), set(subsystems))

    def test_research_claims_and_image_ranges(self):
        observations = self.registry["local_observations"]
        catalog = read_json("research/board/sources.json")
        complete_cad = next(source for source in catalog["sources"] if source["id"] == "BOARDVIEW-001")
        self.assertEqual(self.registry["sources"]["cad"]["sha256"], complete_cad["complete_uploaded_copy"]["sha256"])
        self.assertFalse(self.registry["board_physically_validated"])
        artifacts = self.registry["artifacts"]
        parents = {
            artifact["artifact_sha256"]: artifact["bytes"]
            for artifact in artifacts
            if artifact["acquisition_status"] == "acquired_private"
        }
        for artifact in artifacts:
            self.assertFalse(artifact["hardware_execution_verified"], artifact["artifact_id"])
            if artifact["acquisition_status"] == "embedded_range_hashed":
                self.assertLessEqual(artifact["offset"] + artifact["bytes"], parents[artifact["parent_image_sha256"]])
                self.assertTrue(artifact["matches_modified_image"])
        apcb = observations["apcb_structure"]
        offset = apcb["header_bytes"]
        for group in apcb["groups"]:
            self.assertEqual(group["offset"], offset)
            self.assertGreaterEqual(group["bytes"], 16)
            offset += group["bytes"]
        self.assertEqual(offset, apcb["declared_bytes"])

    def test_rejects_candidate_promoted_to_acquired_hash(self):
        registry = copy.deepcopy(self.registry)
        candidate = next(row for row in registry["artifacts"] if row["acquisition_status"] == "located_not_acquired")
        candidate["artifact_sha256"] = "0" * 64
        self.assertFalse(self.validator.is_valid(registry))

    def test_rejects_bad_version_and_incomplete_range(self):
        registry = copy.deepcopy(self.registry)
        registry["schema_version"] = 2
        self.assertFalse(self.validator.is_valid(registry))
        registry["schema_version"] = 1
        image_range = next(row for row in registry["artifacts"] if row["acquisition_status"] == "embedded_range_hashed")
        del image_range["offset"]
        self.assertFalse(self.validator.is_valid(registry))
