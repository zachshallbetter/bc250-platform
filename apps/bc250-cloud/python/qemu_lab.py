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

The Robin experiments (VIRT-007) also need BC250_QEMU_ROBIN_BINARY: a QEMU 11.1.3 build
patched with research/virt/robin-pci/robin-pci-stub.c. That stub presents the Robin PCI
identity and BAR sizes and, with discovery=on, a synthetic IP discovery table behind BAR5;
it is not a Robin device model. The discovery runs also need llvm-mc, llvm-objcopy and
llvm-readelf to build the fixed guest probe.

Requests choose only an experiment name from EXPERIMENTS. No request text reaches a host
command line or shell. Scripted experiments type only their own fixed scripts. The two
interactive shell sessions also pass typed text, limited to printable ASCII and a few
control keys, to the guest's serial console and nowhere else: the guest has no network,
its disks are snapshots or read-only, and the QEMU monitor is off.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

ENV_ENABLED, ENV_IMAGE, ENV_BINARY = "BC250_QEMU_ENABLED", "BC250_QEMU_IMAGE", "BC250_QEMU_BINARY"
ENV_ROBIN_BINARY = "BC250_QEMU_ROBIN_BINARY"


def repo_root(app_dir: Path) -> Path:
    """The checkout root when the app runs from apps/bc250-cloud/python; the app folder itself otherwise
    (the deployed image puts the app at /app, where no harness exists)."""
    return app_dir.parents[2] if len(app_dir.parents) > 2 and app_dir.parent.name == "bc250-cloud" else app_dir


REPO_ROOT = repo_root(Path(__file__).resolve().parent)
SMOKE_PATH = REPO_ROOT / "tools" / "qemu_smoke.py"
SPIKE_PATH = REPO_ROOT / "tools" / "pci_spike.py"
TRACE_PATH = REPO_ROOT / "tools" / "qemu_trace.py"
ROBIN_PATH = REPO_ROOT / "tools" / "robin_pci_boot.py"
REPLAY_PATH = REPO_ROOT / "research" / "virt" / "trace-replay" / "edu-replay.json"
MAX_BUS_EVENTS_SHOWN = 400
BASELINE_PATH = REPO_ROOT / "research" / "virt" / "qemu-baseline" / "generic-qemu-manifest.json"
LABEL = "Generic QEMU q35 guest under TCG. NOT BC-250 hardware, NOT an AMD Robin APU, NOT BC-250 firmware."
RUN_TIMEOUT_SECONDS = 180
MAX_CONSOLE_BYTES = 256 * 1024
MAX_CHUNK_BYTES = 64 * 1024
INTERACTIVE_TIMEOUT_SECONDS = 30 * 60
INTERACTIVE_IDLE_SECONDS = 10 * 60
INTERACTIVE_CONSOLE_BYTES = 1024 * 1024
MAX_INPUT_CHARS = 1024
MAX_PENDING_INPUT = 16 * 1024
# Printable ASCII plus newline, tab, Ctrl-C (interrupt), Ctrl-D (end of input) and DEL (backspace).
INPUT_ALLOWED = frozenset(chr(c) for c in range(0x20, 0x7f)) | {"\n", "\t", "\x03", "\x04", "\x7f"}
FINISHED_RUNS_KEPT = 20  # finished-run reports kept in memory for the workspace history; never persisted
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
ROBIN_LIMITATION = ("The Robin stub presents only the PCI identity and BAR sizes from one community capture. Every BAR "
                    "access is rejected except, with discovery on, BAR5's readiness, memory-size and indexed reads of the "
                    "synthetic table; AMDGPU is disabled and no driver binds.")
ROBIN_PASS = "robin_enumerated_driver_gated"
DISCOVERY_LIMITATION = ("The discovery table behind BAR5 is the project's synthetic fixture, not a BC-250 table; "
                        "a successful read shows the transport and checks work, not that AMDGPU would bind.")
