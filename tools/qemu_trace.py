"""Deterministic QEMU bus/register tracing and negative-contract replay for the edu spike (VIRT-005).

Builds on tools/pci_spike.py (allowlisted edu fixture) and tools/qemu_smoke.py (bounded TCG boot).
QEMU's own trace events record every PCI config access, BAR mapping change and MMIO access
of the test device (`pci_cfg_read/write`, `pci_update_mappings_add/del`,
`memory_region_ops_read/write`). This tool:

* captures those events from a pinned offline run and keeps only the test device's;
* normalizes them (BAR-relative offsets, values masked to the access size, host pointers
  and CPU indices dropped, status-poll runs collapsed) and hashes a canonical serialization;
* compares the observed MMIO events side by side with the events the register map predicts;
* refuses malformed or unsafe fixtures, unsupported registers and invalid state transitions
  before anything runs, and reports a negative result with full diagnostic events.

Every event carries a status: ``observed`` (from QEMU's trace), ``source_backed`` (expected from
the cited QEMU edu documentation and source) or ``synthetic`` (produced by this harness).
None of this is BC-250 or Robin behavior.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = {"tool": "tools/qemu_trace.py", "version": "0.1"}
TRACE_EVENTS = ("memory_region_ops_*", "pci_cfg_*", "pci_update_mappings_*")
DEVICE, REGION = "edu", "edu-mmio"
MAX_TRACE_BYTES = 64 * 1024 * 1024
MAX_DEVICE_EVENTS = 20000
STATUS_OFFSET, COMPUTING_BIT = 0x20, 0x01
LABEL = "QEMU edu test device bus trace; NOT BC-250 or Robin behavior"

_spec = importlib.util.spec_from_file_location("pci_spike", Path(__file__).with_name("pci_spike.py"))
SPIKE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SPIKE)

CFG = re.compile(r"^pci_cfg_(read|write) (\S+) ([0-9a-f]{2}:[0-9a-f]{2}\.[0-7]) @0x([0-9a-f]+) (?:->|<-) 0x([0-9a-f]+)$")
MAP_RE = re.compile(r"^pci_update_mappings_(add|del) (\S+) ([0-9a-f]{2}:[0-9a-f]{2}\.[0-7]) (\d+),0x([0-9a-f]+)\+0x([0-9a-f]+)$")
MMIO = re.compile(r"^memory_region_ops_(read|write) cpu -?\d+ mr 0x[0-9a-f]+ addr 0x([0-9a-f]+) value 0x([0-9a-f]+) "
                  r"size (\d+) name '([^']+)'$")


class TraceRejected(ValueError):
    """A trace or fixture is malformed, oversized or unsafe."""


def diag(code, message, **detail):
    return {"source": "harness", "kind": "diagnostic", "status": "synthetic", "code": code, "message": message, **detail}


# --------------------------------------------------------------------------- capture parsing
def parse_qemu_trace(text, device=DEVICE, region=REGION):
    """Test-device events from QEMU's log trace backend, in order. Raises TraceRejected when oversized."""
    if len(text) > MAX_TRACE_BYTES:
        raise TraceRejected(f"trace exceeds {MAX_TRACE_BYTES} bytes")
    events, bar0 = [], None
    for line in text.splitlines():
        line = line.strip()
        cfg, bar, mmio = CFG.match(line), MAP_RE.match(line), MMIO.match(line)
        if cfg and cfg.group(2) == device:
            events.append({"source": "qemu_trace", "kind": f"pci_cfg_{cfg.group(1)}", "status": "observed",
                           "bdf": cfg.group(3), "offset": int(cfg.group(4), 16), "value": int(cfg.group(5), 16)})
        elif bar and bar.group(2) == device:
            index, base, size = int(bar.group(4)), int(bar.group(5), 16), int(bar.group(6), 16)
            if index == 0:
                bar0 = base if bar.group(1) == "add" else None
            events.append({"source": "qemu_trace", "kind": "bar_map" if bar.group(1) == "add" else "bar_unmap",
                           "status": "observed", "bdf": bar.group(3), "bar": index, "base": base, "size": size})
        elif mmio and mmio.group(5) == region:
            addr, size = int(mmio.group(2), 16), int(mmio.group(4))
            events.append({"source": "qemu_trace", "kind": f"mmio_{mmio.group(1)}", "status": "observed",
                           "offset": addr - bar0 if bar0 is not None and addr >= bar0 else None,
                           "size": size, "value": int(mmio.group(3), 16) & ((1 << (8 * size)) - 1)})
        if len(events) > MAX_DEVICE_EVENTS:
            raise TraceRejected(f"more than {MAX_DEVICE_EVENTS} device events")
    return events


