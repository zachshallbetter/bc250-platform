"""Run a BIOS PEIM in a sandboxed emulator against a modeled Super I/O, and compare.

VIRT-011 (NCT6686DPeiInit) and VIRT-012 (FanTuningPei with a Setup fixture behind
the PEI ReadOnlyVariable2 service). The parent process (this file) never executes
firmware code. It:

1. verifies the source image against a SHA256SUMS file and extracts one module
   payload with tools/bios_profile.py / tools/sio_init.py (parsing only);
2. starts tools/sio_exec_worker.py as a separate unprivileged process inside the
   platform sandbox (macOS ``sandbox-exec`` with the profile in SANDBOX_PROFILE:
   network, file writes, fork, exec and IOKit denied) with CPU-time, file-size,
   descriptor and core rlimits, and itself enforces wall-clock and
   resident-memory limits by killing the worker;
3. collects the worker's streamed event lines (kept even when the worker is
   killed), and writes a trace (schemas/sio-exec-trace.schema.json) with a
   SHA-256 over a canonical serialization of the ordered events.

With no sandbox backend for the platform the runner refuses to start; it never
falls back to an unsandboxed run. ``compare`` replays CAP-019's statically
recovered init table (tools/sio_init.py) through the walker semantics and
checks it against the emulated port trace entry by entry. ``fan-compare``
predicts each fan channel's page-0x0B curve block from CAP-019's channel table
and a Setup fixture variant, and checks both the blocks and the change from the
IFR-default run against the emulated EC writes.

The trace is labelled "host firmware executed against a virtual SIO interface":
it says what the host BIOS code does when run against this model. It says
nothing about the Super I/O's own program (in its separate SPI flash, SIO1_R),
physical register behavior or fan safety.
"""
import argparse
import base64
import hashlib
import json
import os
import resource
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bios_profile as bp  # noqa: E402
import sio_init as si  # noqa: E402

SCHEMA_VERSION = "0.1"
RUNNER = {"tool": "tools/sio_exec.py", "version": "0.1"}
WORKER_PATH = Path(__file__).resolve().parent / "sio_exec_worker.py"
LABEL = "host firmware executed against a virtual SIO interface"
SUPPORTED_MODULES = ("NCT6686DPeiInit", "FanTuningPei")
NEEDS_FIXTURE = ("FanTuningPei",)  # reads Setup through ReadOnlyVariable2
TRAP_PPI_NAMES = ("Smbus2",)  # tools/sio_exec_worker.py TRAP_PPIS
DEFAULT_LIMITS = {"max_instructions": 1_000_000, "max_guest_bytes": 1 << 20, "wall_clock_seconds": 20.0,
                  "cpu_seconds": 15, "max_rss_bytes": 512 << 20}
CANONICAL = "JSON, keys sorted, separators (',', ':'), ASCII, UTF-8, no trailing newline"

# Applied with sandbox-exec -p. Reads stay allowed (the interpreter and libunicorn must load);
# everything that leaves the process is denied.
SANDBOX_PROFILE = """(version 1)
(allow default)
(deny network*)
(deny system-socket)
(deny file-write*)
(allow file-write-data (literal "/dev/null"))
(deny process-fork)
(deny process-exec)
(allow process-exec (literal "{python}") (literal "{real}"))
(deny iokit-open)
(deny file-read* (literal "/dev/mem") (literal "/dev/kmem") (regex #"^/dev/disk") (regex #"^/dev/rdisk"))
"""


