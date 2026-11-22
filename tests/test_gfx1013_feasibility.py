"""VIRT-006: the gfx1013 feasibility matrix validates, claims no execution correctness, and its decode golden holds.

The llvm-mc comparison runs only where llvm-mc 23.1.5 is installed; elsewhere the committed
golden output is checked structurally. Nothing is built, downloaded or executed on a GPU.
"""
import importlib.util
import json
import re
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/gfx1013-feasibility.schema.json").read_text(encoding="utf-8"))
MATRIX = json.loads((ROOT / "research/virt/gfx1013-feasibility.json").read_text(encoding="utf-8"))
FIXTURES = json.loads((ROOT / "research/virt/gfx1013/decode-fixtures.json").read_text(encoding="utf-8"))
GOLDEN = json.loads((ROOT / "research/virt/gfx1013/decode-golden.json").read_text(encoding="utf-8"))
_spec = importlib.util.spec_from_file_location("gfx1013_decode", ROOT / "tools/gfx1013_decode.py")
DECODE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(DECODE)

EXECUTION_CLAIM = re.compile(r"\b(executes|executed|runs|ran|emulates|emulated|implements)\b[^.]*\bgfx1013\b"
                             r"[^.]*\bcorrect", re.IGNORECASE)


def errors(doc):
    return list(Draft202012Validator(SCHEMA).iter_errors(doc))


class MatrixTests(unittest.TestCase):
    def test_matrix_validates(self):
        Draft202012Validator.check_schema(SCHEMA)
        found = errors(MATRIX)
        self.assertEqual(found, [], [e.message for e in found[:3]])

    def test_no_row_claims_execution_correctness(self):
        for row in MATRIX["rows"]:
            self.assertIs(row["execution_correctness_claimed"], False, row["id"])
            self.assertIsNone(EXECUTION_CLAIM.search(row["finding"]), row["id"])
        bad = json.loads(json.dumps(MATRIX))
        bad["rows"][0]["execution_correctness_claimed"] = True
        self.assertTrue(errors(bad), "schema must reject an execution-correctness claim")

    def test_graded_rows_carry_citations_to_pinned_sources(self):
        sources = set(MATRIX["sources"]) | {"decode"}
        pinned = {name: {f["path"] for f in src["files"]} for name, src in MATRIX["sources"].items()}
        for row in MATRIX["rows"]:
            if row["grade"] != "hypothesis":
                self.assertTrue(row["citations"], row["id"])
            for cite in row["citations"]:
                self.assertIn(cite["source"], sources, row["id"])
                if cite["source"] == "decode":
                    self.assertIn(cite["stream"], {s["id"] for s in FIXTURES["streams"]}, row["id"])
                else:
                    self.assertIn(cite["path"], pinned[cite["source"]], row["id"])
        bad = json.loads(json.dumps(MATRIX))
        bad["rows"][0]["citations"] = []
        self.assertTrue(errors(bad), "a code_found row without citations must be rejected")

    def test_matrix_covers_required_areas(self):
        areas = {row["area"] for row in MATRIX["rows"]}
        for area in ("instruction_class", "memory_model", "wave_size", "scalar_unit", "vector_unit",
                     "simulator_isa", "missing_piece"):
            self.assertIn(area, areas)
        self.assertEqual(MATRIX["decode"]["tool_version"], GOLDEN["tool"]["version"])

    def test_recommendation_keeps_gem5_and_cycle_accuracy_out(self):
        stages = {s["id"]: s for s in MATRIX["recommendation"]["stages"]}
        self.assertEqual(stages["C-gem5-adapt"]["status"], "no_go")
        self.assertEqual(stages["E-cycle"]["status"], "no_go")
        self.assertNotIn(stages["B-functional"]["status"], ("done",))


class DecodeGoldenTests(unittest.TestCase):
    def test_golden_structure(self):
        self.assertEqual(DECODE.structural_errors(GOLDEN, FIXTURES), [])

    def test_golden_shows_gate_and_explicit_unsupported_results(self):
        results = GOLDEN["results"]
        self.assertEqual(results["bvh"]["gfx1013"]["invalid_encodings"], [])
        self.assertTrue(results["bvh"]["gfx1013"]["instructions"][0].startswith("image_bvh_intersect_ray"))
        self.assertTrue(results["bvh"]["gfx1010"]["invalid_encodings"])
        for cpu in FIXTURES["cpus"]:
            unsupported = results["unsupported"][cpu]
            self.assertEqual({b["line"] for b in unsupported["invalid_encodings"]}, {1, 2}, cpu)
            self.assertEqual(unsupported["instructions"], ["s_endpgm"], cpu)
        self.assertEqual(results["scalar_vector"]["gfx1013"]["instructions"],
                         results["scalar_vector"]["gfx1010"]["instructions"])
        self.assertNotEqual(results["scalar_vector"]["gfx900"]["instructions"],
                            results["scalar_vector"]["gfx1013"]["instructions"])

    def test_fixture_streams_are_original_and_small(self):
        for stream in FIXTURES["streams"]:
            self.assertLessEqual(len(stream["bytes"]), 8, stream["id"])
            for line in stream["bytes"]:
                self.assertRegex(line, r"^(0x[0-9a-f]{2} ){3}0x[0-9a-f]{2}( (0x[0-9a-f]{2} ){3}0x[0-9a-f]{2})?$")


@unittest.skipUnless(DECODE.find_llvm_mc(), "llvm-mc not installed; golden checked structurally only")
class LiveDecodeTests(unittest.TestCase):
    def test_fresh_decode_matches_golden(self):
        mc = DECODE.find_llvm_mc()
        version = DECODE.tool_version(mc)
        if version != GOLDEN["tool"]["version"]:
            self.skipTest(f"llvm-mc {version!r} differs from recorded {GOLDEN['tool']['version']!r}")
        self.assertEqual(DECODE.generate(mc, FIXTURES)["results"], GOLDEN["results"])


if __name__ == "__main__":
    unittest.main()