# Robin experiments and the stub's discovery mode for each (None: enumeration only).
ROBIN_EXPERIMENTS = {"robin_pci_boot": None, "robin_discovery_on": "on", "robin_discovery_off": "off",
                     "robin_discovery_bad_checksum": "bad-checksum", "robin_discovery_out_of_range": "out-of-range",
                     "robin_discovery_bad_ipds_checksum": "bad-ipds-checksum",
                     "robin_discovery_bad_ipds_bounds": "bad-ipds-bounds"}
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
    "robin_pci_boot": {
        "title": "Boot with Robin PCI stub",
        "description": "Boot the same guest's kernel with the Robin PCI enumeration stub (1002:13fe, four BARs) "
                       "and AMDGPU disabled; check identity, BAR sizes and that no driver binds.",
        "issue": "VIRT-007", "needs_probe_builder": False,
    },
    "robin_discovery_on": {
        "title": "Robin stub: discovery on",
        "description": "Boot with the stub's synthetic discovery window on; a fixed guest probe reads the 10 KiB table "
                       "through BAR5 and the host checks its size and SHA-256. AMDGPU stays disabled.",
        "issue": "VIRT-007", "needs_probe_builder": True,
    },
    "robin_discovery_off": {
        "title": "Robin stub: discovery off",
        "description": "Same guest probe with the discovery window off; the probe must report readiness unavailable "
                       "rather than a table. AMDGPU stays disabled.",
        "issue": "VIRT-007", "needs_probe_builder": True,
    },
    "robin_discovery_bad_checksum": {
        "title": "Robin stub: bad checksum",
        "description": "Discovery window on with a corrupted table checksum; the guest probe must reject the table, and "
                       "the host checks the 10 KiB it read equals the corrupted fixture. AMDGPU stays disabled.",
        "issue": "VIRT-007", "needs_probe_builder": True,
    },
    "interactive_shell": {
        "title": "Interactive shell",
        "description": "Boot the generic guest and log in as root, then hand you its serial console: type commands, "
                       "explore, and power it off or press Stop. No network; the disk is a snapshot; "
                       "30-minute limit, ended after 10 idle minutes.",
        "issue": "VIRT-009", "needs_probe_builder": False, "interactive": True,
    },
    "interactive_robin": {
        "title": "Interactive shell with Robin stub",
        "description": "Same interactive console with the Robin PCI stub attached (discovery on, AMDGPU disabled) and "
                       "the guest probe on a read-only drive (mount /dev/vda1). Explore "
                       "/sys/bus/pci/devices/0000:00:01.0 and the probe yourself.",
        "issue": "VIRT-007", "needs_probe_builder": True, "interactive": True,
    },
    "robin_discovery_out_of_range": {
        "title": "Robin stub: out-of-range reads",
        "description": "Discovery window on; the guest probe also tries three reads outside the table and BAR5. The probe "
                       "must report them rejected and QEMU must log exactly those three refusals. AMDGPU stays disabled.",
        "issue": "VIRT-007", "needs_probe_builder": True,
    },
    "robin_discovery_bad_ipds_checksum": {
        "title": "Robin stub: bad IPDS checksum",
        "description": "Discovery window on with a valid outer table but a corrupted checksum in its inner IPDS "
                       "directory; the guest probe must reject the directory, and the host checks the 10 KiB it read "
                       "equals that corrupted fixture. AMDGPU stays disabled.",
        "issue": "VIRT-007", "needs_probe_builder": True,
    },
    "robin_discovery_bad_ipds_bounds": {
        "title": "Robin stub: IPDS out of bounds",
        "description": "Discovery window on with the IPDS directory offset moved to the table's last word; the guest "
                       "probe must refuse to read past the table, and the host checks the 10 KiB it read equals that "
                       "corrupted fixture. AMDGPU stays disabled.",
        "issue": "VIRT-007", "needs_probe_builder": True,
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
# The Robin run boots the ISO's kernel directly (no bootloader) and its script ends later.
ROBIN_STAGE_OVERRIDES = {
    "bootloader": None,
    "script_complete": ("Harness script output complete", re.compile(r"@@ROBIN-PCI-END@@")),
}
DISCOVERY_STAGE_OVERRIDES = {
    **ROBIN_STAGE_OVERRIDES,
    "script_complete": ("Guest discovery probe finished", re.compile(r"@@ROBIN-DISCOVERY-END@@")),
}
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]")
PARTIAL_ESCAPE = re.compile(r"\x1b(\[[0-9;?]*)?$")  # an escape sequence cut off at the end of a read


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