class SandboxUnavailable(RuntimeError):
    pass


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def sha(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def ec_writes(events):
    """Ordered [page, index, value] of every data write through the EC window."""
    return [[e["ec"]["page"], e["ec"]["index"], e["value"]] for e in events
            if e["kind"] == "io" and e.get("device") == "ec_window" and e["dir"] == "out"
            and e["ec"]["reg"] == "data"]


def sio_port_sequence(events):
    """Ordered (direction, port, value) of every Super I/O configuration port access."""
    return [[e["dir"], e["port"], e["value"]] for e in events if e["kind"] == "io" and e.get("device") == "sio_config"]


# ------------------------------------------------------------------ sandbox
def sandbox_command(python):
    """argv prefix that runs `python` in the sandbox, and a description; refuses if unavailable."""
    python = os.path.abspath(python)  # keep a venv's own path so its site-packages apply
    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").exists():
        profile = SANDBOX_PROFILE.format(python=python, real=os.path.realpath(python))
        return (["/usr/bin/sandbox-exec", "-p", profile, python],
                {"backend": "macos-sandbox-exec", "profile_sha256": hashlib.sha256(profile.encode()).hexdigest(),
                 "denied": ["network", "system-socket", "file-write", "process-fork", "process-exec (except the "
                            "interpreter)", "iokit-open", "/dev/mem, /dev/kmem, raw disks"]})
    raise SandboxUnavailable(f"no sandbox backend for platform {sys.platform!r}; refusing to run firmware code")


def _limit_child(limits):
    def apply():
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (limits["cpu_seconds"], limits["cpu_seconds"]))
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    return apply