def normalize(events):
    """Collapse status-poll runs (their length depends on host timing) and drop unstable fields."""
    out, i = [], 0
    while i < len(events):
        e = events[i]
        if e["kind"] == "mmio_read" and e.get("offset") == STATUS_OFFSET:
            j = i
            while (j < len(events) and events[j]["kind"] == "mmio_read" and events[j].get("offset") == STATUS_OFFSET
                   and events[j]["value"] & COMPUTING_BIT):
                j += 1
            if j < len(events) and events[j]["kind"] == "mmio_read" and events[j].get("offset") == STATUS_OFFSET:
                out.append({**events[j], "kind": "mmio_poll_clear", "collapsed_reads": j - i + 1})
                i = j + 1
                continue
        out.append(dict(e))
        i += 1
    for seq, e in enumerate(out):
        e["seq"] = seq
    return out


CANONICAL_FIELDS = ("seq", "source", "kind", "status", "bdf", "bar", "base", "size", "offset", "value")


def canonical(events):
    """Canonical bytes: fixed field set in fixed order, sorted keys, no whitespace. Excludes poll-run lengths."""
    rows = [{k: e[k] for k in CANONICAL_FIELDS if k in e} for e in events]
    return json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def trace_hash(events):
    return hashlib.sha256(canonical(events)).hexdigest()


# --------------------------------------------------------------------------- expectations and comparison
def expected_mmio(ops):
    """MMIO bus events the register map predicts for ``ops`` (pci_spike.plan output)."""
    out = []
    for op in ops:
        if op["width"] in (1, 2):
            continue  # below edu's valid.min_access_size: QEMU's memory core drops them before the device
        mask = (1 << (8 * op["width"])) - 1
        if op["kind"] == "write":
            kind, value = "mmio_write", op["value"] & mask
        elif op["kind"] == "poll_clear":
            kind, value = "mmio_poll_clear", op["expect"]
        else:
            kind, value = "mmio_read", op["expect"]
        status = "source_backed" if op["backing"] == "simulator_only_fixture" else "synthetic"
        out.append({"source": "expectation", "kind": kind, "status": status, "op": op["id"],
                    "offset": op["offset"], "size": op["width"], "value": value})
    return out


def compare(expected, observed):
    """Side-by-side comparison of expected and observed MMIO events. Returns (rows, diagnostics)."""
    mmio = [e for e in observed if e["kind"].startswith("mmio_")]
    rows, diags = [], []
    for i in range(max(len(expected), len(mmio))):
        exp = expected[i] if i < len(expected) else None
        obs = mmio[i] if i < len(mmio) else None
        match = bool(exp and obs and all(exp[k] == obs.get(k) for k in ("kind", "offset", "size", "value")))
        rows.append({"index": i, "expected": exp, "observed": obs, "match": match})
        if not match:
            diags.append(diag("TRACE_MISMATCH", f"bus event {i} differs from the register-map expectation",
                              expected=exp, observed=obs))
    return rows, diags


# --------------------------------------------------------------------------- fixture checks
FIXTURE_KEYS = {"id", "kind", "register", "offset", "width", "value", "expect"}
NO_PREFLIGHT = object()


