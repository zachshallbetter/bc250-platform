"""LAB-014: the L0 experiment runner is a separate legacy power/fan fixture, not the workbench model.

These tests pin the boundary between tools/sim_experiment.py, its paused Rust parity
partner (crates/bc250-sim), and the cloud workbench's evidence-cited boot model
(CAP-021). They build no Rust and touch no hardware.
"""
import copy
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
_runner_spec = importlib.util.spec_from_file_location("sim_experiment", ROOT / "tools/sim_experiment.py")
RUNNER = importlib.util.module_from_spec(_runner_spec)
_runner_spec.loader.exec_module(RUNNER)

SERVER_DIR = ROOT / "apps/bc250-cloud/python"
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))  # server.py imports its sibling firmware module
_server_spec = importlib.util.spec_from_file_location("bc250_server_vocab", SERVER_DIR / "server.py")
SERVER = importlib.util.module_from_spec(_server_spec)
_server_spec.loader.exec_module(SERVER)

# Event names the workbench retired when it adopted the boot-chain model (CAP-021, PR #119).
RETIRED_WORKBENCH_EVENTS = {"firmware_fixture_ready", "sio_fixture_ready", "training_fixture_completed", "apu_ready"}
MANIFESTS = ("nominal-boot.json", "fan-tach-loss.json", "power-good-timeout.json")


def manifest(name):
    return json.loads((ROOT / "experiments/examples" / name).read_text(encoding="utf-8"))


def all_runs():
    """Every example manifest, plus each synthetic fault at several ticks."""
    runs = [RUNNER.run_simulation(manifest(name)) for name in MANIFESTS]
    for fault in sorted(RUNNER.FAULTS):
        for tick in (1, 2, 3, 5):
            m = copy.deepcopy(manifest("nominal-boot.json"))
            m["simulation_inputs"] = {"fault": fault, "fault_tick": tick}
            runs.append(RUNNER.run_simulation(m))
    return runs


class LegacyFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = all_runs()

    def test_events_stay_in_the_legacy_vocabulary(self):
        seen = set()
        for run in self.runs:
            for event in run["events"]:
                self.assertEqual(set(event), {"tick", "subsystem", "event"}, event)
                seen.add((event["subsystem"], event["event"]))
        self.assertLessEqual(seen, RUNNER.EVENT_VOCABULARY)
        self.assertEqual(seen, RUNNER.EVENT_VOCABULARY, "every vocabulary entry should be reachable")

    def test_no_workbench_boot_stage_vocabulary(self):
        names = {event["event"] for run in self.runs for event in run["events"]}
        self.assertNotIn("boot_stage_modeled", names)
        self.assertFalse(names & RETIRED_WORKBENCH_EVENTS)

    def test_out_of_vocabulary_event_fails_closed(self):
        board = RUNNER.SyntheticBoard()
        for subsystem, name in (("boot", "firmware_ready"), ("U25", "boot_stage_modeled"), ("GDDR6", "apu_ready")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                board.event(0, subsystem, name)
        self.assertEqual(board.events, [])

    def test_evidence_names_the_boundary(self):
        schema = json.loads((ROOT / "schemas/evidence.schema.json").read_text(encoding="utf-8"))
        for run in self.runs[:len(MANIFESTS)]:
            self.assertIn(RUNNER.LEGACY_LIMITATION, run["limitations"])
            self.assertEqual(run["classification"]["origin"], "synthetic_model")
            self.assertEqual(list(Draft202012Validator(schema).iter_errors(run)), [])


class RelationTests(unittest.TestCase):
    def test_rust_bc250_sim_emits_the_same_vocabulary(self):
        """Static check of the paused parity partner; no cargo build."""
        src = (ROOT / "crates/bc250-sim/src/lib.rs").read_text(encoding="utf-8")
        emitted = set(re.findall(r'emit\(tick, "(\w+)", "(\w+)"\)', src))
        self.assertEqual(emitted, set(RUNNER.EVENT_VOCABULARY))

    def test_shared_scenario_names_do_not_imply_parity(self):
        self.assertLessEqual(set(RUNNER.SCENARIOS), set(SERVER.SCENARIOS))
        for scenario in RUNNER.SCENARIOS:
            workbench = SERVER.simulate({"scenario": scenario})
            legacy = RUNNER.run_simulation(manifest(scenario.replace("_", "-") + ".json"))
            with self.subTest(scenario=scenario):
                self.assertNotEqual(workbench["trace_sha256"], legacy["trace_sha256"])
                self.assertFalse(any("boot_chain" in e for e in legacy["events"]))
                if scenario == "nominal_boot":
                    self.assertTrue(any(e["event"] == "boot_stage_modeled" for e in workbench["events"]))

    def test_paused_rust_models_are_recorded(self):
        doc = (ROOT / "docs/SIMULATION.md").read_text(encoding="utf-8")
        section = doc.split("## Runner and Rust model status", 1)
        self.assertEqual(len(section), 2, "docs/SIMULATION.md must record the runner and Rust status")
        status = section[1].split("\n## ", 1)[0]
        for needle in ("tools/sim_experiment.py", "crates/bc250-sim", "apps/bc250-cloud/src/model.rs", "paused",
                       "LAB-014"):
            self.assertIn(needle, status)
        model_rs = (ROOT / "apps/bc250-cloud/src/model.rs").read_text(encoding="utf-8")
        if any(name in model_rs for name in RETIRED_WORKBENCH_EVENTS):
            self.assertIn("retired", status)


if __name__ == "__main__":
    unittest.main()
