"""Local-only QEMU experiment lab for the workbench (VIRT-009).

Runs one allowlisted experiment at a time through the repository's QEMU harness
(tools/qemu_smoke.py, tools/pci_spike.py): a generic x86-64 Linux guest on QEMU's
q35 machine under TCG, with no network, snapshot mode, a fixed timeout and bounded
output. The guest is NOT a BC-250, an AMD Robin APU or its firmware.

The lab is off unless all of these hold, and every route says why when it is off:
* BC250_QEMU_ENABLED=1;
* BC250_QEMU_IMAGE names a file whose SHA-256 equals the image pinned in
  research/virt/qemu-baseline/generic-qemu-manifest.json;
* the harness files exist next to this app (they are not in the deployed image);
* a qemu-system-x86_64 binary is found (BC250_QEMU_BINARY or PATH).

Requests choose only an experiment name from EXPERIMENTS. No request text reaches a
command line, the guest or a shell; the harness types its own fixed scripts.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

ENV_ENABLED, ENV_IMAGE, ENV_BINARY = "BC250_QEMU_ENABLED", "BC250_QEMU_IMAGE", "BC250_QEMU_BINARY"


def repo_root(app_dir: Path) -> Path:
    """The checkout root when the app runs from apps/bc250-cloud/python; the app folder itself otherwise
    (the deployed image puts the app at /app, where no harness exists)."""
    return app_dir.parents[2] if len(app_dir.parents) > 2 and app_dir.parent.name == "bc250-cloud" else app_dir


REPO_ROOT = repo_root(Path(__file__).resolve().parent)
SMOKE_PATH = REPO_ROOT / "tools" / "qemu_smoke.py"
SPIKE_PATH = REPO_ROOT / "tools" / "pci_spike.py"
TRACE_PATH = REPO_ROOT / "tools" / "qemu_trace.py"
REPLAY_PATH = REPO_ROOT / "research" / "virt" / "trace-replay" / "edu-replay.json"
MAX_BUS_EVENTS_SHOWN = 400
BASELINE_PATH = REPO_ROOT / "research" / "virt" / "qemu-baseline" / "generic-qemu-manifest.json"
LABEL = "Generic QEMU q35 guest under TCG. NOT BC-250 hardware, NOT an AMD Robin APU, NOT BC-250 firmware."
RUN_TIMEOUT_SECONDS = 180
MAX_CONSOLE_BYTES = 256 * 1024
MAX_CHUNK_BYTES = 64 * 1024
EVIDENCE = {"origin": "derived_analysis", "verification": "unverified",
            "availability": "not_assessed", "risk_level": "L0"}
# Emulator-run report (schemas/emulator-run.schema.json): kept apart from the MODEL_ONLY simulation
# evidence envelope (schemas/evidence.schema.json), which only synthetic-model runs may use.
REPORT_SCHEMA_VERSION = "0.1"
REPORT_LIMITATIONS = (
    "Generic QEMU q35 machine with the qemu64 CPU under TCG; it shows nothing about BC-250 or AMD Robin behavior.",
    "No BC-250 ROM, firmware, passthrough, host device or physical board was used.",
    "Console text and bus events are real emulator output from one run; runs are not replay-deterministic.",
    "The edu device is QEMU's own PCI test device, not a Robin GPU or BC-250 register.",
)
EXPERIMENTS = {
    "alpine_boot": {
        "title": "Boot generic Linux guest",
        "description": "Boot the pinned Alpine live ISO, read CPU, PCI and ACPI inventory over serial, power off.",
        "issue": "VIRT-001", "needs_probe_builder": False,
    },
    "edu_device_trace": {
        "title": "Trace QEMU edu test device",
        "description": "Boot the same guest with QEMU's edu PCI test device and run the allowlisted register sequence.",
        "issue": "VIRT-003", "needs_probe_builder": True,
    },
}
# Boot stages recognised in the guest's serial console, in boot order. QEMU's firmware and the
# kernel log print to the (absent) display, so only stages visible on serial are listed. Each is a
# text match on QEMU's generic guest, not a BC-250 boot stage.
STAGES = (
    ("bootloader", "ISO bootloader prompt", re.compile(r"ISOLINUX|SYSLINUX|^boot:", re.M)),
    ("kernel_userspace", "Linux kernel and Alpine userspace running (login banner)",
     re.compile(r"Welcome to Alpine Linux|Kernel \S+ on \S+")),
    ("login_prompt", "Serial login prompt", re.compile(r"login:")),
    ("logged_in", "Harness logged in as the live image's root", re.compile(r"Welcome to Alpine!")),
    ("guest_script", "Fixed harness script started", re.compile(r"@@(BC250-SMOKE|SPIKE)-BEGIN@@")),
    ("script_complete", "Harness script output complete", re.compile(r"@@(BC250-SMOKE|SPIKE)-END@@")),
)
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]")


class LabUnavailable(RuntimeError):
    """The lab is disabled or blocked in this deployment."""


class LabBusy(RuntimeError):
    """Another experiment is running."""


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def pinned_image_sha256(path: Path = BASELINE_PATH) -> str | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))["image"]["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def pinned_bus_hash(path: Path = REPLAY_PATH) -> str | None:
    """Normalized edu bus-trace hash recorded by the VIRT-005 replay, if that record passed."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    value = doc.get("normalized_hash") if isinstance(doc, dict) and doc.get("passed") is True else None
    return value if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) else None


