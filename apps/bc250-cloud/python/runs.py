"""In-memory run history for the workbench (this server process only).

Each simulation and BIOS-settings evaluation the service answers is kept here so the
workspace pages can list and reopen earlier runs. Nothing is written to disk: the log
is shared by every client of this process, holds at most CAPACITY runs, and is empty
again after a restart. Entries hold only the bounded request and its MODEL_ONLY result.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import threading
import time

CAPACITY = 50
KINDS = ("simulation", "firmware_settings")
SCOPE = "this server process; shared by every client; cleared on restart; never persisted"


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class RunLog:
    def __init__(self, capacity: int = CAPACITY, clock=time.time):
        self._lock = threading.Lock()
        self._runs: deque = deque(maxlen=capacity)
        self._next_id = 1
        self._clock = clock
        self.capacity = capacity
        self.started_at = _iso(clock())

    def record(self, kind: str, request: object, result: dict, summary: dict) -> dict:
        if kind not in KINDS:
            raise ValueError(f"unknown run kind: {kind}")
        with self._lock:
            entry = {"id": self._next_id, "kind": kind, "at": _iso(self._clock()), "summary": dict(summary),
                     "request": request, "result": result}
            self._next_id += 1
            self._runs.append(entry)
        return entry

    def view(self) -> dict:
        with self._lock:
            runs = [{k: e[k] for k in ("id", "kind", "at", "summary")} for e in reversed(self._runs)]
        return {"persisted": False, "scope": SCOPE, "capacity": self.capacity, "started_at": self.started_at,
                "runs": runs}

    def get(self, run_id: int) -> dict | None:
        with self._lock:
            return next((dict(e) for e in self._runs if e["id"] == run_id), None)


def simulation_summary(result: dict) -> dict:
    request = result["request"]
    return {"scenario": request["scenario"], "variant_profile": request["variant_profile"],
            "success": result["success"], "final_state": result["final_state"]["system"],
            "events": len(result["events"]), "virtual_ticks": result["virtual_ticks_executed"],
            "trace_sha256": result["trace_sha256"]}


def settings_summary(label: str, result: dict) -> dict:
    accepted = sum(1 for r in result["results"] if r["accepted"])
    return {"profile": label, "changes": len(result["results"]), "accepted": accepted,
            "rejected": len(result["results"]) - accepted,
            "changed_bytes": sum(len(v["changed_bytes"]) for v in result["variable_changes"])}