def check_fixture(reg_map, fixture):
    """Refuse a replay fixture before anything runs. Returns a list of diagnostic events (empty = accepted).

    Checks: shape (MALFORMED_REQUEST), the pci_spike allowlist (its error codes), and edu's documented
    state machine: after a factorial write the device is computing until a status poll sees bit 0 clear;
    reading or rewriting the factorial register meanwhile is an INVALID_TRANSITION (edu ignores the write
    and the read would return a stale value; edu.c:243-275, edu.rst:52-63).
    """
    diags = []
    if not isinstance(fixture, list) or not fixture or len(fixture) > 255:
        return [diag("MALFORMED_REQUEST", "fixture must be a non-empty list of at most 255 requests")]
    registers = {r["id"]: r for r in reg_map["registers"]}
    computing = False
    for index, req in enumerate(fixture):
        if not isinstance(req, dict) or set(req) - FIXTURE_KEYS or "kind" not in req or "width" not in req \
                or ("register" in req) == ("offset" in req) or not isinstance(req.get("width"), int) \
                or not isinstance(req.get("value", 0), int):
            diags.append(diag("MALFORMED_REQUEST", "request has a missing, unknown or mistyped field", index=index,
                              request=req if isinstance(req, dict) else repr(req)))
            continue
        error = SPIKE.validate_request(reg_map, req, in_sequence=True)
        if error:
            diags.append(diag(error, "request refused by the allowlist", index=index, request=req))
            continue
        offset = registers[req["register"]]["offset"] if "register" in req else req["offset"]
        if offset == 0x08 and computing:
            diags.append(diag("INVALID_TRANSITION", "factorial register accessed while the device is computing",
                              index=index, request=req, state="computing"))
        if req["kind"] == "write" and offset == 0x08:
            computing = True
        if req["kind"] == "poll_clear" and offset == STATUS_OFFSET and req.get("value", 0) & COMPUTING_BIT:
            computing = False
    return diags