def stages_reached(console: str, result: dict | None = None) -> list:
    stages = [{"id": sid, "label": label, "reached": bool(rx.search(console)),
               "basis": "text seen in generic QEMU guest serial output"} for sid, label, rx in STAGES]
    result = result or {}
    stages.append({"id": "powered_off", "label": "Guest powered off and QEMU exited",
                   "reached": result.get("qemu_exit_code") == 0 and stages[-1]["reached"],
                   "basis": "QEMU exit status 0 after the harness sent poweroff"})
    return stages


class _Run:
    def __init__(self, run_id: int, experiment: str):
        self.id, self.experiment = run_id, experiment
        self.state = "running"
        self.console = ""
        self.truncated = False
        self.result: dict = {}
        self.lock = threading.Lock()

    def append(self, text: str) -> None:
        with self.lock:
            room = MAX_CONSOLE_BYTES - len(self.console)
            if room <= 0:
                self.truncated = True
                return
            if len(text) > room:
                text, self.truncated = text[:room], True
            self.console += text


class QemuLab:
    """One lab per process. All state is in memory; nothing is persisted."""

    def __init__(self, env=None, expected_image_sha256: str | None = None, smoke_path: Path = SMOKE_PATH,
                 spike_path: Path = SPIKE_PATH, trace_path: Path = TRACE_PATH):
        env = os.environ if env is None else env
        self._lock = threading.Lock()
        self._run: _Run | None = None
        self._next_id = 1
        self._thread: threading.Thread | None = None
        self.smoke = self.spike = self.trace = None
        self.image = self.qemu = None
        self.image_sha256 = self.qemu_version = None
        self.experiment_blocks: dict = {}
        self.enabled, self.reason = self._configure(env, expected_image_sha256, smoke_path, spike_path, trace_path)

    def _configure(self, env, expected_sha, smoke_path, spike_path, trace_path) -> tuple:
        if env.get(ENV_ENABLED) != "1":
            return False, f"not available in this deployment: the local QEMU lab is off ({ENV_ENABLED} is not 1)"
        if not Path(smoke_path).is_file():
            return False, "not available in this deployment: the QEMU harness (tools/qemu_smoke.py) is not present"
        image = env.get(ENV_IMAGE)
        if not image or not Path(image).is_file():
            return False, f"blocked: {ENV_IMAGE} does not name an image file"
        expected = (expected_sha or pinned_image_sha256() or "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            return False, "blocked: no pinned image SHA-256 is available to verify against"
        actual = _sha256(Path(image))
        if actual != expected:
            return False, "blocked: the image SHA-256 does not match the pinned generic guest image"
        qemu = env.get(ENV_BINARY) or shutil.which("qemu-system-x86_64")
        if not qemu or not Path(qemu).is_file():
            return False, "blocked: qemu-system-x86_64 was not found"
        self.smoke = _load_module("bc250_qemu_smoke", Path(smoke_path))
        self.image, self.qemu, self.image_sha256 = Path(image), qemu, actual
        try:
            self.qemu_version = self.smoke.qemu_version(qemu)
        except OSError:
            self.qemu_version = "unknown"
        if Path(spike_path).is_file():
            self.spike = _load_module("bc250_pci_spike", Path(spike_path))
            if not (self.spike.find_llvm_tool("llvm-mc") and self.spike.find_llvm_tool("llvm-objcopy")):
                self.experiment_blocks["edu_device_trace"] = "blocked: llvm-mc and llvm-objcopy are needed to build the probe"
            if Path(trace_path).is_file():
                self.trace = _load_module("bc250_qemu_trace", Path(trace_path))
        else:
            self.experiment_blocks["edu_device_trace"] = "blocked: tools/pci_spike.py is not present"
        return True, None

    def status(self) -> dict:
        with self._lock:
            run = self._run
        experiments = []
        for name, meta in EXPERIMENTS.items():
            block = self.reason if not self.enabled else self.experiment_blocks.get(name)
            experiments.append({"name": name, "title": meta["title"], "description": meta["description"],
                                "issue": meta["issue"], "available": block is None, "reason": block})
        return {
            "enabled": self.enabled, "reason": self.reason, "label": LABEL, "bc250_hardware": False,
            "physical_board_connected": False, "evidence": dict(EVIDENCE),
            "engine": {"name": "qemu-system-x86_64", "version": self.qemu_version, "accelerator": "tcg",
                       "machine": "q35", "network": "none", "snapshot": True,
                       "timeout_seconds": RUN_TIMEOUT_SECONDS} if self.enabled else None,
            "image": {"file_name": self.image.name, "sha256": self.image_sha256,
                      "pinned_by": "research/virt/qemu-baseline/generic-qemu-manifest.json"} if self.enabled else None,
            "experiments": experiments,
            "current_run": None if run is None else {"id": run.id, "experiment": run.experiment, "state": run.state},
        }

    def start(self, experiment: object) -> dict:
        if not self.enabled:
            raise LabUnavailable(self.reason)
        if not isinstance(experiment, str) or experiment not in EXPERIMENTS:
            raise ValueError("experiment is not on the allowlist")
        if experiment in self.experiment_blocks:
            raise LabUnavailable(self.experiment_blocks[experiment])
        with self._lock:
            if self._run is not None and self._run.state == "running":
                raise LabBusy("another QEMU experiment is running")
            run = _Run(self._next_id, experiment)
            self._next_id += 1
            self._run = run
        self._thread = threading.Thread(target=self._execute, args=(run,), daemon=True)
        self._thread.start()
        return {"id": run.id, "experiment": experiment, "state": run.state}

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def run_view(self, since: int = 0) -> dict:
        with self._lock:
            run = self._run
        if run is None:
            return {"run": None, "label": LABEL, "bc250_hardware": False}
        with run.lock:
            console, state, result, truncated = run.console, run.state, dict(run.result), run.truncated
        since = max(0, min(since, len(console)))
        chunk = console[since:since + MAX_CHUNK_BYTES]
        return {
            "label": LABEL, "bc250_hardware": False, "physical_board_connected": False,
            "evidence": dict(EVIDENCE), "replay_deterministic": False,
            "run": {"id": run.id, "experiment": run.experiment, "state": state,
                    "console": {"offset": since, "text": chunk, "next_offset": since + len(chunk),
                                "total_bytes": len(console), "truncated": truncated,
                                "source": "generic QEMU guest serial output (real emulator output, not synthetic)"},
                    "stages": stages_reached(console, result), **result},
        }

    def report(self, source_revision: str | None = None) -> dict | None:
        """Emulator-run report for the finished run, or None while none has finished.

        The workbench route and tools/qemu_run_report.py both build it here, so an imported CLI run
        and a panel run share one shape. Failed and errored runs are reported, never dropped.
        """
        with self._lock:
            run = self._run
        if run is None:
            return None
        with run.lock:
            console, state, result, truncated = run.console, run.state, dict(run.result), run.truncated
        if state == "running":
            return None
        status = self.status()
        meta = EXPERIMENTS[run.experiment]
        edu = result.get("edu_trace")
        edu_report = None
        if edu is not None:
            bus = edu.get("bus_trace")
            ops = edu.get("operations") or []
            edu_report = {
                "label": edu["label"], "register_map": edu["register_map"], "probe_sha256": edu["probe_sha256"],
                "enumeration": edu.get("enumeration"), "operations_total": len(ops),
                "operations_ok": sum(1 for op in ops if op.get("ok")),
                "rejected_requests_refused": all(r.get("ok") for r in edu.get("rejected_requests") or []),
                "bus_trace": None if bus is None else {
                    "label": bus["label"], "normalized_hash": bus["normalized_hash"],
                    "event_count": bus["event_count"], "pinned_hash": bus["pinned_hash"],
                    "pinned_by": bus["pinned_by"], "matches_pinned": bus["matches_pinned"],
                    "comparison_total": len(bus["comparison"]),
                    "comparison_matched": sum(1 for row in bus["comparison"] if row.get("match")),
                    "diagnostic_codes": sorted({d["code"] for d in bus["diagnostics"]}),
                },
            }
        return {
            "schema_version": REPORT_SCHEMA_VERSION, "report_kind": "emulator_run", "backend": "QEMU_guest",
            "label": LABEL, "classification": dict(EVIDENCE), "bc250_hardware": False,
            "physical_board_connected": False, "replay_deterministic": False,
            "experiment": {"name": run.experiment, "title": meta["title"], "issue": meta["issue"]},
            "source_revision": source_revision, "engine": status["engine"], "image": status["image"],
            "run": {"state": state, "passed": result.get("passed") is True,
                    "failures": list(result.get("failures") or []),
                    "duration_seconds": result.get("duration_seconds"), "timeout_seconds": RUN_TIMEOUT_SECONDS,
                    "qemu_exit_code": result.get("qemu_exit_code"), "command": result.get("command")},
            "stages": stages_reached(console, result),
            "console": {"sha256": hashlib.sha256(console.encode("utf-8")).hexdigest(),
                        "total_bytes": len(console.encode("utf-8")), "truncated": truncated,
                        "source": "generic QEMU guest serial output (real emulator output, not synthetic)"},
            "inventory": result.get("inventory"), "edu_trace": edu_report,
            "limitations": list(REPORT_LIMITATIONS),
        }

    # ---------------------------------------------------------------- execution
    def _session(self, run: _Run, **kwargs):
        base = self.smoke.SerialSession

        class TeeSession(base):
            def feed(self, text):
                run.append(ANSI.sub("", text.replace("\r", "")))
                return super().feed(text)

        return TeeSession(**kwargs)

    def _redact(self, command: list, run_dir: str) -> list:
        out = [Path(command[0]).name]
        for arg in command[1:]:
            if arg == str(self.image):
                arg = "<image>"
            else:
                arg = arg.replace(run_dir, "<run-dir>")
            out.append(arg)
        return out

    def _bus_trace(self, raw: Path, ops: list) -> tuple:
        """QEMU trace events for the edu device, via tools/qemu_trace.py. Returns (summary, failure codes)."""
        trace = self.trace
        try:
            events = trace.normalize(trace.parse_qemu_trace(
                raw.read_text(encoding="utf-8", errors="replace") if raw.exists() else ""))
            diags = []
        except trace.TraceRejected as exc:
            events, diags = [], [trace.diag("TRACE_REJECTED", str(exc))]
        rows, cmp_diags = trace.compare(trace.expected_mmio(ops), events)
        diags += cmp_diags
        if not any(e["kind"].startswith("pci_cfg") for e in events):
            diags.append(trace.diag("DEVICE_MISSING", "no PCI configuration access to the test device was traced"))
        summary = {"label": trace.LABEL, "tool": dict(trace.TOOL), "trace_events": list(trace.TRACE_EVENTS),
                   "normalized_hash": trace.trace_hash(events), "event_count": len(events),
                   "pinned_hash": pinned_bus_hash(), "pinned_by": "research/virt/trace-replay/edu-replay.json",
                   "events": events[:MAX_BUS_EVENTS_SHOWN], "events_truncated": len(events) > MAX_BUS_EVENTS_SHOWN,
                   "comparison": rows, "diagnostics": diags}
        summary["matches_pinned"] = summary["pinned_hash"] is not None and summary["normalized_hash"] == summary["pinned_hash"]
        return summary, sorted({d["code"] for d in diags})

    def _execute(self, run: _Run) -> None:
        result: dict = {}
        try:
            with tempfile.TemporaryDirectory(prefix="bc250-qemu-") as tmp:
                log = Path(tmp) / "serial.log"
                if run.experiment == "alpine_boot":
                    session = self._session(run)
                    outcome, _ = self.smoke.run(self.qemu, self.image, RUN_TIMEOUT_SECONDS, log, session=session)
                    result["inventory"] = outcome["inventory"]
                    failures = [] if outcome["passed"] else [outcome["failure"]]
                else:
                    spike = self.spike
                    reg_map = spike.load_map()
                    rejected = spike.rejected_report(reg_map)
                    ops = spike.plan(reg_map)
                    probe_dir = str(Path(tmp) / "probe")
                    Path(probe_dir).mkdir()
                    probe_sha = spike.build_probe(ops, probe_dir)
                    session = self._session(run, script=spike.GUEST_SCRIPT, end=spike.END, parse=spike.parse_guest)
                    raw = Path(tmp) / "qemu-trace.log"
                    trace_args = ([a for event in self.trace.TRACE_EVENTS for a in ("-trace", f"enable={event}")]
                                  + ["-D", str(raw)]) if self.trace else []
                    outcome, code = self.smoke.run(self.qemu, self.image, RUN_TIMEOUT_SECONDS, log, session=session,
                                                   extra_args=[*spike.spike_args(probe_dir), *trace_args])
                    records, failures = spike.evaluate(reg_map, ops, outcome["inventory"])
                    if code != 0:
                        failures.insert(0, f"boot harness: {outcome['failure']}")
                    if not all(r["ok"] for r in rejected):
                        failures.append("host-side validator did not refuse every documented request")
                    result["edu_trace"] = {
                        "label": spike.LABEL, "enumeration": (outcome["inventory"] or {}).get("enumeration"),
                        "operations": records, "rejected_requests": rejected,
                        "probe_sha256": probe_sha, "register_map": "research/virt/pci-spike/edu-register-map.json",
                        "bus_trace": None,
                    }
                    if self.trace:
                        bus, codes = self._bus_trace(raw, ops)
                        result["edu_trace"]["bus_trace"] = bus
                        failures += [f"bus trace: {c}" for c in codes]
                text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
                stderr = text.split("\n--- qemu stderr ---\n", 1)[1] if "\n--- qemu stderr ---\n" in text else ""
                result.update(passed=not failures, failures=failures,
                              duration_seconds=outcome["duration_seconds"], timeout_seconds=RUN_TIMEOUT_SECONDS,
                              qemu_exit_code=outcome["qemu_exit_code"],
                              command=self._redact(outcome["command"], tmp),
                              qemu_stderr_tail=stderr[-4096:])
                state = "passed" if not failures else "failed"
        except Exception as exc:  # report every harness failure as a failed run, never as success
            result.update(passed=False, failures=[f"harness error: {type(exc).__name__}: {exc}"])
            state = "error"
        with run.lock:
            run.result, run.state = result, state
