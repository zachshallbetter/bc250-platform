"""Firmware setup model for the synthetic workbench, built from BC-250 firmware profiles.

A profile (schemas/bios-profile.schema.json, produced by tools/bios_profile.py)
describes an image's HII setup menus and the NVRAM bytes behind them. This
module reproduces how the setup UI reads, shows and stores those questions:
condition evaluation, option/range validation and the resulting variable
bytes. It never executes firmware, writes NVRAM, or reaches a device; every
settings evaluation runs on an ephemeral copy and is discarded.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

PROFILE_KIND = "bc250_firmware_profile"
PROFILE_SCHEMA = "0.1"
LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
GUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
MAX_PROFILE_BYTES = 16 * 1024 * 1024
MAX_CHANGES = 64
STORED_KINDS = ("one_of", "checkbox", "numeric")
# Menu-area hints by form title. They name where a menu sits in the source
# component catalog; they are not evidence that an option reaches that part.
COMPONENT_HINTS = (
    (("GFX", "NBIO", "North Bridge", "CPU", "Node 0", "PSP", "AMD Firmware"), ("U25",)),
    (("Memory",), ("U25", "U27/29/31/33/37/39/41/43")),
    (("South Bridge", "SB ", "IMC"), ("SU1",)),
    (("Hardware Monitor",), ("UIO1",)),
)


class ProfileError(ValueError):
    """A profile file is malformed; the service refuses to start with it."""


class SettingsError(ValueError):
    """A settings request is outside the model's accepted shape."""


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise ProfileError(message)


def validate_profile(doc: object, origin: str) -> dict:
    """Structural checks the service relies on (full schema checks run in CI)."""
    _require(isinstance(doc, dict), f"{origin}: profile must be an object")
    _require(doc.get("profile_kind") == PROFILE_KIND, f"{origin}: not a firmware profile")
    _require(doc.get("schema_version") == PROFILE_SCHEMA, f"{origin}: unsupported schema_version")
    extractor = doc.get("extractor") or {}
    _require(extractor.get("tool") == "tools/bios_profile.py" and isinstance(extractor.get("version"), str),
             f"{origin}: extractor provenance missing")
    export = doc.get("export")
    _require(export is None or export.get("kind") == "workbench", f"{origin}: unknown export kind")
    _require(isinstance(doc.get("label"), str) and LABEL_RE.match(doc["label"]) is not None,
             f"{origin}: label must match {LABEL_RE.pattern}")
    evidence = doc.get("evidence", {})
    _require(evidence.get("origin") == "external_source" and evidence.get("verification") == "unverified",
             f"{origin}: profile evidence must stay external_source/unverified")
    menus = doc.get("setup_menus")
    _require(isinstance(menus, list) and menus, f"{origin}: setup_menus missing")
    for menu in menus:
        fs = menu.get("formset") or {}
        _require(isinstance(fs.get("guid"), str) and GUID_RE.match(fs["guid"]) is not None,
                 f"{origin}: formset guid malformed")
        _require(isinstance(menu.get("forms"), list), f"{origin}: forms missing")
        sizes = {v["id"]: v.get("size") for v in menu.get("varstores", [])}
        for form in menu["forms"]:
            _require(type(form.get("id")) is int and isinstance(form.get("items"), list),
                     f"{origin}: form malformed")
            for item in form["items"]:
                if item.get("kind") in STORED_KINDS and item.get("offset") is not None:
                    width, size = item.get("width"), sizes.get(item.get("varstore_id"))
                    _require(width in (1, 2, 4, 8) and type(item["offset"]) is int,
                             f"{origin}: question {item.get('question_id')} storage malformed")
                    _require(size is None or item["offset"] + width <= size,
                             f"{origin}: question {item.get('question_id')} exceeds its varstore")
    nvram = doc.get("nvram")
    if nvram is not None:
        for var in list(nvram.get("current", {}).values()):
            _require(re.fullmatch(r"(?:[0-9a-f]{2})*", var.get("data", "")) is not None,
                     f"{origin}: NVRAM data must be lowercase hex")
    return doc