# --------------------------------------------------------------------------- runs
def sha256_path(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def version_hashes(qemu, image, probe_sha, run_binary=True):
    """File hashes of every pinned input; ``run_binary=False`` records no version so nothing is executed."""
    tools = ("tools/qemu_trace.py", "tools/pci_spike.py", "tools/qemu_smoke.py")
    return {"qemu_binary": SPIKE.SMOKE.sha256_file(Path(qemu).resolve()),
            "qemu_version": SPIKE.SMOKE.qemu_version(qemu) if run_binary else None,
            "image": SPIKE.SMOKE.sha256_file(image), "register_map": sha256_path(SPIKE.MAP), "probe": probe_sha,
            **{t: sha256_path(ROOT / t) for t in tools}}


def capture(qemu, image, timeout, workdir, ops, include_device=True):
    """One pinned offline run with QEMU tracing. Returns a run record; never raises for a failed boot."""
    raw = Path(workdir) / "qemu-trace.log"
    trace_args = [arg for event in TRACE_EVENTS for arg in ("-trace", f"enable={event}")] + ["-D", str(raw)]
    result, code, probe_sha = SPIKE.run_spike(qemu, image, timeout, Path(workdir) / "serial.log", ops,
                                              extra_args=trace_args, include_device=include_device)
    diags = []
    if code != 0:
        diags.append(diag("BOOT_FAILED", f"boot harness reported {result['failure']}", failure=result["failure"]))
    try:
        events = normalize(parse_qemu_trace(raw.read_text(encoding="utf-8", errors="replace") if raw.exists() else ""))
    except TraceRejected as exc:
        events = []
        diags.append(diag("TRACE_REJECTED", str(exc)))
    if not any(e["kind"].startswith("pci_cfg") for e in events):
        diags.append(diag("DEVICE_MISSING", "no PCI configuration access to the test device was traced"))
    guest = result.get("inventory")
    if guest is None or guest.get("enumeration") is None:
        diags.append(diag("DEVICE_NOT_ENUMERATED", "the guest did not report the test device"))
    return {"events": events, "hash": trace_hash(events), "diagnostics": diags, "probe_sha": probe_sha,
            "boot": {k: result[k] for k in ("passed", "failure", "duration_seconds", "timeout_seconds")}}


def replay(qemu, image, timeout, runs=2, include_device=True, fixture=NO_PREFLIGHT):
    """Replay the built-in edu plan. A supplied fixture is used only for preflight validation."""
    reg_map = SPIKE.load_map()
    pre, preflight = [], "not_requested"
    if fixture is not NO_PREFLIGHT:
        pre = check_fixture(reg_map, fixture)
        preflight = "refused" if pre else "accepted"
    doc = {"schema_version": "0.1", "trace_kind": "bc250_bus_trace_replay", "issue": "VIRT-005", "label": LABEL,
           "tool": dict(TOOL), "trace_events": list(TRACE_EVENTS), "runs": [], "diagnostics": list(pre),
           "fixture_preflight": preflight, "operation_ids": []}
    if pre:
        doc.update(passed=False, normalized_hash=None, version_hashes=version_hashes(qemu, image, None, run_binary=False),
                   comparison=[], limitations=["Fixture refused before any run; no QEMU process was started."])
        return doc
    ops = SPIKE.plan(reg_map)
    doc["operation_ids"] = [op["id"] for op in ops]
    expected = expected_mmio(ops)
    records = []
    for _ in range(runs):
        with tempfile.TemporaryDirectory() as work:
            records.append(capture(qemu, image, timeout, work, ops, include_device))
    rows, cmp_diags = compare(expected, records[0]["events"])
    diags = [d for r in records for d in r["diagnostics"]] + (cmp_diags if include_device else [])
    hashes = {r["hash"] for r in records}
    if len(hashes) != 1:
        diags.append(diag("NONDETERMINISTIC", "normalized traces differ between identical runs",
                          hashes=sorted(hashes)))
    doc.update(
        runs=[{"hash": r["hash"], "events": len(r["events"]), "boot": r["boot"]} for r in records],
        normalized_hash=records[0]["hash"] if len(hashes) == 1 else None,
        version_hashes=version_hashes(qemu, image, records[0]["probe_sha"]),
        events=records[0]["events"], expected=expected, comparison=rows, diagnostics=diags,
        passed=not diags,
        limitations=["QEMU's edu test device under TCG; the trace shows QEMU's device model, not BC-250 or Robin hardware.",
                     "Virtual time is not recorded: wall-clock-dependent fields are excluded so identical runs hash equal.",
                     "Status-poll runs are collapsed; their raw length is kept in collapsed_reads but not hashed."])
    return doc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--image-sha256", required=True)
    parser.add_argument("--qemu", default=shutil.which("qemu-system-x86_64"))
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--preflight-fixture", "--fixture", type=Path,
                        help="validate a JSON request list only; QEMU always runs the built-in edu plan")
    parser.add_argument("--omit-device", action="store_true", help="regression case: boot without the test device")
    parser.add_argument("--output", type=Path, help="new trace file to create (never overwritten)")
    args = parser.parse_args(argv)
    if not args.qemu or not Path(args.qemu).is_file():
        parser.error("qemu-system-x86_64 not found")
    if not 1 <= args.runs <= 5 or not 30 <= args.timeout <= 3600:
        parser.error("runs must be 1-5 and timeout 30-3600 seconds")
    if SPIKE.SMOKE.sha256_file(args.image) != args.image_sha256.lower():
        parser.error("image SHA-256 does not match --image-sha256")
    fixture = json.loads(args.preflight_fixture.read_text(encoding="utf-8")) if args.preflight_fixture else NO_PREFLIGHT
    doc = replay(args.qemu, args.image, args.timeout, args.runs, not args.omit_device, fixture)
    print(json.dumps({"passed": doc["passed"], "normalized_hash": doc["normalized_hash"],
                      "fixture_preflight": doc["fixture_preflight"], "operation_ids": doc["operation_ids"],
                      "diagnostics": [d["code"] for d in doc["diagnostics"]]}, indent=1))
    if args.output:
        with open(args.output, "x", encoding="utf-8") as handle:
            handle.write(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return 0 if doc["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
