"""Export the workbench's project history from committed records and GitHub issue state.

Writes apps/bc250-cloud/python/data/history.json (schemas/workbench-history.schema.json):

* fidelity_history: every commit that changed research/virt/fidelity-gates.json, with the
  level, gate and milestone statuses it left and the status changes it made (an empty
  list when the commit only refreshed evidence or pins);
* records: the fidelity-gate artifacts plus every committed QEMU guest run report found
  under research/ (see is_run_report), each with its SHA-256 at export and the commits
  that added and last changed it;
* tickets: backlog issues with their GitHub state (the backlog file's own status field
  is not maintained, so GitHub is the source for open/closed);
* board: commissioning stages from docs/HARDWARE-CHECK.md and the unresolved hardware
  conflicts kept in research/virt/peripheral-map.json.

Run it from a full clone (it reads git history) with an authenticated gh CLI. Output is
deterministic for a given commit and issue state: no wall-clock time is recorded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "apps" / "bc250-cloud" / "python" / "data" / "history.json"
GATES = "research/virt/fidelity-gates.json"
REPO = "zachshallbetter/bc250-platform"
RESULT_KEYS = ("passed", "stop", "expected_outcome_observed", "decision", "result")
# docs/HARDWARE-CHECK.md, "Two stages, with a strict gate between them".
BOARD_STAGES = (
    ("A", "Cold inspection, before any power"),
    ("B", "Baseline inventory, after independently approved electrical commissioning"),
    ("C", "Reconciliation and human review"),
    ("D", "Adaptive setup planning"),
)
TICKET_ID = re.compile(r"^([A-Z][A-Z0-9]*-\d{3})\b")


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout


def gate_statuses(doc: dict) -> dict:
    statuses = {}
    for level in doc["levels"]:
        statuses[level["id"]] = level["status"]
        for gate in level["gates"]:
            statuses[gate["id"]] = gate["status"]
    for milestone in doc.get("milestones", []):
        statuses[milestone["id"]] = milestone["decision"]
    return statuses


def fidelity_history(commits: list) -> list:
    """``commits`` are (sha, date, subject, doc) oldest first; returns one entry per commit, newest first."""
    entries, previous = [], {}
    for sha, date, subject, doc in commits:
        current = gate_statuses(doc)
        changes = [{"id": key, "from": previous.get(key), "to": current.get(key)}
                   for key in sorted(set(previous) | set(current)) if previous.get(key) != current.get(key)]
        entries.append({"commit": sha, "date": date, "subject": subject, "as_of": doc.get("as_of"),
                        "statuses": current, "changes": changes})
        previous = current
    return list(reversed(entries))


def read_fidelity_commits() -> list:
    commits = []
    for line in reversed(git("log", "--format=%H%x09%cI%x09%s", "--", GATES).splitlines()):
        sha, date, subject = line.split("\t", 2)
        commits.append((sha, date, subject, json.loads(git("show", f"{sha}:{GATES}"))))
    return commits


def record_result(path: Path) -> dict:
    if path.suffix != ".json":
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return {k: doc[k] for k in RESULT_KEYS if isinstance(doc, dict) and isinstance(doc.get(k), (str, bool, int))}


def is_run_report(doc: object) -> bool:
    """A QEMU guest run report: the shape tools/amdgpu_probe_boundary.py and tools/robin_pci_boot.py write."""
    return (isinstance(doc, dict) and isinstance(doc.get("issue"), str) and isinstance(doc.get("stop"), str)
            and isinstance(doc.get("qemu"), dict) and isinstance(doc.get("guest"), (dict, type(None))))


def run_report_rows(known_paths: set) -> list:
    """Committed run reports not already listed as fidelity-gate artifacts, found by shape, not by name."""
    rows = []
    for rel in sorted(git("ls-files", "research/**/*.json").splitlines()):
        if rel in known_paths:
            continue
        try:
            doc = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if is_run_report(doc):
            rel_path = Path(rel)
            rid = f"{rel_path.parent.name}-{rel_path.stem}"
            note = " · ".join(str(doc[k]) for k in ("profile", "discovery") if isinstance(doc.get(k), str))
            rows.append((rid, "synthetic_run", doc["issue"], rel, note or "QEMU guest run report"))
    return rows


def records(gates_doc: dict) -> list:
    rows = [(rid, a["kind"], a.get("issue"), a["path"], a.get("note", "")) for rid, a in gates_doc["artifacts"].items()]
    rows += run_report_rows({row[3] for row in rows})
    out = []
    for rid, kind, issue, rel, note in rows:
        path = ROOT / rel
        log = git("log", "--format=%H%x09%cI", "--", rel).splitlines()
        if not path.is_file() or not log:
            raise SystemExit(f"record {rid} is not a committed file: {rel}")
        last, first = log[0].split("\t"), log[-1].split("\t")
        out.append({"id": rid, "kind": kind, "issue": issue, "path": rel, "note": note,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "added": {"commit": first[0], "date": first[1]},
                    "last_changed": {"commit": last[0], "date": last[1]},
                    "result": record_result(path)})
    return sorted(out, key=lambda r: (r["last_changed"]["date"], r["id"]), reverse=True)


def tickets(issues: list) -> list:
    backlog = {item["id"]: item for item in json.loads((ROOT / "backlog" / "issues.json").read_text(encoding="utf-8"))}
    out = []
    for issue in issues:
        match = TICKET_ID.match(issue["title"])
        if not match or match.group(1) not in backlog:
            continue
        item = backlog[match.group(1)]
        out.append({"id": item["id"], "number": issue["number"], "title": item["title"],
                    "workstream": item["workstream"], "priority": item["priority"],
                    "execution_stage": item.get("execution_stage"), "state": issue["state"].lower(),
                    "created": issue["createdAt"], "closed": issue["closedAt"]})
    return sorted(out, key=lambda t: t["id"])


def read_issues() -> list:
    raw = subprocess.run(["gh", "issue", "list", "--repo", REPO, "--state", "all", "--limit", "500",
                          "--json", "number,title,state,createdAt,closedAt"],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(raw)


def board() -> dict:
    pmap = json.loads((ROOT / "research" / "virt" / "peripheral-map.json").read_text(encoding="utf-8"))
    return {
        "physical_board_connected": False,
        "stages": [{"id": sid, "title": title, "status": "not_started", "source": "docs/HARDWARE-CHECK.md"}
                   for sid, title in BOARD_STAGES],
        "conflicts": [{"id": c["id"], "subject": c["subject"], "state": c["state"],
                       "claims": [claim["summary"] for claim in c["claims"]],
                       "virtual_handling": c.get("virtual_handling", "")} for c in pmap["conflicts"]],
        "conflicts_source": "research/virt/peripheral-map.json",
    }


def build(commits: list, issues: list) -> dict:
    head, date = git("log", "-1", "--format=%H%x09%cI").strip().split("\t")
    gates_doc = json.loads((ROOT / GATES).read_text(encoding="utf-8"))
    return {
        "schema_version": "0.1",
        "generated": {"commit": head, "commit_date": date, "tool": "tools/export_workbench_history.py",
                      "ticket_source": f"GitHub issues of {REPO} at export time"},
        "fidelity_history": fidelity_history(commits),
        "records": records(gates_doc),
        "tickets": tickets(issues),
        "board": board(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        raise SystemExit("needs full git history; run from a full clone")
    doc = build(read_fidelity_commits(), read_issues())
    args.out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{args.out}: {len(doc['fidelity_history'])} fidelity revisions, {len(doc['records'])} records, "
          f"{len(doc['tickets'])} tickets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