def stages_reached(console: str, result: dict | None = None, experiment: str | None = None) -> list:
    table = STAGES
    if EXPERIMENTS.get(experiment, {}).get("interactive"):
        keep = ("kernel_userspace", "login_prompt", "logged_in") + (("bootloader",) if experiment == "interactive_shell" else ())
        table = [row for row in STAGES if row[0] in keep]
    elif experiment in ROBIN_EXPERIMENTS:
        overrides = DISCOVERY_STAGE_OVERRIDES if ROBIN_EXPERIMENTS[experiment] else ROBIN_STAGE_OVERRIDES
        table = [(sid, *overrides[sid]) if sid in overrides else (sid, label, rx)
                 for sid, label, rx in STAGES if overrides.get(sid, True) is not None]
    stages = [{"id": sid, "label": label, "reached": bool(rx.search(console)),
               "basis": "text seen in generic QEMU guest serial output"} for sid, label, rx in table]
    result = result or {}
    stages.append({"id": "powered_off", "label": "Guest powered off and QEMU exited",
                   "reached": result.get("qemu_exit_code") == 0 and stages[-1]["reached"],
                   "basis": "QEMU exit status 0 after the harness sent poweroff"})
    return stages


class _Run:
    def __init__(self, run_id: int, experiment: str):
        self.id, self.experiment = run_id, experiment
        self.interactive = EXPERIMENTS[experiment].get("interactive", False)
        self.state = "running"
        self.console = ""
        self.truncated = False
        self.result: dict = {}
        self.session = None
        self.console_limit = INTERACTIVE_CONSOLE_BYTES if self.interactive else MAX_CONSOLE_BYTES
        self.carry = ""
        self.lock = threading.Lock()

    def append_serial(self, raw: str) -> None:
        """Add guest serial output with escape sequences removed, holding back one cut off mid-read."""
        text = self.carry + raw.replace("\r", "")
        cut = PARTIAL_ESCAPE.search(text)
        self.carry = text[cut.start():] if cut else ""
        self.append(ANSI.sub("", text[:cut.start()] if cut else text))

    def append(self, text: str) -> None:
        with self.lock:
            room = self.console_limit - len(self.console)
            if room <= 0:
                self.truncated = True
                return
            if len(text) > room:
                text, self.truncated = text[:room], True
            self.console += text


