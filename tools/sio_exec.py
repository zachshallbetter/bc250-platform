"""Run a BIOS PEIM in a sandboxed emulator against a modeled Super I/O, and compare.

VIRT-011. The parent process (this file) never executes firmware code. It:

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
checks it against the emulated port trace entry by entry.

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
SUPPORTED_MODULES = ("NCT6686DPeiInit",)  # FanTuningPei needs the PEI variable service and a Setup fixture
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


def execute(payload, *, limits=None, read_default=0x00, python=None, module=None, source=None):
    """Run a TE payload in the sandboxed worker and return the trace document."""
    limits = dict(DEFAULT_LIMITS, **(limits or {}))
    digest = hashlib.sha256(payload).hexdigest()
    job = {"job": "execute", "payload_b64": base64.b64encode(payload).decode(), "payload_sha256": digest,
           "limits": {k: limits[k] for k in ("max_instructions", "max_guest_bytes")},
           "model": {"read_default": read_default}}
    events, result, sandbox = run_worker(job, limits, python)
    return build_trace(events, result, sandbox, limits, read_default, payload, module, source)


def build_trace(events, result, sandbox, limits, read_default, payload, module=None, source=None):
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
        "model": {"sio": w.ENVIRONMENT["sio_model"], "read_default": read_default,
                  "chip_id": "0xD440 at 0x20/0x21 (Linux nct6683 NCT6686D_ID; revision not pinned)",
                  "ecam_registers": sorted(f"{p + o:#x}" for p, regs in w.ECAM_MODEL.items() for o in regs)},
        "input": {"module": module or {"name": "synthetic"}, "payload_format": "te",
                  "payload_sha256": hashlib.sha256(payload).hexdigest(), "payload_size": len(payload),
                  "source": source},
        "result": result,
        "events": events,
        "hashes": {"canonicalization": CANONICAL, "trace_sha256": sha(events),
                   "sio_port_trace_sha256": sha(sio_port_sequence(events))},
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


# ------------------------------------------------------------------ CLI
def _module_meta(f, payload):
    return {"name": f["name"], "guid": f["guid"], "payload_sha256": bp.sha256(payload)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "compare"):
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
    sub.choices["compare"].add_argument("--trace", required=True)
    args = ap.parse_args(argv)

    image = verify_image(args.rom, args.sha256sums)
    f, _, payload = extract_module(image, args.module)
    if bp.sha256(payload) != args.payload_sha256.lower():
        raise SystemExit(f"{args.module}: payload SHA-256 {bp.sha256(payload)} is not the pinned value")
    if args.cmd == "compare":
        doc = compare(json.loads(Path(args.trace).read_text()), payload)
        Path(args.output).write_text(json.dumps(doc, indent=1) + "\n")
        print(f"{doc['entries_agree']}/{doc['entries_total']} entries agree; "
              f"{len(doc['observed_beyond_table'])} SIO accesses beyond the table; "
              f"{len(doc['non_sio_events'])} non-SIO events")
        return 0 if doc["entries_agree"] == doc["entries_total"] else 1
    source = {"file_name": Path(args.rom).name, "sha256": bp.sha256(image), "size": len(image)}
    traces = [execute(payload, read_default=args.read_default, python=args.python,
                      module=_module_meta(f, payload), source=source) for _ in range(args.repeat)]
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