def load_profiles(directory: str | None) -> dict:
    """Load every *.json profile in `directory`; missing directory means no profiles."""
    if not directory:
        return {}
    root = Path(directory)
    if not root.is_dir():
        raise ProfileError(f"firmware profile directory not found: {directory}")
    profiles = {}
    for path in sorted(root.glob("*.json")):
        if path.stat().st_size > MAX_PROFILE_BYTES:
            raise ProfileError(f"{path.name}: profile exceeds {MAX_PROFILE_BYTES} bytes")
        doc = validate_profile(json.loads(path.read_text(encoding="utf-8")), path.name)
        if doc["label"] in profiles:
            raise ProfileError(f"{path.name}: duplicate profile label {doc['label']}")
        profiles[doc["label"]] = FirmwareModel(doc)
    return profiles


class FirmwareModel:
    def __init__(self, doc: dict) -> None:
        self.doc = doc
        self.menus = {m["formset"]["guid"]: m for m in doc["setup_menus"]}
        self.forms = {(g, f["id"]): f for g, m in self.menus.items() for f in m["forms"]}
        self.questions = {}
        for g, menu in self.menus.items():
            stores = {v["id"]: v for v in menu["varstores"]}
            for form in menu["forms"]:
                for item in form["items"]:
                    if "question_id" in item:
                        self.questions.setdefault((g, item["question_id"]), (item, stores.get(item.get("varstore_id"))))
        self.base_vars = {}
        nvram = doc.get("nvram") or {}
        for key, var in nvram.get("current", {}).items():
            self.base_vars[key] = bytes.fromhex(var["data"])

    # ------------------------------------------------------------------ summaries
    def summary(self) -> dict:
        doc = self.doc
        return {
            "label": doc["label"], "source_sha256": doc["source"]["sha256"],
            "source_file": doc["source"]["file_name"], "source_size": doc["source"]["size"],
            "evidence": doc["evidence"], "extractor": doc["extractor"], "export": doc["export"],
            "configuration_status": "authentic firmware configuration; hardware behavior unverified",
            "value_source": ("ifr_default_reconstruction" if doc["export"] else "image_nvram"),
            "top_level_tabs": [{"title": t["title"], "formset_guid": t["formset_guid"],
                                "form_id": t["form_id"]} for t in doc["top_level_tabs"]],
            "formsets": [{"guid": g, "title": m["formset"]["title"], "module": m["module"],
                          "form_count": len(m["forms"]),
                          "question_count": sum(1 for f in m["forms"] for i in f["items"] if "question_id" in i)}
                         for g, m in self.menus.items()],
            "nvram_variables_loaded": sorted(self.base_vars),
            "default_consistency": doc["default_consistency"],
            "modification": doc["modification"],
            "limitations": doc["limitations"],
        }

    def form_index(self) -> list:
        return [{"formset_guid": g, "form_id": f["id"], "title": f["title"],
                 "item_count": len(f["items"]), "component_hint": component_hint(f["title"])}
                for (g, _), f in self.forms.items()]

    # ------------------------------------------------------------------ values
    def _store_key(self, store: dict | None) -> str | None:
        return f"{store['name']}:{store['guid']}" if store and store.get("name") else None

    def read(self, state: dict, formset: str, question_id: int):
        entry = self.questions.get((formset, question_id))
        if entry is None:
            return None
        item, store = entry
        key = self._store_key(store)
        if key is None or key not in state or item.get("offset") is None or "width" not in item:
            return None
        raw = state[key][item["offset"]:item["offset"] + item["width"]]
        if len(raw) != item["width"]:
            return None
        value = int.from_bytes(raw, "little")
        return bool(value) if item["kind"] == "checkbox" else value

    def evaluate(self, state: dict, formset: str, expression: list):
        """Evaluate an IFR postfix expression; None means undetermined by this model."""
        stack = []
        try:
            for tok in expression:
                op = tok["op"]
                if op == "eq_id_val":
                    v = self.read(state, formset, tok["question_id"])
                    stack.append(None if v is None else int(v) == tok["value"])
                elif op == "eq_id_val_list":
                    v = self.read(state, formset, tok["question_id"])
                    stack.append(None if v is None else int(v) in tok["values"])
                elif op == "eq_id_id":
                    a = self.read(state, formset, tok["question_id"])
                    b = self.read(state, formset, tok["other_question_id"])
                    stack.append(None if a is None or b is None else int(a) == int(b))
                elif op == "question_ref1":
                    v = self.read(state, formset, tok["question_id"])
                    stack.append(None if v is None else int(v))
                elif op in ("uint8", "uint16", "uint32", "uint64"):
                    stack.append(tok["value"])
                elif op in ("true", "one"):
                    stack.append(True if op == "true" else 1)
                elif op in ("false", "zero"):
                    stack.append(False if op == "false" else 0)
                elif op == "not":
                    a = stack.pop()
                    stack.append(None if a is None else not a)
                elif op in ("and", "or"):
                    b, a = stack.pop(), stack.pop()
                    if op == "and":
                        stack.append(False if a is False or b is False else None if None in (a, b) else True)
                    else:
                        stack.append(True if a is True or b is True else None if None in (a, b) else bool(a or b))
                elif op in ("equal", "not_equal", "greater_than", "greater_equal", "less_than", "less_equal"):
                    b, a = stack.pop(), stack.pop()
                    if a is None or b is None:
                        stack.append(None)
                    else:
                        a, b = int(a), int(b)
                        stack.append({"equal": a == b, "not_equal": a != b, "greater_than": a > b,
                                      "greater_equal": a >= b, "less_than": a < b,
                                      "less_equal": a <= b}[op])
                else:
                    return None
        except (IndexError, KeyError, TypeError):
            return None
        if len(stack) != 1 or stack[0] is None:
            return None
        return bool(stack[0])

    def visibility(self, state: dict, formset: str, conditions: list) -> str:
        """visible | grayed | suppressed | undetermined, per UEFI condition semantics."""
        result = "visible"
        for cond in conditions:
            value = self.evaluate(state, formset, cond["expression"])
            if value is None:
                result = "undetermined" if result == "visible" else result
            elif value and cond["kind"] in ("suppress_if", "disable_if"):
                return "suppressed"
            elif value and cond["kind"] == "gray_out_if" and result == "visible":
                result = "grayed"
        return result

    # ------------------------------------------------------------------ views
    def form_view(self, formset: str, form_id: int, state: dict | None = None) -> dict:
        form = self.forms.get((formset, form_id))
        if form is None:
            raise SettingsError("form not found in this profile")
        state = state if state is not None else dict(self.base_vars)
        items = []
        for item in form["items"]:
            view = {k: item[k] for k in ("kind", "prompt", "help") if k in item}
            view["visibility"] = self.visibility(state, formset, item["conditions"])
            if "question_id" in item:
                view["question_id"] = item["question_id"]
            if item["kind"] in STORED_KINDS:
                view.update({k: item[k] for k in ("varstore", "offset", "width", "minimum", "maximum",
                                                  "step", "default_value") if k in item})
                view["current_value"] = self.read(state, formset, item["question_id"])
                if "options" in item:
                    view["options"] = [{"text": o["text"], "value": o["value"],
                                        "default": o["default"],
                                        "visibility": self.visibility(state, formset, o.get("conditions", []))}
                                       for o in item["options"]]
            if item["kind"] == "ref":
                target = item.get("target_formset_guid") or formset
                view["target"] = {"formset_guid": target, "form_id": item["target_form_id"],
                                  "resolved": (target, item["target_form_id"]) in self.forms}
            if item["kind"] == "text" and item.get("text_two"):
                view["text_two"] = item["text_two"]
            items.append(view)
        return {"profile": self.doc["label"], "formset_guid": formset, "form_id": form_id,
                "title": form["title"], "component_hint": component_hint(form["title"]),
                "items": items, "mode": "MODEL_ONLY"}

    # ------------------------------------------------------------------ settings
    def apply_settings(self, request: object) -> dict:
        """Validate and apply setup changes to an ephemeral copy of the NVRAM variables."""
        if not isinstance(request, dict) or set(request) != {"changes"}:
            raise SettingsError("settings request accepts only a changes array")
        changes = request["changes"]
        if not isinstance(changes, list) or not 1 <= len(changes) <= MAX_CHANGES:
            raise SettingsError(f"changes must be an array of 1 to {MAX_CHANGES} items")
        state = dict(self.base_vars)
        results = []
        for seq, change in enumerate(changes, 1):
            if not isinstance(change, dict) or set(change) != {"formset_guid", "question_id", "value"}:
                raise SettingsError("each change needs exactly formset_guid, question_id and value")
            results.append(self._apply_one(state, seq, change))
        diffs = []
        for key, data in sorted(state.items()):
            base = self.base_vars[key]
            changed = [i for i in range(len(data)) if data[i] != base[i]]
            if changed:
                diffs.append({"variable": key, "changed_bytes": [
                    {"offset": i, "before": base[i], "after": data[i]} for i in changed]})
        body = {"profile": self.doc["label"], "results": results, "variable_changes": diffs}
        return {**body, "accepted": all(r["accepted"] for r in results),
                "trace_sha256": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
                "mode": "MODEL_ONLY", "persisted": False, "authorized_hardware_operations": [],
                "limitations": ["Ephemeral copy of image NVRAM values; nothing is written or flashed.",
                                "Stored bytes follow the firmware menu definition; hardware effect unverified."]}

    def _apply_one(self, state: dict, seq: int, change: dict) -> dict:
        formset, qid, value = change["formset_guid"], change["question_id"], change["value"]
        out = {"sequence": seq, "formset_guid": formset, "question_id": qid, "accepted": False}
        entry = self.questions.get((formset, qid)) if isinstance(formset, str) and type(qid) is int else None
        if entry is None:
            return {**out, "reason": "unknown question"}
        item, store = entry
        out["prompt"] = item["prompt"]
        key = self._store_key(store)
        if item["kind"] not in STORED_KINDS or item.get("offset") is None:
            return {**out, "reason": "question has no modeled storage"}
        if key not in state:
            return {**out, "reason": "varstore bytes absent from this image's NVRAM"}
        vis = self.visibility(state, formset, item["conditions"])
        if vis != "visible":
            return {**out, "reason": f"question is {vis} in the current state"}
        if item["kind"] == "checkbox":
            if type(value) is not bool:
                return {**out, "reason": "checkbox value must be true or false"}
            number = int(value)
        else:
            if type(value) is not int:
                return {**out, "reason": "value must be an integer"}
            number = value
        if item["kind"] == "one_of":
            allowed = [o for o in item.get("options", [])
                       if self.visibility(state, formset, o.get("conditions", [])) == "visible"]
            if number not in [o["value"] for o in allowed]:
                return {**out, "reason": "value is not a visible option"}
        if item["kind"] == "numeric":
            lo, hi, step = item["minimum"], item["maximum"], item.get("step") or 0
            if not lo <= number <= hi or (step and (number - lo) % step):
                return {**out, "reason": f"value outside {lo}..{hi} step {step or 1}"}
        width = item["width"]
        if not 0 <= number < 1 << (8 * width):
            return {**out, "reason": "value does not fit the stored width"}
        before = self.read(state, formset, qid)
        buf = bytearray(state[key])
        buf[item["offset"]:item["offset"] + width] = number.to_bytes(width, "little")
        state[key] = bytes(buf)
        return {**out, "accepted": True, "variable": key, "offset": item["offset"],
                "width": width, "before": before, "after": self.read(state, formset, qid)}


def component_hint(title: str) -> dict:
    designators = sorted({d for keys, parts in COMPONENT_HINTS for d in parts
                          if any(k in title for k in keys)})
    return {"designators": designators, "basis": "menu title keyword", "verified": False}