def _rss_bytes(pid):
    out = subprocess.run(["/bin/ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True)
    text = out.stdout.strip()
    return int(text) * 1024 if text.isdigit() else 0


def run_worker(job, limits, python=None):
    """Run one job in the sandboxed worker. Returns (events, result, sandbox description)."""
    if os.geteuid() == 0:
        raise SandboxUnavailable("refusing to run as root")
    prefix, sandbox = sandbox_command(python or sys.executable)
    proc = subprocess.Popen(prefix + ["-I", "-B", str(WORKER_PATH)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={}, cwd="/",
                            preexec_fn=_limit_child(limits))
    lines, err = [], []
    reader = threading.Thread(target=lambda: lines.extend(proc.stdout), daemon=True)
    ereader = threading.Thread(target=lambda: err.extend(proc.stderr), daemon=True)
    reader.start()
    ereader.start()
    proc.stdin.write(json.dumps(job).encode())
    proc.stdin.close()
    start, killed = time.monotonic(), None
    while proc.poll() is None:
        if time.monotonic() - start > limits["wall_clock_seconds"]:
            killed = ("wall_clock_limit", f"worker exceeded {limits['wall_clock_seconds']} s wall clock")
        elif _rss_bytes(proc.pid) > limits["max_rss_bytes"]:
            killed = ("host_memory_limit", f"worker resident memory exceeded {limits['max_rss_bytes']} bytes")
        if killed:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            break
        time.sleep(0.02)
    reader.join(5)
    ereader.join(5)
    proc.stdout.close()
    proc.stderr.close()
    events, result = [], None
    for raw in lines:
        try:
            msg = json.loads(raw)
        except ValueError:
            continue  # a line cut off by a kill
        if msg.get("t") == "event":
            events.append(msg["event"])
        elif msg.get("t") == "result":
            result = {k: v for k, v in msg.items() if k != "t"}
    if killed or result is None:
        rc = proc.returncode
        reason, detail = killed or (
            ("cpu_limit", f"worker exceeded {limits['cpu_seconds']} s CPU time") if rc == -signal.SIGXCPU
            else ("worker_failure", f"worker exited {rc} without a result: "
                  + b"".join(err).decode("utf-8", "replace")[-400:]))
        result = {"status": "stopped", "stop": {"reason": reason, "detail": detail, "eip": None}}
    return events, result, sandbox


# ------------------------------------------------------------------ inputs
def verify_image(rom, sums):
    """Image bytes, after checking them against the SHA256SUMS line for their file name."""
    data = Path(rom).read_bytes()
    want = None
    for line in Path(sums).read_text().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == Path(rom).name:
            want = parts[0].lower()
    if want is None:
        raise bp.ImageError(f"{Path(rom).name} is not listed in {sums}")
    got = bp.sha256(data)
    if got != want:
        raise bp.ImageError(f"{Path(rom).name}: SHA-256 {got} does not match {want}")
    return data


def extract_module(image, name):
    """(file entry, payload kind, payload bytes) of the named module's executable section."""
    if name not in SUPPORTED_MODULES:
        raise bp.ImageError(f"{name} is not enabled for execution (supported: {', '.join(SUPPORTED_MODULES)})")
    found = [f for _, f, _ in si.target_modules(image, (name,))]
    if len(found) != 1:
        raise bp.ImageError(f"expected one {name} module, found {len(found)}")
    payloads = [(t, p) for t, p in bp.module_payloads(found[0]) if t == "te"]
    if len(payloads) != 1:
        raise bp.ImageError(f"{name}: expected one TE section")
    return found[0], payloads[0][0], payloads[0][1]


# ------------------------------------------------------------------ Setup fixture
FIXTURE_VERSION = "setup-ifr-defaults-0.1"
SETUP_GUID = "ec87d643-eba4-4bb5-a1e5-3f3e36b20da9"
SETUP_ATTRIBUTES = 0x7  # NV | BS | RT: a fixture assumption, recorded with every run
DEFAULT_EXPORT = Path(__file__).resolve().parents[1] / "apps/bc250-cloud/python/profiles/stock-p3.00.json"
# Variants change fan-related bytes of the IFR-default Setup buffer: {offset: value}. Offsets 19-29
# are questions on form "Hardware Monitor" (0x2856), 429-451 on "IMC Fan Control" (0x28DA). Offset
# 261 (fan mode per CAP-019) has no Setup question; that variant is labelled as such.
FIXTURE_VARIANTS = {
    "ifr-defaults": {},
    "fan-full-speed": {19: 4},
    "fan-customize": {19: 0},
    "fan-customize-edited": {19: 0, 21: 45, 22: 55, 23: 65, 24: 75, 25: 90, 26: 30, 27: 50, 28: 70, 29: 100},
    "imc-fan-enabled": {429: 1},
    "imc-fan-edited": {429: 1, 430: 0x40, 433: 50, 435: 90},
    "mode-table-b-no-question": {261: 1},
    "mode-unprogrammed-no-question": {261: 3},
}


def setup_questions(export):
    """{offset: (form id, form title, question prompt)} for the Setup varstore in a profile export."""
    out = {}
    for menu in export["setup_menus"]:
        for form in menu["forms"]:
            for q in form["items"]:
                if q.get("varstore") == "Setup" and isinstance(q.get("offset"), int):
                    out.setdefault(q["offset"], (form["id"], form["title"], q["prompt"].strip()))
    return out


def setup_fixture(variant="ifr-defaults", export_path=DEFAULT_EXPORT):
    """Setup variable for the PEI variable service: the export's IFR-default reconstruction plus a variant."""
    raw = Path(export_path).read_bytes()
    export = json.loads(raw)
    var = export["nvram"]["current"][f"Setup:{SETUP_GUID}"]
    if var.get("provenance") != "reconstructed_from_ifr_defaults":
        raise ValueError("Setup fixture must come from an IFR-default reconstruction")
    data = bytearray.fromhex(var["data"])
    if len(data) != var["size"]:
        raise ValueError("Setup reconstruction size mismatch")
    questions = setup_questions(export)
    changes = []
    for off, value in sorted(FIXTURE_VARIANTS[variant].items()):
        q = questions.get(off)
        changes.append({"offset": off, "from": data[off], "to": value,
                        "form": None if q is None else f"{q[0]:#06x} {q[1]}",
                        "question": None if q is None else q[2]})
        data[off] = value
    return {"fixture_version": FIXTURE_VERSION, "variant": variant, "name": "Setup", "guid": SETUP_GUID,
            "attributes": SETUP_ATTRIBUTES, "size": len(data), "data_hex": data.hex(),
            "sha256": hashlib.sha256(bytes(data)).hexdigest(), "export_sha256": hashlib.sha256(raw).hexdigest(),
            "changes": changes}


def job_for(payload, limits, read_default, ec_read_default=None, fixture=None, install_ppis=()):
    """Worker job for one run; `fixture` (setup_fixture()) installs ReadOnlyVariable2 with its variable."""
    job = {"job": "execute", "payload_b64": base64.b64encode(payload).decode(),
           "payload_sha256": hashlib.sha256(payload).hexdigest(),
           "limits": {k: limits[k] for k in ("max_instructions", "max_guest_bytes")},
           "model": {"read_default": read_default,
                     "ec_read_default": read_default if ec_read_default is None else ec_read_default}}
    if install_ppis:
        job["install_ppis"] = list(install_ppis)
        job["model"]["install_ppis"] = list(install_ppis)
    if fixture is not None:
        job["ppis"] = {"ReadOnlyVariable2": {"variables": [
            {k: fixture[k] for k in ("name", "guid", "attributes", "data_hex")}]}}
    return job


def execute(payload, *, limits=None, read_default=0x00, ec_read_default=None, fixture=None, install_ppis=(),
            python=None, module=None, source=None):
    """Run a TE payload in the sandboxed worker and return the trace document."""
    limits = dict(DEFAULT_LIMITS, **(limits or {}))
    job = job_for(payload, limits, read_default, ec_read_default, fixture, install_ppis)
    events, result, sandbox = run_worker(job, limits, python)
    return build_trace(events, result, sandbox, limits, job["model"], payload, module, source, fixture)


def build_trace(events, result, sandbox, limits, model, payload, module=None, source=None, fixture=None):
    sys.path.insert(0, str(WORKER_PATH.parent))
    import sio_exec_worker as w
    return {
        "schema_version": SCHEMA_VERSION,
        "record_kind": "bc250_sio_exec_trace",
        "label": LABEL,
        "runner": dict(RUNNER),
        "worker": {"tool": "tools/sio_exec_worker.py", "version": w.WORKER_VERSION},
        "environment": dict(w.ENVIRONMENT),
        "supported_services": list(w.SUPPORTED_SERVICES),
        "emulator": result.get("emulator"),
        "sandbox": sandbox,
        "limits": limits,
        "model": {"sio": w.ENVIRONMENT["sio_model"], "read_default": model["read_default"],
                  "ec_read_default": model["ec_read_default"],
                  "trap_ppis": list(model.get("install_ppis", [])),
                  "pm_timer": f"I/O {w.PM_TIMER_PORT:#x}, +{w.PM_TIMER_STEP} ticks per read (virtual time)",
                  "chip_id": "0xD440 at 0x20/0x21 (Linux nct6683 NCT6686D_ID; revision not pinned)",
                  "ecam_registers": sorted(f"{p + o:#x}" for p, regs in w.ECAM_MODEL.items() for o in regs)},
        "input": {"module": module or {"name": "synthetic"}, "payload_format": "te",
                  "payload_sha256": hashlib.sha256(payload).hexdigest(), "payload_size": len(payload),
                  "source": source,
                  "setup_fixture": None if fixture is None else
                  {k: fixture[k] for k in ("fixture_version", "variant", "name", "guid", "attributes", "size",
                                           "sha256", "export_sha256", "changes")}},
        "result": result,
        "events": events,
        "hashes": {"canonicalization": CANONICAL, "trace_sha256": sha(events),
                   "sio_port_trace_sha256": sha(sio_port_sequence(events)),
                   "ec_write_trace_sha256": sha(ec_writes(events))},
        "evidence": {"origin": "emulated_execution", "verification": "unverified",
                     "availability": "not_assessed", "risk_level": "L0"},
        "limitations": [
            "Host BIOS code executed against a virtual Super I/O interface; not hardware evidence.",
            "Register read values other than the chip ID are model assumptions (read_default).",
            "The Super I/O's own program (SIO1_R) is not executed; its response to these writes is UNKNOWN.",
            "Agreement with the static trace shows consistent decoding and execution, not physical behavior.",
            "No fan curve, threshold or timing here is a safe operating limit.",
        ],
    }


# ------------------------------------------------------------------ comparison
def static_table(payload):
    """CAP-019's init table(s) for this payload, decoded by tools/sio_init.py."""
    img = si.load_image(payload, "te")
    insns, _, _ = si.trace(img)
    return img, si.find_init_tables(img, insns)


def predicted_ports(entries, read_values):
    """Port accesses the walker CAP-019 describes would make for each table entry.

    or-mask written directly when the and-mask is 0; otherwise read, then write
    (read & and) | or. `read_values` supplies the model's answer for each read.
    """
    out = []
    for k, (port, andm, orm, _) in enumerate(entries):
        if andm == 0:
            out.append({"entry": k, "ops": [["out", port, orm]]})
        else:
            got = read_values.pop(0) if read_values else None
            write = None if got is None else (got & andm) | orm
            out.append({"entry": k, "ops": [["in", port, got], ["out", port, write]]})
    return out


def compare(trace, payload):
    """Entry-by-entry comparison of the emulated port trace with CAP-019's table."""
    _, tables = static_table(payload)
    sio = [e for e in trace["events"] if e["kind"] == "io" and e.get("device") == "sio_config"]
    reads = [e["value"] for e in sio if e["dir"] == "in"]
    rows, agree = [], 0
    observed = [[e["dir"], e["port"], e["value"]] for e in sio]
    pos = 0
    entries = tables[0]["entries"] if len(tables) == 1 else []
    for p in predicted_ports(list(entries), list(reads)):
        got = observed[pos:pos + len(p["ops"])]
        ok = got == p["ops"]
        agree += ok
        rows.append({"entry": p["entry"], "static": entries[p["entry"]][:3], "predicted": p["ops"],
                     "observed": got, "agrees": ok})
        pos += len(p["ops"])
    extra = observed[pos:]
    other = [e for e in trace["events"] if not (e["kind"] == "io" and e.get("device") == "sio_config")]
    return {
        "record_kind": "bc250_sio_exec_comparison",
        "label": LABEL,
        "static": {"tool": dict(si.EXTRACTOR), "tables": len(tables),
                   "entries": len(entries), "table_va": tables[0]["va"] if len(tables) == 1 else None},
        "trace": {"payload_sha256": trace["input"]["payload_sha256"], "trace_sha256": trace["hashes"]["trace_sha256"],
                  "sio_port_trace_sha256": trace["hashes"]["sio_port_trace_sha256"],
                  "status": trace["result"]["status"], "read_default": trace["model"]["read_default"]},
        "entries_agree": agree, "entries_total": len(entries),
        "rows": rows,
        "observed_beyond_table": extra,
        "non_sio_events": [{k: e.get(k) for k in ("kind", "dir", "port", "address", "size", "value", "register",
                                                   "device", "name")} for e in other],
    }


# ------------------------------------------------------------------ fan-tuning comparison
FAN_PAGE, FAN_STRIDE = 0x0B, 0x18


def static_fan_channels(payload, setup_size):
    """CAP-019's fan channel table for this payload: [(fan, preset tables A/B, selector, mode offsets)]."""
    img = si.load_image(payload, "te")
    insns, _, _ = si.trace(img)
    tables = si.find_fan_tables(img, insns, setup_size)
    if len(tables) != 1:
        raise bp.ImageError(f"expected one fan channel table, found {len(tables)}")
    return [{"fan": e["fan"], "presets": [si.decode_presets(img, p) for p in e["preset_tables"]],
             "selector_offset": e["selector_offset"], "mode_offset": e["mode_offset"]}
            for e in tables[0]["entries"]]


def predicted_curve(channel, setup):
    """Curve CAP-019's reading selects for one channel from a Setup buffer, or None (unprogrammed)."""
    sel, mode = setup[channel["selector_offset"]], setup[channel["mode_offset"]]
    if mode not in si.FAN_MODE_TABLE:
        return None
    if sel in si.FAN_SELECTOR_PRESET:
        p = channel["presets"][si.FAN_MODE_TABLE[mode]][si.FAN_SELECTOR_PRESET[sel]]
        return {"source": f"table {'AB'[si.FAN_MODE_TABLE[mode]]} preset {si.FAN_SELECTOR_PRESET[sel]}",
                "temperature_points": p["temperature_points"], "duty_points_percent": p["duty_points_percent"]}
    base = channel["selector_offset"]
    return {"source": "custom (Setup)", "temperature_points": list(setup[base + 2:base + 7]),
            "duty_points_percent": list(setup[base + 7:base + 11])}


def predicted_block(fan, curve):
    """{(page, index): value} of the 24-byte page-0x0B block CAP-019's manual reading describes."""
    t, d = curve["temperature_points"], curve["duty_points_percent"]
    block = [0] * FAN_STRIDE
    block[0:5] = t
    block[5] = block[6] = t[4]
    for k, pct in enumerate(d):
        block[8 + 2 * k] = pct * 255 // 100
    for off in (0x10, 0x12, 0x14):
        block[off] = 0xFF
    return {(FAN_PAGE, fan * FAN_STRIDE + k): v for k, v in enumerate(block)}


def fan_compare(traces, payload):
    """Check each variant's page-0x0B writes against CAP-019's prediction, and each variant's change
    from the ifr-defaults trace against the change the prediction implies."""
    size = traces["ifr-defaults"]["input"]["setup_fixture"]["size"]
    channels = static_fan_channels(payload, size)
    base_writes = ec_writes(traces["ifr-defaults"]["events"])
    rows = []
    for variant, trace in traces.items():
        fixture = setup_fixture(variant)
        setup = bytes.fromhex(fixture["data_hex"])
        writes = ec_writes(trace["events"])
        observed = {(p, i): v for p, i, v in writes if p == FAN_PAGE}
        expected, per_channel = {}, []
        for ch in channels:
            curve = predicted_curve(ch, setup)
            block = predicted_block(ch["fan"], curve) if curve else {}
            expected.update(block)
            got = {k: observed.get(k) for k in block} if curve else {
                k: v for k, v in observed.items() if ch["fan"] * FAN_STRIDE <= k[1] < (ch["fan"] + 1) * FAN_STRIDE}
            per_channel.append({"fan": ch["fan"], "predicted": curve,
                                "agrees": (got == block) if curve else not got})
        unexpected = sorted(k for k in observed if k not in expected)
        base_map = {}
        for p, i, v in base_writes:
            base_map[(p, i)] = v
        var_map = {}
        for p, i, v in writes:
            var_map[(p, i)] = v
        changed = sorted(k for k in set(base_map) | set(var_map) if base_map.get(k) != var_map.get(k))
        base_fixture = bytes.fromhex(setup_fixture("ifr-defaults")["data_hex"])
        base_expected = {}
        for ch in channels:
            c = predicted_curve(ch, base_fixture)
            base_expected.update(predicted_block(ch["fan"], c) if c else {})
        predicted_changed = sorted(k for k in set(base_expected) | set(expected)
                                   if base_expected.get(k) != expected.get(k))
        rows.append({
            "variant": variant, "setup_changes": fixture["changes"], "status": trace["result"]["status"],
            "ec_write_trace_sha256": trace["hashes"]["ec_write_trace_sha256"],
            "sio_port_trace_sha256": trace["hashes"]["sio_port_trace_sha256"],
            "channels": per_channel, "unexpected_page_0b_writes": [list(k) for k in unexpected],
            "changed_vs_defaults": [list(k) for k in changed],
            "predicted_changed_vs_defaults": [list(k) for k in predicted_changed],
            "change_matches_prediction": changed == predicted_changed,
            "agrees": all(c["agrees"] for c in per_channel) and not unexpected and changed == predicted_changed,
        })
    return {"record_kind": "bc250_fan_exec_comparison", "label": LABEL,
            "static": {"tool": dict(si.EXTRACTOR), "channels": [c["fan"] for c in channels],
                       "selector_offset": sorted({c["selector_offset"] for c in channels}),
                       "mode_offset": sorted({c["mode_offset"] for c in channels})},
            "variants_agree": sum(r["agrees"] for r in rows), "variants_total": len(rows), "rows": rows}


# ------------------------------------------------------------------ CLI
def _module_meta(f, payload):
    return {"name": f["name"], "guid": f["guid"], "payload_sha256": bp.sha256(payload)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "compare", "fan-compare"):
        p = sub.add_parser(name)
        p.add_argument("--rom", required=True)
        p.add_argument("--sha256sums", required=True, help="SHA256SUMS file listing the image")
        p.add_argument("--module", default="NCT6686DPeiInit")
        p.add_argument("--payload-sha256", required=True, help="pinned SHA-256 of the module payload")
        p.add_argument("--output", required=True)
    run = sub.choices["run"]
    run.add_argument("--repeat", type=int, default=1, help="run N times and require identical trace hashes")
    run.add_argument("--read-default", type=lambda s: int(s, 0), default=0x00)
    run.add_argument("--python", help="interpreter with unicorn installed (default: this one)")
    run.add_argument("--variant", choices=sorted(FIXTURE_VARIANTS),
                     help="Setup fixture variant for the PEI variable service (required for FanTuningPei)")
    run.add_argument("--install-ppi", action="append", default=[], choices=sorted(TRAP_PPI_NAMES),
                     help="install this PPI with every function a stopping trap (dispatches its notifies)")
    sub.choices["compare"].add_argument("--trace", required=True)
    sub.choices["fan-compare"].add_argument("--trace", action="append", required=True,
                                            help="VARIANT=PATH; ifr-defaults is required")
    args = ap.parse_args(argv)

    image = verify_image(args.rom, args.sha256sums)
    f, _, payload = extract_module(image, args.module)
    if bp.sha256(payload) != args.payload_sha256.lower():
        raise SystemExit(f"{args.module}: payload SHA-256 {bp.sha256(payload)} is not the pinned value")
    if args.cmd == "fan-compare":
        traces = {}
        for item in args.trace:
            variant, path = item.split("=", 1)
            traces[variant] = json.loads(Path(path).read_text())
        for variant, trace in traces.items():
            got = (trace["input"].get("setup_fixture") or {}).get("variant")
            if got != variant or trace["input"]["payload_sha256"] != bp.sha256(payload):
                raise SystemExit(f"trace for {variant} was not run with that fixture and payload")
        doc = fan_compare(traces, payload)
        Path(args.output).write_text(json.dumps(doc, indent=1) + "\n")
        print(f"{doc['variants_agree']}/{doc['variants_total']} variants agree with CAP-019's prediction")
        return 0 if doc["variants_agree"] == doc["variants_total"] else 1
    if args.cmd == "compare":
        doc = compare(json.loads(Path(args.trace).read_text()), payload)
        Path(args.output).write_text(json.dumps(doc, indent=1) + "\n")
        print(f"{doc['entries_agree']}/{doc['entries_total']} entries agree; "
              f"{len(doc['observed_beyond_table'])} SIO accesses beyond the table; "
              f"{len(doc['non_sio_events'])} non-SIO events")
        return 0 if doc["entries_agree"] == doc["entries_total"] else 1
    source = {"file_name": Path(args.rom).name, "sha256": bp.sha256(image), "size": len(image)}
    if args.module in NEEDS_FIXTURE and not args.variant:
        raise SystemExit(f"{args.module} reads Setup: pass --variant")
    fixture = setup_fixture(args.variant) if args.variant else None
    traces = [execute(payload, read_default=args.read_default, python=args.python, fixture=fixture,
                      install_ppis=args.install_ppi, module=_module_meta(f, payload), source=source)
              for _ in range(args.repeat)]
    hashes = sorted({t["hashes"]["trace_sha256"] for t in traces})
    doc = traces[0]
    doc["repeat"] = {"runs": len(traces), "distinct_trace_sha256": hashes}
    Path(args.output).write_text(json.dumps(doc, indent=1) + "\n")
    r = doc["result"]
    print(f"{r['status']}: {(r.get('stop') or {}).get('reason', 'returned')}; {len(doc['events'])} events; "
          f"trace {doc['hashes']['trace_sha256']}; {len(hashes)} distinct hash(es) over {len(traces)} run(s)")
    return 0 if r["status"] == "returned" and len(hashes) == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
