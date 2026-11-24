"""Cloud-only Python API regressions (no Rust toolchain or hardware required)."""
import hashlib
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import firmware
import server
import smu

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "firmware"
FORMSET = "11111111-2222-4333-8444-555555555555"


class ModelTests(unittest.TestCase):
    def test_every_allowlisted_scenario_is_computed(self):
        for scenario in server.SCENARIOS:
            with self.subTest(scenario=scenario):
                run = server.simulate({"scenario": scenario})
                self.assertTrue(run["success"], run["missing_assertions"])
                self.assertEqual(run["mode"], "simulation")
                self.assertEqual(run["evidence"]["origin"], "synthetic_model")
                self.assertEqual(run["evidence"]["risk_level"], "L0")
                self.assertFalse(run["source_reference"]["physical_revision_verified"])
                self.assertEqual(run["authorized_hardware_operations"], [])
                self.assertEqual(len(run["trace_sha256"]), 64)
                self.assertEqual(run, server.simulate({"scenario": scenario}))

    def test_virtual_timeout_does_not_fake_fault(self):
        r = server.simulate({"scenario": "fan_tach_loss", "max_ticks": 3, "fault_tick": 6})
        self.assertFalse(r["success"])
        self.assertIn("fault_detected", r["missing_assertions"])
        self.assertNotIn("shutdown_modeled", [e["event"] for e in r["events"]])

    def test_rejects_unauthorized_or_unbounded_inputs(self):
        bad = (
            {"scenario": "nominal_boot", "target_environment": "physical"},
            {"scenario": "nominal_boot", "approval_id": "forged"},
            {"scenario": "nominal_boot", "max_ticks": True},
            {"scenario": "nominal_boot", "max_ticks": 33},
            {"scenario": "fan_tach_loss", "fault_tick": 2},
            {"scenario": "flash_identity_conflict", "fault_tick": 4},
            {"scenario": "arbitrary_script"},
            {"scenario": "nominal_boot", "variant_profile": "secret"},
            ["nominal_boot"],
        )
        for request in bad:
            with self.subTest(request=request), self.assertRaises(ValueError):
                server.simulate(request)

    def test_preserves_alternative_component_claims(self):
        catalog = {c["designator"]: c for c in server.component_catalog()}
        self.assertIn("Macronix", catalog["BIOS_A1"]["gencad_part"])
        self.assertIn("25Q168JVSQ", catalog["BIOS_A1"]["community_part"])
        self.assertEqual(catalog["SIO1_R"]["community_part"], "Macronix MX25L4006E")
        self.assertTrue(all(not c["physical_identity_verified"] for c in catalog.values()))
        c = server.simulate({"scenario": "flash_identity_conflict", "variant_profile": "community"})
        self.assertEqual(c["final_state"]["system"], "review_required")
        self.assertEqual(c["selected_flash_claims"]["SIO1_R"], "Macronix MX25L4006E (source claim)")

    def test_boot_events_cite_the_boot_chain_graph(self):
        run = server.simulate({"scenario": "nominal_boot"})
        names = [e["event"] for e in run["events"]]
        for fictional in ("firmware_fixture_ready", "sio_fixture_ready", "training_fixture_completed", "apu_ready"):
            self.assertNotIn(fictional, names)
        stages = [e for e in run["events"] if e["event"] == "boot_stage_modeled"]
        doc = server.BOOT_CHAIN["doc"]
        self.assertEqual({e["boot_chain"]["stage"] for e in stages}, {s["id"] for s in doc["stages"]})
        position = {e["boot_chain"]["stage"]: i for i, e in enumerate(stages)}
        for edge in doc["edges"]:
            self.assertLess(position[edge["from"]], position[edge["to"]], edge["id"])
        for event in stages:
            cite = event["boot_chain"]
            self.assertEqual(cite["status"], "modeled_unverified")
            self.assertFalse(cite["authentic_gate_satisfied"])
            self.assertTrue(cite["authentic_gate_requires"])
            self.assertTrue(cite["interfaces"])
            for item in cite["entries"] + cite["interfaces"] + cite["incoming_edges"]:
                self.assertIn(item["grade"], server.GRADES)
            for edge in cite["incoming_edges"]:
                self.assertTrue(edge["sources"])
        by_stage = {e["boot_chain"]["stage"]: e["boot_chain"] for e in stages}
        self.assertIn("psp-0x01", by_stage["psp-bootloader"]["unknown_entries"])
        self.assertIsNone(by_stage["onchip-bootrom"]["weakest_incoming_grade"])
        self.assertEqual(by_stage["smu-firmware-load"]["weakest_incoming_grade"], "hypothesis")
        for sibling in ("psp-secure-os", "smu-firmware-load", "abl-silicon-init"):
            self.assertEqual(by_stage[sibling]["order_among_siblings"], "arbitrary")
        self.assertNotIn("order_among_siblings", by_stage["psp-bootloader"])
        ref = run["source_reference"]["boot_chain_model"]
        self.assertEqual(ref["sha256"], hashlib.sha256(server.BOOT_CHAIN_PATH.read_bytes()).hexdigest())
        self.assertFalse(ref["ordering_observed_on_board"])

    def test_memory_failure_is_injected_at_the_abl_stage(self):
        run = server.simulate({"scenario": "memory_training_failure"})
        failed = [e for e in run["events"] if e["event"] == "training_failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["boot_chain"]["stage"], "abl-silicon-init")
        self.assertEqual(failed[0]["boot_chain"]["status"], "synthetic_fault_injected")
        self.assertFalse(failed[0]["boot_chain"]["authentic_gate_satisfied"])
        stages = {e["boot_chain"]["stage"] for e in run["events"] if e["event"] == "boot_stage_modeled"}
        self.assertNotIn("host-agesa-pei", stages)

    def test_boot_chain_loader_fails_closed(self):
        good = json.loads(server.BOOT_CHAIN_PATH.read_text())
        mutations = (
            lambda d: d.update(ordering_observed_on_board=True),
            lambda d: d.update(board_physically_validated=True),
            lambda d: d["stages"][0]["authentic_gate"].update(satisfied=True),
            lambda d: d["edges"][0].update(grade="observed"),
            lambda d: d["edges"][0].update(sources=[]),
            lambda d: d["edges"].append({"id": "x", "from": "host-agesa-dxe", "to": "onchip-bootrom",
                                         "grade": "hypothesis", "sources": [{"source": "x"}]}),
            lambda d: d["stages"].pop(),
            lambda d: d.update(schema_version="0.2"),
            lambda d: d["stages"][0].update(status="observed"),
            lambda d: d["edges"][0].update(to="not-a-stage"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chain.json"
            for mutate in mutations:
                doc = json.loads(json.dumps(good))
                mutate(doc)
                path.write_text(json.dumps(doc))
                with self.subTest(), self.assertRaises(ValueError):
                    server.load_boot_chain(path)

    def test_boot_chain_loader_errors_are_specific(self):
        good = json.loads(server.BOOT_CHAIN_PATH.read_text())
        cases = (
            (lambda d: d["stages"][0].update(status="observed"), "unsupported status"),
            (lambda d: d["edges"][0].update(to="not-a-stage"), "unknown stage"),
            (lambda d: d["edges"][0].update(**{"from": "not-a-stage"}), "unknown stage"),
            (lambda d: d["edges"][0].update(grade="observed"), "unsupported grade"),
            (lambda d: d["edges"][0].update(sources=[]), "missing a source"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chain.json"
            for mutate, message in cases:
                doc = json.loads(json.dumps(good))
                mutate(doc)
                path.write_text(json.dumps(doc))
                with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                    server.load_boot_chain(path)

    def test_model_version_marks_smu_model_references(self):
        # v0.2 introduced boot-chain events; v0.3 added smu_model citations to the SMU-load stage;
        # v0.4 (LAB-014) adds a basis label to every event, final_state value and modeled assertion.
        self.assertEqual(server.simulate({"scenario": "nominal_boot"})["model_version"], "python-control-v0.4")

    def test_smu_load_stage_cites_smu_model_without_observation(self):
        run = server.simulate({"scenario": "nominal_boot"})
        cited = [e for e in run["events"] if "smu_model" in e]
        self.assertEqual(len(cited), 1)
        event = cited[0]
        self.assertEqual(event["boot_chain"]["stage"], "smu-firmware-load")
        ref = event["smu_model"]
        self.assertEqual(ref["status"], "modeled_unverified")
        self.assertEqual(ref["messages_sent"], 0)
        self.assertIs(ref["power_behavior_verified"], False)
        self.assertEqual(ref["classification"]["verification"], "unverified")
        self.assertEqual(ref["target_firmware"], "fw.p300.psp08")
        self.assertEqual({f["entry_type"] for f in ref["firmware_entries"]}, {"0x08", "0x12"})
        for entry in ref["firmware_entries"]:
            self.assertEqual(entry["executing_slot"], "unknown")
            self.assertIn("dis.second_smu_slot", entry["disagreements"])
            self.assertIn(entry["evidence"]["strongest"], server.GRADES)
        self.assertEqual({i["id"] for i in ref["interfaces"]}, {"if.driver_mailbox", "if.smu_q0"})
        self.assertEqual(len(ref["kernel_mapped_messages"]), 11)
        smu_ref = run["source_reference"]["smu_model"]
        self.assertEqual(smu_ref["sha256"], hashlib.sha256(smu.DEFAULT_MODEL_PATH.read_bytes()).hexdigest())
        self.assertIs(smu_ref["power_behavior_verified"], False)
        self.assertTrue(any("CAP-020" in line for line in run["limitations"]))

    def test_smu_citation_follows_the_stage(self):
        # Scenarios that never reach the boot stages carry no SMU citation.
        for scenario in ("power_good_timeout", "flash_identity_conflict"):
            run = server.simulate({"scenario": scenario})
            self.assertFalse([e for e in run["events"] if "smu_model" in e], scenario)

    def test_replay_uses_stable_semantic_focus(self):
        request = {"actions": ["navigate_right", "confirm", "navigate_right", "back", "navigate_left"]}
        r = server.replay_scene(request)
        self.assertEqual(r, server.replay_scene(request))
        self.assertEqual(r["events"][0]["focus_id"], "home.media")
        self.assertEqual(r["events"][2]["focus_id"], "home.media")
        self.assertEqual(r["final_state"]["focus_id"], "home.games")
        self.assertEqual(r["authorized_hardware_operations"], [])
        for req in ({"actions": ["firmware_flash"]}, {"actions": ["back"] * 65}, {"commands": []}):
            with self.subTest(req=req), self.assertRaises(ValueError):
                server.replay_scene(req)


class FirmwareModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profiles = firmware.load_profiles(str(FIXTURES))
        cls.model = cls.profiles["synthetic-stock"]

    def test_loads_synthetic_profiles_and_summarizes(self):
        self.assertEqual(sorted(self.profiles), ["synthetic-modified", "synthetic-stock"])
        summary = self.model.summary()
        self.assertEqual([t["title"] for t in summary["top_level_tabs"]], ["Main", "Child", "Main"])
        self.assertEqual(summary["evidence"]["verification"], "unverified")
        mod = self.profiles["synthetic-modified"].summary()["modification"]
        self.assertEqual(mod["menu_reference_changes"][0]["other_refs"][0]["target_form_id"], 3)
        self.assertEqual(firmware.load_profiles(None), {})

    def test_form_view_reads_nvram_and_evaluates_conditions(self):
        view = self.model.form_view(FORMSET, 1)
        items = {i["prompt"]: i for i in view["items"] if i["kind"] != "subtitle"}
        self.assertEqual(items["Mode"]["current_value"], 1)
        self.assertEqual(items["Level"]["current_value"], 40)
        self.assertEqual(items["Level"]["visibility"], "visible")
        self.assertIs(items["Feature"]["current_value"], True)
        self.assertEqual(items["Child page"]["target"], {"formset_guid": FORMSET, "form_id": 2, "resolved": True})
        with self.assertRaises(firmware.SettingsError):
            self.model.form_view(FORMSET, 99)

    def test_settings_follow_menu_rules_on_an_ephemeral_copy(self):
        r = self.model.apply_settings({"changes": [
            {"formset_guid": FORMSET, "question_id": 0x11, "value": 70},
            {"formset_guid": FORMSET, "question_id": 0x10, "value": 0},
            {"formset_guid": FORMSET, "question_id": 0x11, "value": 50},
            {"formset_guid": FORMSET, "question_id": 0x12, "value": False},
        ]})
        self.assertEqual([x["accepted"] for x in r["results"]], [True, True, False, True])
        self.assertIn("suppressed", r["results"][2]["reason"])
        self.assertFalse(r["accepted"])
        self.assertEqual(r["variable_changes"][0]["changed_bytes"], [
            {"offset": 0, "before": 1, "after": 0}, {"offset": 2, "before": 40, "after": 70},
            {"offset": 4, "before": 1, "after": 0}])
        self.assertFalse(r["persisted"])
        self.assertEqual(r["authorized_hardware_operations"], [])
        self.assertEqual(self.model.form_view(FORMSET, 1)["items"][1]["current_value"], 1)

    def test_settings_reject_values_outside_the_menu(self):
        cases = ((0x10, 2, "not a visible option"), (0x11, 15, "step"), (0x11, 110, "outside"),
                 (0x12, 1, "true or false"), (0x13, 1, "no modeled storage"), (0x99, 1, "unknown"))
        for qid, value, reason in cases:
            with self.subTest(qid=qid, value=value):
                r = self.model.apply_settings({"changes": [{"formset_guid": FORMSET, "question_id": qid, "value": value}]})
                self.assertFalse(r["accepted"])
                self.assertIn(reason, r["results"][0]["reason"])
        for bad in ({"changes": []}, {"changes": [{"question_id": 1}]}, {"changes": [], "flash": True},
                    {"changes": [{"formset_guid": FORMSET, "question_id": 0x10, "value": 0}] * 65}):
            with self.subTest(bad=bad), self.assertRaises(firmware.SettingsError):
                self.model.apply_settings(bad)

    def test_bundled_exports_load_with_provenance(self):
        bundled = firmware.load_profiles(str(Path(__file__).resolve().parent / "profiles"))
        summary = bundled["chipset-menu-p3.00"].summary()
        self.assertEqual(summary["value_source"], "ifr_default_reconstruction")
        self.assertEqual([t["title"] for t in summary["top_level_tabs"]][2], "Chipset")
        self.assertIn("hardware behavior unverified", summary["configuration_status"])

    def test_malformed_profiles_fail_closed(self):
        good = json.loads((FIXTURES / "synthetic-stock.json").read_text())
        for mutate in (lambda d: d.update(profile_kind="other"),
                       lambda d: d.update(label="../escape"),
                       lambda d: d["evidence"].update(verification="independently_verified"),
                       lambda d: d.update(schema_version="0.2"),
                       lambda d: d.pop("extractor"),
                       lambda d: d["setup_menus"][0]["forms"][0]["items"][1].update(offset=8)):
            doc = json.loads(json.dumps(good))
            mutate(doc)
            with self.subTest(), self.assertRaises(firmware.ProfileError):
                firmware.validate_profile(doc, "test")


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.FIRMWARE.update(firmware.load_profiles(str(FIXTURES)))
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.httpd.server_address[1])

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        server.FIRMWARE.clear()

    def get(self, path):
        with urlopen(self.base + path, timeout=4) as response:
            return response.status, response.headers, response.read()

    def post(self, path, obj):
        data = json.dumps(obj).encode()
        return urlopen(Request(self.base + path, data=data,
                               headers={"Content-Type": "application/json"},
                               method="POST"), timeout=4)

    def test_endpoints_and_workbench(self):
        _, _, html = self.get("/")
        self.assertIn(b"Engineering Workbench", html)
        self.assertIn(b"NO BOARD CONNECTED", html)
        for path in ("/healthz", "/v1/model", "/v1/components", "/v1/scenarios", "/v1/scene"):
            status, _, content = self.get(path)
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(content))
        _, _, body = self.get("/v1/self-test")
        result = json.loads(body)
        self.assertTrue(result["passed"])
        self.assertEqual(result["test_count"], 7)

    def test_http_smu_model_is_read_only_and_bounded(self):
        status, _, body = self.get("/v1/smu")
        doc = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual((doc["mode"], doc["messages_sent"], doc["physical_device_accessed"]), ("MODEL_ONLY", 0, False))
        self.assertEqual(doc["summary"]["hardware_access"], "none")
        self.assertIs(doc["summary"]["power_behavior_verified"], False)
        self.assertTrue(doc["power_states"] and doc["clock_domains"] and doc["disagreements"])
        for state in doc["power_states"]:
            self.assertIn(state["evidence"]["strongest"], server.GRADES)
        _, _, body = self.get("/v1/smu/messages?interface=if.smu_q0")
        rows = json.loads(body)["messages"]
        self.assertTrue(rows and all(r["interface"] == "if.smu_q0" for r in rows))
        _, _, body = self.get("/v1/smu/messages/if.smu_q3/0x98")
        message = json.loads(body)["message"]
        self.assertEqual(message["simulator_response"], "unmodeled")
        self.assertIn("arbitrary_smn_write", message["hazards"])
        _, _, body = self.get("/v1/smu/disagreements")
        self.assertTrue(all(len(d["positions"]) >= 2 for d in json.loads(body)["disagreements"]))
        for path, code in (("/v1/smu/messages/if.smu_q9/0x01", 404), ("/v1/smu/messages/if.smu_q0/0xFF", 404),
                           ("/v1/smu/messages?interface=if.nowhere", 404), ("/v1/smu/registers", 404),
                           ("/v1/smu?send=1", 400), ("/v1/smu/messages?interface=a&interface=b", 400),
                           ("/v1/smu?a&b&c&d&e", 400), ("/v1/smu/messages?" + "&".join(["interface=if.smu_q0"] * 6), 400)):
            with self.subTest(path=path), self.assertRaises(HTTPError) as err:
                self.get(path)
            self.assertEqual(err.exception.code, code)
            if code == 400:
                self.assertEqual(json.loads(err.exception.read()),
                                 {"error": "unsupported query parameter", "mode": "MODEL_ONLY"})

    def test_http_fidelity_gates_are_read_only(self):
        status, _, body = self.get("/v1/fidelity")
        view = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(view["mode"], "MODEL_ONLY")
        self.assertEqual(len(view["negative_experiments"]), 4)
        self.assertFalse(view["claims"]["hardware_fidelity_claimed"])
        with self.assertRaises(HTTPError) as err:
            self.post("/v1/fidelity", {"status": "met"})
        self.assertEqual(err.exception.code, 404)

    def test_fidelity_view_leaves_simulation_traces_unchanged(self):
        before = server.simulate({"scenario": "nominal_boot"})["trace_sha256"]
        server.FIDELITY.view()
        self.assertEqual(server.simulate({"scenario": "nominal_boot"})["trace_sha256"], before)

    def test_http_qemu_lab_is_off_by_default(self):
        # The test process has no BC250_QEMU_ENABLED, like the public deployment.
        _, _, body = self.get("/v1/qemu")
        status = json.loads(body)
        self.assertFalse(status["enabled"])
        self.assertIn("not available in this deployment", status["reason"])
        self.assertIs(status["bc250_hardware"], False)
        with self.assertRaises(HTTPError) as err:
            self.get("/v1/qemu/run")
        self.assertEqual(err.exception.code, 503)
        self.assertIn("not available in this deployment", json.loads(err.exception.read())["error"])
        with self.assertRaises(HTTPError) as err:
            self.get("/v1/qemu/report")
        self.assertEqual(err.exception.code, 503)
        with self.assertRaises(HTTPError) as err:
            self.post("/v1/qemu/runs", {"experiment": "alpine_boot"})
        self.assertEqual(err.exception.code, 503)
        with self.assertRaises(HTTPError) as err:
            self.post("/v1/qemu/runs", {"experiment": "alpine_boot", "command": "sh"})
        self.assertEqual(err.exception.code, 400)

    def test_qemu_runs_are_loopback_only(self):
        for host in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            self.assertTrue(server.loopback_client(host))
        for host in ("10.0.0.5", "192.168.1.20", "0.0.0.0", "", "127.0.0.2"):
            self.assertFalse(server.loopback_client(host))

    def test_http_qemu_run_results_require_loopback_when_enabled(self):
        lab = Mock(enabled=True)
        lab.run_view.return_value = {"console": {"text": "synthetic serial output"}}
        lab.report.return_value = {"inventory": {"arch": "synthetic"}}
        with patch.object(server, "QEMU_LAB", lab):
            with patch.object(server, "loopback_client", return_value=False):
                for path in ("/v1/qemu/run?since=4", "/v1/qemu/report"):
                    with self.subTest(path=path):
                        with self.assertRaises(HTTPError) as err:
                            self.get(path)
                        with err.exception as response:
                            self.assertEqual(response.code, 403)
                            self.assertIn("only from this machine", json.loads(response.read())["error"])
                lab.run_view.assert_not_called()
                lab.report.assert_not_called()
            for path, expected in (("/v1/qemu/run?since=4", lab.run_view.return_value),
                                   ("/v1/qemu/report", lab.report.return_value)):
                with self.subTest(path=path):
                    status, _, body = self.get(path)
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(body), expected)
        lab.run_view.assert_called_once_with(4)
        lab.report.assert_called_once_with()

    def test_http_interactive_input_is_local_only(self):
        with self.assertRaises(HTTPError) as err:
            self.post("/v1/qemu/input", {"text": "ls\n"})
        self.assertEqual(err.exception.code, 503)  # lab off by default
        lab = Mock(enabled=True)
        lab.send_input.return_value = {"queued": 3}
        lab.send_input.side_effect = None
        with patch.object(server, "QEMU_LAB", lab):
            with patch.object(server, "loopback_client", return_value=False):
                for path, body in (("/v1/qemu/input", {"text": "ls\n"}), ("/v1/qemu/stop", {})):
                    with self.subTest(path=path), self.assertRaises(HTTPError) as err:
                        self.post(path, body)
                    self.assertEqual(err.exception.code, 403)
            lab.send_input.assert_not_called()
            with self.post("/v1/qemu/input", {"text": "ls\n"}) as response:
                self.assertEqual(json.loads(response.read()), {"queued": 3})
            lab.send_input.assert_called_once_with("ls\n")
            for body in ({"text": "ls", "shell": True}, {"cmd": "ls"}):
                with self.subTest(body=body), self.assertRaises(HTTPError) as err:
                    self.post("/v1/qemu/input", body)
                self.assertEqual(err.exception.code, 400)
            lab.stop_interactive.side_effect = server.qemu_lab.LabBusy("no interactive shell is running")
            with self.assertRaises(HTTPError) as err:
                self.post("/v1/qemu/stop", {})
            self.assertEqual(err.exception.code, 409)

    def test_http_simulation_and_scene_replay(self):
        with self.post("/v1/simulations", {"scenario": "fan_tach_loss"}) as response:
            result = json.loads(response.read())
        self.assertTrue(result["success"])
        self.assertEqual(result["final_state"]["system"], "shutdown")
        with self.post("/v1/scene/replay", {"actions": ["navigate_right", "confirm"]}) as response:
            state = json.loads(response.read())["final_state"]
        self.assertEqual(state["opened_id"], "home.media")

    def test_http_rejects_physical_attempt_and_excess_body(self):
        with self.assertRaises(HTTPError) as err:
            self.post("/v1/simulations", {"scenario": "nominal_boot", "target_environment": "physical"})
        self.assertEqual(err.exception.code, 400)
        request = Request(self.base + "/v1/simulations",
                          data=json.dumps({"scenario": "nominal_boot", "note": "x" * 9000}).encode(),
                          method="POST", headers={"Content-Type": "application/json"})
        with self.assertRaises(HTTPError) as err:
            urlopen(request, timeout=4)
        self.assertEqual(err.exception.code, 413)

    def test_http_firmware_menu_and_settings(self):
        _, _, body = self.get("/v1/firmware")
        self.assertEqual([p["label"] for p in json.loads(body)["profiles"]],
                         ["synthetic-modified", "synthetic-stock"])
        _, _, body = self.get("/v1/firmware/synthetic-stock")
        self.assertEqual(len(json.loads(body)["forms"]), 3)
        _, _, body = self.get(f"/v1/firmware/synthetic-stock/forms/{FORMSET}/1")
        self.assertEqual(json.loads(body)["title"], "Main")
        change = {"changes": [{"formset_guid": FORMSET, "question_id": 16, "value": 0}]}
        with self.post("/v1/firmware/synthetic-stock/settings", change) as response:
            result = json.loads(response.read())
        self.assertTrue(result["accepted"])
        for path in ("/v1/firmware/missing", f"/v1/firmware/synthetic-stock/forms/{FORMSET}/99",
                     "/v1/firmware/synthetic-stock/forms/x/1/extra"):
            with self.subTest(path=path), self.assertRaises(HTTPError) as err:
                self.get(path)
            self.assertEqual(err.exception.code, 404)
        with self.assertRaises(HTTPError) as err:
            self.post("/v1/firmware/synthetic-stock/settings", {"changes": [], "flash": True})
        self.assertEqual(err.exception.code, 400)

    def test_http_run_history_records_simulations_and_settings(self):
        before = json.loads(self.get("/v1/runs")[2])
        self.assertIs(before["persisted"], False)
        with self.post("/v1/simulations", {"scenario": "watchdog_timeout", "variant_profile": "community"}) as response:
            sim = json.loads(response.read())
        change = {"changes": [{"formset_guid": FORMSET, "question_id": 16, "value": 0}]}
        with self.post("/v1/firmware/synthetic-stock/settings", change) as response:
            response.read()
        with self.post("/v1/scene/replay", {"actions": ["confirm"]}) as response:
            response.read()
        view = json.loads(self.get("/v1/runs")[2])
        newest, previous = view["runs"][0], view["runs"][1]
        self.assertEqual((newest["kind"], previous["kind"]), ("firmware_settings", "simulation"))
        self.assertEqual(len(view["runs"]), min(len(before["runs"]) + 2, view["capacity"]))  # scene replays are not runs
        self.assertEqual(previous["summary"]["scenario"], "watchdog_timeout")
        self.assertEqual(previous["summary"]["trace_sha256"], sim["trace_sha256"])
        self.assertEqual(newest["summary"]["accepted"], 1)
        self.assertEqual(view["qemu_runs"], [])
        detail = json.loads(self.get(f"/v1/runs/{previous['id']}")[2])
        self.assertEqual(detail["result"], sim)
        self.assertEqual(detail["request"]["variant_profile"], "community")
        for path in ("/v1/runs/999999999", "/v1/runs/x", "/v1/runs/1/extra"):
            with self.subTest(path=path), self.assertRaises(HTTPError) as err:
                self.get(path)
            self.assertEqual(err.exception.code, 404)

    def test_http_project_history_is_the_bundled_export(self):
        local = json.loads(self.get("/v1/history")[2])
        self.assertEqual(local, server.HISTORY)
        self.assertTrue(local["fidelity_history"] and local["records"] and local["tickets"])
        with patch.object(server, "loopback_client", return_value=False):
            self.assertEqual(json.loads(self.get("/v1/history")[2]), local)

    def test_workbench_routes_every_workspace_to_its_own_page(self):
        html = self.get("/")[2].decode()
        for page in ("experiment", "hardware", "console", "evidence", "firmware", "qemu", "fidelity", "board", "profiles"):
            with self.subTest(page=page):
                self.assertIn(f'data-nav="{page}"', html)
                self.assertIn(f'data-page="{page}"', html)
        self.assertNotIn("scrollIntoView({behavior", html)
        self.assertNotIn('class="navbtn" disabled', html)


if __name__ == "__main__":
    unittest.main()
