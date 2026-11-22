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

    def test_p3_consumer_trace_keeps_images_settings_and_records_in_scope(self):
        observation = self.registry["local_observations"]["p3_consumer_evidence"]
        self.assertTrue((ROOT / "research/firmware" / observation["report"]).is_file())
        evidence = read_json("research/firmware/" + observation["path"])
        self.assertEqual(evidence["risk_level"], "L0")
        self.assertFalse(evidence["board_execution_verified"])
        self.assertEqual(evidence["sio_search"]["status"], "not_found_in_reviewed_local_sources")
        self.assertEqual(evidence["sio_search"]["exact_capacity_payloads"], 0)
        self.assertEqual(
            {image["sha256"] for image in evidence["input_images"]},
            {
                row["artifact_sha256"] for row in self.registry["artifacts"]
                if row["acquisition_status"] == "acquired_private"
            },
        )
        for module in evidence["modules"].values():
            self.assertRegex(module["section_sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(module["same_in_p3_pair"])

        questions = {(item["variable"], item["question_id"]): item for item in evidence["settings"]}
        self.assertEqual(len(questions), len(evidence["settings"]))
        settings_by_id = {item["question_id"]: item for item in evidence["settings"]}
        self.assertEqual(len(settings_by_id), len(questions))
        traced_questions = set()
        for trace in evidence["traces"]:
            self.assertIn(trace["module"], evidence["modules"])
            self.assertTrue(trace["rvas"])
            traced_questions.update(trace["questions"])
        unresolved = set(evidence["unresolved_setup_question_ids"])
        self.assertFalse(traced_questions & unresolved)
        self.assertEqual(traced_questions | unresolved, set(settings_by_id))
        for entry in evidence["emitted_cbs_records"]:
            self.assertIn(("AmdSetup", entry["question_id"]), questions)
            self.assertIn(entry["question_id"], traced_questions)

        summary = self.registry["local_observations"]["apcb_structure"]
        groups = {group["id"]: group for group in summary["groups"]}
        self.assertEqual(evidence["apcb"]["declared_bytes"], summary["declared_bytes"])
        self.assertEqual({group["id"] for group in evidence["apcb"]["group_records"]}, set(groups))
        for item in evidence["apcb"]["group_records"]:
            group = groups[item["id"]]
            offset = group["offset"] + 16
            for record in item["records"]:
                self.assertEqual(record["offset"], offset)
                self.assertGreaterEqual(record["bytes"], 16)
                offset = (offset + record["bytes"] + 3) & ~3
            self.assertEqual(offset, group["offset"] + group["bytes"])

    def test_memory_consumer_trace_separates_inv_and_memg_ids(self):
        observation = self.registry["local_observations"]["p3_memory_consumer_evidence"]
        self.assertTrue((ROOT / "research/firmware" / observation["report"]).is_file())
        trace = read_json("research/firmware/" + observation["path"])
        earlier = read_json("research/firmware/p3-consumer-evidence.json")
        self.assertEqual(trace["input_images"], earlier["input_images"])
        self.assertEqual(trace["risk_level"], "L0")
        self.assertFalse(trace["board_execution_verified"])

        inv_readers = {row["module"] for row in trace["inv_readers"]}
        self.assertEqual(inv_readers, set(trace["x86_reader_modules"]))
        self.assertLessEqual(inv_readers, set(trace["host_scan"]["literal_modules"]))
        pending_ids = {entry["id"] for entry in trace["untraced_inv_records"]}
        emitted = {entry["record_id"] for entry in earlier["emitted_cbs_records"]}
        called_ids = {call["record_id"] for reader in trace["inv_readers"] for call in reader["caller_requests"]}
        self.assertLessEqual(pending_ids, emitted)
        self.assertFalse(pending_ids & called_ids)

        memg = next(group for group in earlier["apcb"]["group_records"] if group["tag"] == "MEMG")
        claims = {row["id"]: row for row in trace["memg"]}
        self.assertEqual(len(claims), len(trace["memg"]))
        self.assertEqual(set(claims), {row["type_id"] for row in memg["records"]})
        for record in memg["records"]:
            claim = claims[record["type_id"]]
            if claim["status"] == "consumer_unresolved":
                self.assertNotIn("call_offsets", claim)
                continue
            self.assertEqual(claim["selector_field"], record["selector_field"])
            self.assertIn(claim["stage"], trace["arm_stages"])
            self.assertTrue(claim["call_offsets"])
        for stage in trace["arm_stages"].values():
            self.assertTrue(stage["matches_p3_pair"])
            self.assertLessEqual(stage["rom_offset"] + stage["packed_bytes"], trace["input_images"][0]["bytes"])
            for key in ("packed_sha256", "decoded_sha256"):
                self.assertRegex(stage[key], r"^[0-9a-f]{64}$")

    def test_peripheral_paths_preserve_source_and_selector_scope(self):
        observed = self.registry["local_observations"]["peripheral_paths"]
        root = ROOT / "research/firmware"
        self.assertTrue((root / observed["report"]).is_file())
        trace = read_json("research/firmware/" + observed["path"])
        self.assertEqual(trace["board_source_sha256"], self.registry["sources"]["cad"]["sha256"])
        self.assertLessEqual(set(trace["source_ids"]), set(self.registry["sources"]))
        self.assertFalse(trace["physical_population_verified"])
        self.assertFalse(trace["validated_link_parameters"])
        mux = trace["mux"]
        self.assertIsNone(mux["active_selector"])
        self.assertEqual(mux["logic_when_enabled"], {"low": "A-B", "high": "A-C"})

        for route, port in (("common_to_socket", "A"), ("c_to_fch", "C"), ("b_to_fch", "B")):
            expected = {pin for row in mux["port_pins"] for pin in row[port]}
            if port == "B":
                expected -= set(mux["b_nc_pins"])
            actual = set()
            for path in mux["routes"][route]:
                if "series_component" in path:
                    ref = path["series_component"] + ":"
                    pads = {pad for seg in path["segments"] for pad in seg["endpoints"] if pad.startswith(ref)}
                    self.assertEqual(len(pads), 2)
                for segment in path["segments"]:
                    self.assertNotEqual(segment["net"], "NC")
                    for endpoint in segment["endpoints"]:
                        if endpoint.startswith("M2U2:"):
                            actual.add(int(endpoint.split(":")[1]))
            self.assertEqual(actual, expected, route)

        self.assertEqual(len(trace["usb"]["superspeed"]), 8)
        for alternate in trace["usb"]["alternative_series_positions"]:
            self.assertEqual(len(alternate["candidates"]), 2)
            for candidate in alternate["candidates"]:
                self.assertEqual(candidate["segments"][-1]["net"], alternate["socket_net"])
        self.assertEqual(len(trace["ethernet"]["gpp2"]), 4)
        self.assertEqual(len(trace["ethernet"]["phy_connector"]), 8)

    def test_xhci_packed_files_cover_the_hashed_slot(self):
        record = next(row for row in self.registry["artifacts"] if row["artifact_id"] == "fch-xhci-slot")
        wrappers = self.registry["local_observations"]["xhci_packed_files"]
        self.assertIsNone(record["firmware_version"])
        for profile_name in ("stock-p3.00", "chipset-menu-p3.00"):
            profile = read_json(f"apps/bc250-cloud/python/profiles/{profile_name}.json")
            psp = next(directory for directory in profile["amd_layout"]["directories"] if directory["signature"] == "$PSP")
            slot = next(entry for entry in psp["entries"] if entry["type"] == 0x44)
            self.assertEqual(slot["sha256"], record["artifact_sha256"])
            headers = [slot["header"], *slot["following_headers"]]
            self.assertEqual(len(wrappers), len(headers))
            offset = 0
            for wrapper, header in zip(wrappers, headers):
                self.assertEqual(wrapper["relative_offset"], offset)
                self.assertEqual(wrapper["bytes"], header["rom_size"])
                self.assertEqual(wrapper["version"], header["version"])
                offset += wrapper["bytes"]
            self.assertEqual(offset, record["bytes"])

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
