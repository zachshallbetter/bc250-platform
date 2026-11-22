"""VIRT-008 peripheral map and source-only Super I/O fixture. Offline and metadata-only."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("virt_peripherals", ROOT / "tools/virt_peripherals.py")
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)

MAP_SCHEMA = json.loads((ROOT / "schemas/peripheral-map.schema.json").read_text(encoding="utf-8"))
FIXTURE_SCHEMA = json.loads((ROOT / "schemas/peripheral-fixture.schema.json").read_text(encoding="utf-8"))
MAP = json.loads((ROOT / "research/virt/peripheral-map.json").read_text(encoding="utf-8"))
FIXTURE = json.loads((ROOT / "research/virt/fixtures/nct6686d-source-only.json").read_text(encoding="utf-8"))
VARIANTS = json.loads((ROOT / "research/chips/VARIANTS.json").read_text(encoding="utf-8"))
MATRIX_FIELDS = ("expected_id", "software_interfaces", "firmware_config", "virtual_substitute", "physical_unknowns",
                 "non_goals")


def map_errors(doc):
    return list(Draft202012Validator(MAP_SCHEMA).iter_errors(doc))


def fixture_errors(doc):
    return list(Draft202012Validator(FIXTURE_SCHEMA).iter_errors(doc))


class MapTests(unittest.TestCase):
    def test_schemas_and_documents_validate(self):
        Draft202012Validator.check_schema(MAP_SCHEMA)
        Draft202012Validator.check_schema(FIXTURE_SCHEMA)
        self.assertEqual(map_errors(MAP), [])
        self.assertEqual(fixture_errors(FIXTURE), [])

    def test_map_is_consistent(self):
        self.assertEqual(vp.check_map(MAP, VARIANTS), [])

    def test_matrix_covers_every_device_and_the_named_classes(self):
        for d in MAP["devices"]:
            for field in MATRIX_FIELDS:
                self.assertIn(field, d, (d["id"], field))
            self.assertTrue(d["expected_id"] and d["software_interfaces"] and d["non_goals"], d["id"])
        classes = {d["class"] for d in MAP["devices"]}
        for needed in ("super_io", "vr_controller", "dram", "fch", "firmware_generated"):
            self.assertIn(needed, classes)

    def test_graph_has_every_dependency_kind(self):
        kinds = {e["kind"] for e in MAP["edges"]}
        self.assertEqual(kinds, set(vp.EDGE_KINDS))

    def test_no_edge_is_measured_and_gencad_edges_stay_labels(self):
        for e in MAP["edges"]:
            self.assertFalse(e["measured"], e["id"])
            if e["basis"] == "cad_source_claim":
                self.assertEqual(e["direction"], "unknown", e["id"])
                self.assertIn(e["relation"], vp.LABEL_ONLY_RELATIONS, e["id"])
        doc = copy.deepcopy(MAP)
        cad = next(e for e in doc["edges"] if e["basis"] == "cad_source_claim")
        cad["direction"] = "from_to"
        self.assertTrue(map_errors(doc))
        doc = copy.deepcopy(MAP)
        doc["edges"][0]["measured"] = True
        self.assertTrue(map_errors(doc))

    def test_required_conflicts_stay_visible_and_unresolved(self):
        records = {c["variant_record"]: c for c in MAP["conflicts"]}
        states = {r["id"]: r["state"] for r in VARIANTS["records"]}
        for rid in vp.REQUIRED_CONFLICTS:
            self.assertIn(rid, records)
            self.assertEqual(records[rid]["state"], "unresolved")
            self.assertEqual(states[rid], "unresolved")
            self.assertGreaterEqual(len(records[rid]["claims"]), 2)
        doc = copy.deepcopy(MAP)
        doc["conflicts"][0]["state"] = "resolved"
        self.assertTrue(map_errors(doc))
        doc = copy.deepcopy(MAP)
        doc["conflicts"] = [c for c in doc["conflicts"] if c["variant_record"] != "REGULATOR-PUIO1-ROLE"]
        self.assertIn("missing conflict record for PUIO1 role (REGULATOR-PUIO1-ROLE)", vp.check_map(doc, VARIANTS))

    def test_dangling_references_are_reported(self):
        doc = copy.deepcopy(MAP)
        doc["edges"][0]["to"] = "no-such-node"
        self.assertTrue(any("is not a node" in p for p in vp.check_map(doc, VARIANTS)))
        doc = copy.deepcopy(MAP)
        dev = next(d for d in doc["devices"] if d["id"] == "isl95712")
        dev["conflicts"] = []
        self.assertIn("device isl95712 does not carry conflict puio1-role", vp.check_map(doc, VARIANTS))

    def test_fixture_only_substitute_names_a_fixture(self):
        doc = copy.deepcopy(MAP)
        sio = next(d for d in doc["devices"] if d["id"] == "nct6686d")
        self.assertEqual(sio["virtual_substitute"]["status"], "fixture_only")
        sio["virtual_substitute"]["project_fixture"] = None
        self.assertTrue(map_errors(doc))


# CAP-019 section 1: unmasked init-table writes, in order (register, value) per LDN.
INIT_GLOBAL = [(0x10, 0x00), (0x13, 0x00), (0x14, 0x00)]
INIT_LDN_0B = [(0x61, 0x20), (0x60, 0x0A), (0x30, 0x01)]
INIT_LDN_05 = [(0x60, 0x00), (0x61, 0x60), (0x62, 0x00), (0x63, 0x64), (0x70, 0x01), (0x30, 0x01)]


class FixtureTests(unittest.TestCase):
    def setUp(self):
        self.sio = vp.SourceOnlySio(FIXTURE)

    def replay_init(self):
        s = self.sio
        for key in FIXTURE["config_interface"]["enter_sequence"]:
            s.io_write(0x2E, key)
        for reg, val in INIT_GLOBAL:
            s.io_write(0x2E, reg)
            s.io_write(0x2F, val)
        for ldn, writes in ((0x0B, INIT_LDN_0B), (0x05, INIT_LDN_05)):
            s.io_write(0x2E, 0x07)
            s.io_write(0x2F, ldn)
            for reg, val in writes:
                s.io_write(0x2E, reg)
                s.io_write(0x2F, val)
        s.io_write(0x2E, 0xAA)

    def test_init_table_programs_the_ec_window(self):
        self.assertIsNone(self.sio.ec_base())
        self.replay_init()
        self.assertEqual(self.sio.ec_base(), 0x0A20)

    def test_ec_write_reads_back_with_provenance(self):
        self.replay_init()
        self.sio.ec_write(0x0B, 0x48, 60)
        self.assertEqual(self.sio.ec_read(0x0B, 0x48), (60, "written_this_run"))

    def test_unwritten_registers_are_refused_not_invented(self):
        self.replay_init()
        with self.assertRaises(vp.UnmodeledAccess):
            self.sio.ec_read(0x0B, 0x49)
        # A masked init-table entry needs the register's current value; the fixture has none.
        for key in (0x87, 0x87):
            self.sio.io_write(0x2E, key)
        self.sio.io_write(0x2E, 0x11)
        with self.assertRaises(vp.UnmodeledAccess):
            self.sio.io_read(0x2F)

    def test_declared_chip_id_carries_its_evidence_level(self):
        for key in (0x87, 0x87):
            self.sio.io_write(0x2E, key)
        self.sio.io_write(0x2E, 0x20)
        self.assertEqual(self.sio.io_read(0x2F), (0xD4, "upstream_source"))
        self.sio.io_write(0x2E, 0x21)
        self.assertEqual(self.sio.io_read(0x2F), (0x40, "upstream_source"))

    def test_ports_outside_the_fixture_and_locked_access_are_refused(self):
        with self.assertRaises(vp.UnmodeledAccess):
            self.sio.io_write(0x4E, 0x87)
        with self.assertRaises(vp.UnmodeledAccess):
            self.sio.io_write(0x2E, 0x20)  # not unlocked
        with self.assertRaises(vp.UnmodeledAccess):
            self.sio.ec_write(0x0B, 0, 0)  # window not programmed this run

    def test_helpers_match_the_bios_framing(self):
        self.replay_init()
        start = len(self.sio.trace)
        self.sio.config_write(0x30, 0x01, ldn=0x0B)
        self.assertEqual([e[1:] for e in self.sio.trace[start:]],
                         [(0x2E, 0x87), (0x2E, 0x87), (0x2E, 0x07), (0x2F, 0x0B), (0x2E, 0x30), (0x2F, 0x01),
                          (0x2E, 0xAA)])

    def test_fixture_cannot_be_labelled_calibrated_or_physical(self):
        for key, value in (("calibration", "calibrated"), ("provenance", "physical"), ("physical_observation", True)):
            doc = copy.deepcopy(FIXTURE)
            doc[key] = value
            self.assertTrue(fixture_errors(doc), key)
            with self.assertRaises(ValueError):
                vp.SourceOnlySio(doc)
        doc = copy.deepcopy(FIXTURE)
        doc["label"] = "Calibrated NCT6686D model"
        self.assertTrue(fixture_errors(doc))
        self.assertTrue(self.sio.label.startswith("Source-only fixture"))


if __name__ == "__main__":
    unittest.main()
