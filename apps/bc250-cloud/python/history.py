"""Project history bundled with the workbench (data/history.json).

tools/export_workbench_history.py writes the file from committed repository records and
GitHub issue state; schemas/workbench-history.schema.json describes it. The service only
serves it. Every entry says when and from which commit it was exported, so a stale export
is visible rather than presented as current.
"""
from __future__ import annotations

import json
from pathlib import Path

HISTORY_PATH = Path(__file__).resolve().parent / "data" / "history.json"
SECTIONS = ("generated", "fidelity_history", "records", "tickets", "board")


class HistoryError(ValueError):
    """The bundled history export is missing or malformed."""


def load(path: Path = HISTORY_PATH) -> dict:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HistoryError(f"history export unreadable: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("schema_version") != "0.1":
        raise HistoryError("history export must be a schema_version 0.1 object")
    missing = [key for key in SECTIONS if key not in doc]
    if missing:
        raise HistoryError(f"history export lacks {', '.join(missing)}")
    return doc