class QemuLab:
    """One lab per process. All state is in memory; nothing is persisted."""

    def __init__(self, env=None, expected_image_sha256: str | None = None, smoke_path: Path = SMOKE_PATH,
                 spike_path: Path = SPIKE_PATH, trace_path: Path = TRACE_PATH, robin_path: Path = ROBIN_PATH):
        env = os.environ if env is None else env
        self._lock = threading.Lock()
        self._run: _Run | None = None
        self._next_id = 1
        self._thread: threading.Thread | None = None
        self._finished: deque = deque(maxlen=FINISHED_RUNS_KEPT)
        self.smoke = self.spike = self.trace = self.robin = None
        self.robin_qemu = self.robin_qemu_version = None
        self.image = self.qemu = None
        self.image_sha256 = self.qemu_version = None
        self.experiment_blocks: dict = {}
        self.enabled, self.reason = self._configure(env, expected_image_sha256, smoke_path, spike_path, trace_path)
        if self.enabled:
            block = self._configure_robin(env, Path(robin_path))
            for name, mode in {**ROBIN_EXPERIMENTS, "interactive_robin": "on"}.items():
                if block:
                    self.experiment_blocks[name] = block
                elif mode and not self.spike:
                    self.experiment_blocks[name] = "blocked: tools/pci_spike.py is not present"
                elif mode and not all(self.spike.find_llvm_tool(t) for t in ("llvm-mc", "llvm-objcopy", "llvm-readelf")):
                    self.experiment_blocks[name] = "blocked: llvm-mc, llvm-objcopy and llvm-readelf are needed to build the guest probe"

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

    def _configure_robin(self, env, robin_path: Path) -> str | None:
        """Why the Robin experiments are blocked, or None when the patched build and its inputs are usable."""
        if not robin_path.is_file():
            return "blocked: tools/robin_pci_boot.py is not present"
        binary = env.get(ENV_ROBIN_BINARY)
        if not binary or not Path(binary).is_file():
            return f"blocked: {ENV_ROBIN_BINARY} does not name the patched QEMU build (research/virt/ROBIN-PCI-STUB.md)"
        if not shutil.which("bsdtar"):
            return "blocked: bsdtar is needed to read the guest kernel from the pinned image"
        tools_dir = str(robin_path.parent)
        added = tools_dir not in sys.path
        if added:
            sys.path.insert(0, tools_dir)  # robin_pci_boot imports its sibling harness modules by name
        try:
            self.robin = _load_module("bc250_robin_pci_boot", robin_path)
        finally:
            if added:
                sys.path.remove(tools_dir)
        evidence = self.robin.EVIDENCE.read_bytes()
        if hashlib.sha256(evidence).hexdigest() != self.robin.EVIDENCE_SHA256:
            return "blocked: the Robin PCI acquisition evidence does not match its pin"
        try:
            version = self.smoke.qemu_version(binary)
            devices = subprocess.run([binary, "-device", "help"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            return f"blocked: {ENV_ROBIN_BINARY} could not be run"
        if version.split()[:4] != ["QEMU", "emulator", "version", "11.1.3"]:
            return "blocked: the patched build must be QEMU 11.1.3"
        if '"robin-pci-stub"' not in devices:
            return f"blocked: {ENV_ROBIN_BINARY} does not provide the robin-pci-stub device"
        self.robin_qemu, self.robin_qemu_version = binary, version
        return None

    def status(self) -> dict:
        with self._lock:
            run = self._run
        experiments = []
        for name, meta in EXPERIMENTS.items():
            block = self.reason if not self.enabled else self.experiment_blocks.get(name)
            experiments.append({"name": name, "title": meta["title"], "description": meta["description"],
                                "issue": meta["issue"], "available": block is None, "reason": block,
                                "interactive": meta.get("interactive", False)})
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

    def _interactive_run(self) -> _Run:
        with self._lock:
            run = self._run
        if run is None or run.state != "running" or not run.interactive or run.session is None:
            raise LabBusy("no interactive shell is running")
        return run

    def send_input(self, text: object) -> dict:
        """Queue typed text for the running interactive shell's serial console."""
        if not self.enabled:
            raise LabUnavailable(self.reason)
        if not isinstance(text, str) or not 1 <= len(text) <= MAX_INPUT_CHARS:
            raise ValueError(f"input must be 1 to {MAX_INPUT_CHARS} characters")
        if not set(text) <= INPUT_ALLOWED:
            raise ValueError("input may contain printable ASCII, newline, tab, Ctrl-C, Ctrl-D and backspace only")
        return self._interactive_run().session.queue_input(text)

    def stop_interactive(self) -> dict:
        """Power off the running interactive shell."""
        if not self.enabled:
            raise LabUnavailable(self.reason)
        return self._interactive_run().session.request_stop()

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
                    "stages": stages_reached(console, result, run.experiment), **result,
                    "interactive": run.session.view() if run.interactive and run.session else None},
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
        if state == "running" or run.interactive:
            return None  # interactive sessions are explorations, not experiment records
        status = self.status()
        meta = EXPERIMENTS[run.experiment]
        engine = dict(status["engine"])
        limitations = list(REPORT_LIMITATIONS)
        if run.experiment in ROBIN_EXPERIMENTS:
            engine["version"] = self.robin_qemu_version or engine["version"]
            limitations.append(ROBIN_LIMITATION)
            if ROBIN_EXPERIMENTS[run.experiment]:
                limitations.append(DISCOVERY_LIMITATION)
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
            "source_revision": source_revision, "engine": engine, "image": status["image"],
            "run": {"state": state, "passed": result.get("passed") is True,
                    "failures": list(result.get("failures") or []),
                    "duration_seconds": result.get("duration_seconds"), "timeout_seconds": RUN_TIMEOUT_SECONDS,
                    "qemu_exit_code": result.get("qemu_exit_code"), "command": result.get("command")},
            "stages": stages_reached(console, result, run.experiment),
            "console": {"sha256": hashlib.sha256(console.encode("utf-8")).hexdigest(),
                        "total_bytes": len(console.encode("utf-8")), "truncated": truncated,
                        "source": "generic QEMU guest serial output (real emulator output, not synthetic)"},
            "inventory": result.get("inventory"), "edu_trace": edu_report,
            "limitations": limitations,
        }

    # ---------------------------------------------------------------- execution
    def _interactive_session(self, run: _Run):
        """Logs in as root, then types only what the user queues; powers off on Stop, idle or Ctrl-D at the prompt."""
        base = self.smoke.SerialSession
        lock = threading.Lock()

        class InteractiveSession(base):
            def __init__(self):
                super().__init__(script="", parse=lambda text: None)
                self.pending, self.stop, self.last_activity = "", False, time.monotonic()

            def feed(self, text):
                run.append_serial(text)
                self.buffer = (self.buffer + text.replace("\r", ""))[-INTERACTIVE_CONSOLE_BYTES:]
                tail = self.buffer[-400:]
                if self.state == "booting" and re.search(r"login: ?$", tail):
                    self.boot_marker, self.state = True, "login_sent"
                    return "root\n"
                if self.state == "login_sent" and re.search(r"(?m)^[\w.-]*:?~?# ?$", tail):
                    self.state = "interactive"
                    self.last_activity = time.monotonic()
                return None

            def queue_input(self, text):
                with lock:
                    if self.state != "interactive" or self.stop:
                        raise LabBusy("the shell is not accepting input yet" if self.state != "interactive"
                                      else "the shell is shutting down")
                    if len(self.pending) + len(text) > MAX_PENDING_INPUT:
                        raise LabBusy("too much input is waiting; let the guest catch up")
                    self.pending += text
                    self.last_activity = time.monotonic()
                return {"queued": len(text)}

            def request_stop(self):
                with lock:
                    self.stop = True
                return {"stopping": True}

            def tick(self):
                with lock:
                    if self.state != "interactive":
                        return None
                    if self.stop or time.monotonic() - self.last_activity > INTERACTIVE_IDLE_SECONDS:
                        self.state = "poweroff_sent"
                        self.pending = ""
                        return "\x03\npoweroff\n"
                    text, self.pending = self.pending, ""
                    return text or None

            def view(self):
                with lock:
                    idle = time.monotonic() - self.last_activity
                    return {"accepting_input": self.state == "interactive" and not self.stop,
                            "state": self.state, "idle_seconds_left": max(0, round(INTERACTIVE_IDLE_SECONDS - idle)),
                            "limit_seconds": INTERACTIVE_TIMEOUT_SECONDS}

        return InteractiveSession()

    def _interactive(self, run: _Run, tmp: Path, log: Path, result: dict) -> tuple:
        session = self._interactive_session(run)
        with run.lock:
            run.session = session
        if run.experiment == "interactive_shell":
            outcome, _ = self.smoke.run(self.qemu, self.image, INTERACTIVE_TIMEOUT_SECONDS, log, session=session)
        else:
            kernel, initrd = self._guest_kernel(tmp)
            probe_dir = tmp / "probe"
            probe_dir.mkdir()
            self.robin.probe.build_probe(probe_dir)
            outcome, _ = self.smoke.run(
                self.robin_qemu, self.image, INTERACTIVE_TIMEOUT_SECONDS, log, session=session,
                extra_args=("-device", "robin-pci-stub,discovery=on", "-kernel", str(kernel), "-initrd", str(initrd),
                            "-append", " ".join(self.robin.KERNEL_ARGS),
                            "-drive", f"file=fat:ro:{probe_dir},if=none,id=probe,format=raw",
                            "-device", "virtio-blk-pci,drive=probe"))
        failures = []
        if not session.boot_marker:
            failures.append("the guest never showed a login prompt")
        elif outcome["failure"] == "timeout":
            failures.append(f"session reached its {INTERACTIVE_TIMEOUT_SECONDS // 60}-minute limit")
        elif outcome["qemu_exit_code"] not in (0, None):
            failures.append(f"qemu exited with status {outcome['qemu_exit_code']}")
        result["interactive"] = {"ended_by": "stop" if session.stop else "guest or idle"}
        return outcome, failures

    def _session(self, run: _Run, **kwargs):
        base = self.smoke.SerialSession

        class TeeSession(base):
            def feed(self, text):
                run.append_serial(text)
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

    def _guest_kernel(self, tmp: Path) -> tuple:
        """The pinned image's virt kernel and initramfs, extracted into the run directory and hash-checked."""
        robin = self.robin
        names = ("boot/vmlinuz-virt", "boot/initramfs-virt")
        subprocess.run(["bsdtar", "-xf", str(self.image), "-C", str(tmp), *names],
                       check=True, capture_output=True, timeout=60)
        kernel, initrd = (tmp / name for name in names)
        for path, digest in ((kernel, robin.KERNEL_SHA256), (initrd, robin.INITRD_SHA256)):
            if not path.is_file() or _sha256(path) != digest:
                raise ValueError(f"{path.name} from the image does not match its pin in tools/robin_pci_boot.py")
        return kernel, initrd

    def _expected_table_sha(self, mode: str) -> str | None:
        """SHA-256 of the table the guest should read in ``mode`` (the matching corrupted fixture for bad-* modes)."""
        probe = self.robin.probe
        if mode not in ("on", "bad-checksum", "bad-ipds-checksum", "bad-ipds-bounds"):
            return None
        table = probe.synthetic_discovery(probe.SIZE)
        if mode == "bad-checksum":
            table = probe.corrupt_checksum(table)
        elif mode.startswith("bad-ipds-"):
            table = probe.corrupt_ipds_directory(table, bounds=mode == "bad-ipds-bounds")
        return hashlib.sha256(table).hexdigest()

    def _robin_boot(self, run: _Run, tmp: Path, log: Path, result: dict) -> tuple:
        """Run a VIRT-007 Robin boot on the patched build, with the stub's discovery mode for the experiment,
        through tools/robin_pci_boot.py's script, parsers and checks, and summarize it for the panel."""
        robin = self.robin
        mode = ROBIN_EXPERIMENTS[run.experiment]
        kernel, initrd = self._guest_kernel(tmp)
        script, marker, parse, qemu_device, drive_args, probe_sha = robin.GUEST_SCRIPT, robin.END, robin.parse_guest, \
            "robin-pci-stub", [], None
        if mode:
            probe = robin.probe
            probe_dir = tmp / "probe"
            probe_dir.mkdir()
            probe_sha = probe.build_probe(probe_dir)
            # Same device and guest flags as tools/robin_pci_boot.py uses for each --discovery mode.
            qemu_device += ",discovery=off" if mode == "off" else ",discovery=on"
            if mode.startswith("bad-"):
                qemu_device += f",discovery-{mode}=on"
            drive_args = ["-drive", f"file=fat:ro:{probe_dir},if=none,id=probe,format=raw",
                          "-device", "virtio-blk-pci,drive=probe"]
            if mode == "out-of-range":
                drive_args += ["-d", "guest_errors"]
            script += "; " + probe.guest_script(robin.DRIVER_GUARDS, range_checks=mode == "out-of-range")
            marker, parse = probe.END, robin.parse_guest_discovery
        session = self._session(run, script=script, end=marker, parse=parse)
        outcome, _ = self.smoke.run(self.robin_qemu, self.image, RUN_TIMEOUT_SECONDS, log, session=session,
                                    extra_args=("-device", qemu_device, "-kernel", str(kernel), "-initrd", str(initrd),
                                                "-append", " ".join(robin.KERNEL_ARGS), *drive_args))
        profile = json.loads(robin.EVIDENCE.read_text(encoding="utf-8"))["pci_capture"]
        guest = outcome["inventory"]
        stop = robin.boundary_stop(guest, outcome["failure"], profile)
        expected_stop, refusals = ROBIN_PASS, None
        if mode:
            expected_stop = robin.probe.EXPECTED_STOPS[mode]
            if mode == "out-of-range":
                refusals = robin.probe.range_refusals(log.read_text(encoding="utf-8", errors="replace"))
            if stop == ROBIN_PASS:
                stop = robin.probe.evaluate(guest.get("discovery"), refusals)
        expected = {bar["index"]: bar for bar in profile["bars"]}
        bars = []
        for index, (start, end, flags) in enumerate((guest or {}).get("resources") or []):
            if index in expected or (start, end, flags) != (0, 0, 0):
                bar = expected.get(index)
                size = end - start + 1 if start else 0
                kind = None if bar is None else " ".join(filter(None, (
                    f"{bar['width_bits']}-bit" if bar.get("width_bits") else None,
                    "prefetchable" if bar.get("prefetchable") else None, bar["kind"])))
                ok = bar is not None and size == bar["size_bytes"] and not (
                    (flags ^ int(bar["raw_linux_flags"], 16)) & robin.PCI_RESOURCE_TYPE_MASK)
                bars.append({"index": index, "size_bytes": size, "flags": f"0x{flags:x}",
                             "expected_size_bytes": bar["size_bytes"] if bar else 0, "expected_type": kind, "ok": ok})
        device = ((guest or {}).get("robin_devices") or [None])[0]
        result["inventory"] = None if guest is None else {
            key: guest[key] for key in ("arch", "kernel", "cpu", "pci", "acpi_tables") if key in guest}
        result["robin_pci"] = {
            "label": ("Robin PCI stub: identity and BAR sizes only, from one community capture. "
                      + ("BAR5 answers readiness, memory size and indexed reads of the synthetic discovery table; every "
                         "other BAR access is rejected. " if mode not in (None, "off") else "Every BAR access is rejected. ")
                      + "AMDGPU is disabled; not a Robin device model."),
            "stop": stop, "expected_stop": expected_stop, "device": device, "discovery_mode": mode,
            "discovery": None if not mode else {
                "guest_result": (guest or {}).get("discovery"), "probe_sha256": probe_sha,
                "expected_bytes": robin.probe.SIZE, "expected_sha256": self._expected_table_sha(mode),
                "qemu_refusals": refusals, "expected_refusals": list(robin.probe.RANGE_REFUSALS)
                if mode == "out-of-range" else None},
            "expected_identity": {"vendor_device": "1002:13fe", "subsystem": profile["subsystem"],
                                  "revision": profile["revision_id"], "class": profile["class"]},
            "bars": bars, "driver_guards": list(robin.DRIVER_GUARDS),
            "guards_on_cmdline": bool(guest) and set(robin.DRIVER_GUARDS).issubset(guest.get("cmdline", [])),
            "amdgpu_module": (guest or {}).get("amdgpu_sysfs_module"), "drm_nodes": (guest or {}).get("drm_nodes"),
            "stub_source": "research/virt/robin-pci/robin-pci-stub.c",
            "evidence": "research/virt/robin-acquisition-evidence.json",
        }
        failures = [] if stop == expected_stop else [f"robin boundary: {stop} (expected {expected_stop})"]
        if outcome["failure"] and not failures:
            failures.append(outcome["failure"])
        return outcome, failures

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
                elif run.experiment in ROBIN_EXPERIMENTS:
                    outcome, failures = self._robin_boot(run, Path(tmp), log, result)
                elif run.interactive:
                    outcome, failures = self._interactive(run, Path(tmp), log, result)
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
                              duration_seconds=outcome["duration_seconds"],
                              timeout_seconds=INTERACTIVE_TIMEOUT_SECONDS if run.interactive else RUN_TIMEOUT_SECONDS,
                              qemu_exit_code=outcome["qemu_exit_code"],
                              command=self._redact(outcome["command"], tmp),
                              qemu_stderr_tail=stderr[-4096:])
                state = ("ended" if run.interactive else "passed") if not failures else "failed"
        except Exception as exc:  # report every harness failure as a failed run, never as success
            result.update(passed=False, failures=[f"harness error: {type(exc).__name__}: {exc}"])
            state = "error"
        with run.lock:
            run.result, run.state = result, state
        report = None if run.interactive else self.report()
        with self._lock:
            self._finished.append({
                "id": run.id, "experiment": run.experiment, "state": state, "passed": result.get("passed") is True,
                "duration_seconds": result.get("duration_seconds"), "failures": list(result.get("failures") or []),
                "finished_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "report": report})

    def finished_runs(self) -> list:
        """Finished runs of this process, newest first, each with its emulator-run report."""
        with self._lock:
            return list(reversed(self._finished))
