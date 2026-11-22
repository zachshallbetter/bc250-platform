"""VIRT-008 virtual peripheral map checks and the source-only Super I/O fixture.

Two parts, both offline and metadata-only:

* ``check_map`` applies the rules a JSON schema cannot express to
  research/virt/peripheral-map.json: every edge, conflict and fixture points at
  something that exists; conflicts and the variant records they cite stay
  unresolved; GenCAD-derived edges stay label membership; all five dependency
  kinds are present.
* ``SourceOnlySio`` runs a source-only peripheral fixture
  (schemas/peripheral-fixture.schema.json). It implements the Super I/O
  configuration protocol and the EC page/index/data window exactly as cited, and
  answers a read only with a declared value or a value written earlier in the
  same run. Anything else raises ``UnmodeledAccess``: the fixture never invents a
  register value, and it refuses to load if labelled calibrated or physical.

Nothing here executes firmware, touches hardware or fetches anything.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EDGE_KINDS = ("acpi_generation", "reset", "interrupt", "bus", "power")
REQUIRED_CONFLICTS = {"CONNECTOR-J2001-004": "J2001", "FLASH-SIO-001": "SIO flash",
                      "CONNECTOR-I2C-001": "I2C orientation", "REGULATOR-PUIO1-ROLE": "PUIO1 role"}
LABEL_ONLY_RELATIONS = ("member_of_net", "connected_via_resistor_array")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _refs(doc):
    for d in doc["devices"]:
        for key in ("expected_id", "software_interfaces", "firmware_config"):
            for c in d[key]:
                yield from c["sources"]
        yield from d["virtual_substitute"]["sources"]
    for n in doc["auxiliary_nodes"]:
        yield from n["sources"]
    for e in doc["edges"]:
        yield from e["sources"]
    for u in doc["unknown_edges"]:
        yield from u["sources"]
    for c in doc["conflicts"]:
        for cl in c["claims"]:
            yield from cl["sources"]


def check_map(doc, variants=None, root=ROOT):
    """Problems the schema cannot catch; an empty list means the map is consistent."""
    problems = []
    devices = {d["id"]: d for d in doc["devices"]}
    nodes = set(devices) | {n["id"] for n in doc["auxiliary_nodes"]}
    edges = {e["id"]: e for e in doc["edges"]}
    conflicts = {c["id"]: c for c in doc["conflicts"]}
    for kind, items in (("device", doc["devices"]), ("node", doc["auxiliary_nodes"]),
                        ("edge", doc["edges"]), ("conflict", doc["conflicts"])):
        ids = [i["id"] for i in items]
        problems += [f"duplicate {kind} id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    problems += [f"unknown source {r['source']}" for r in _refs(doc) if r["source"] not in doc["sources"]]
    for e in doc["edges"]:
        for end in ("from", "to"):
            if e[end] not in nodes:
                problems.append(f"edge {e['id']} {end} {e[end]} is not a node")
        if e["basis"] == "cad_source_claim" and (e["direction"] != "unknown" or e["relation"] not in LABEL_ONLY_RELATIONS):
            problems.append(f"edge {e['id']} turns a GenCAD label into behavior")
        problems += [f"edge {e['id']} cites unknown conflict {c}" for c in e["conflicts"] if c not in conflicts]
    problems += [f"no {k} edge" for k in EDGE_KINDS if not any(e["kind"] == k for e in doc["edges"])]
    for u in doc["unknown_edges"]:
        problems += [f"unknown edge {u['id']} names missing node {n}" for n in u["nodes"] if n not in nodes]
    for d in doc["devices"]:
        problems += [f"device {d['id']} cites unknown conflict {c}" for c in d["conflicts"] if c not in conflicts]
        fixture = d["virtual_substitute"]["project_fixture"]
        if fixture is not None and not (root / fixture).is_file():
            problems.append(f"device {d['id']} fixture {fixture} is missing")
    for c in doc["conflicts"]:
        if c["state"] != "unresolved":
            problems.append(f"conflict {c['id']} is resolved")
        for dev in c["affects_devices"]:
            if dev not in devices:
                problems.append(f"conflict {c['id']} affects missing device {dev}")
            elif c["id"] not in devices[dev]["conflicts"]:
                problems.append(f"device {dev} does not carry conflict {c['id']}")
        for eid in c["affects_edges"]:
            if eid not in edges:
                problems.append(f"conflict {c['id']} affects missing edge {eid}")
            elif c["id"] not in edges[eid]["conflicts"]:
                problems.append(f"edge {eid} does not carry conflict {c['id']}")
    cited = {c["variant_record"] for c in doc["conflicts"]}
    problems += [f"missing conflict record for {name} ({rid})" for rid, name in REQUIRED_CONFLICTS.items()
                 if rid not in cited]
    if variants is not None:
        states = {r["id"]: r["state"] for r in variants["records"]}
        for rid in cited | set(doc["related_open_records"]):
            if rid not in states:
                problems.append(f"variant record {rid} does not exist")
            elif states[rid] != "unresolved":
                problems.append(f"variant record {rid} is {states[rid]}, not unresolved")
    for f in doc["fixtures"]:
        path = root / f["path"]
        if not path.is_file():
            problems.append(f"fixture {f['id']} missing at {f['path']}")
            continue
        fx = load(path)
        if fx.get("provenance") != "source_only" or fx.get("calibration") != "none" or fx.get("physical_observation"):
            problems.append(f"fixture {f['id']} is not labelled source-only, uncalibrated and non-physical")
        if f["device"] not in devices:
            problems.append(f"fixture {f['id']} names missing device {f['device']}")
    return problems


class UnmodeledAccess(Exception):
    """An access the fixture's sources do not define."""


class SourceOnlySio:
    """Super I/O configuration protocol and EC window from a source-only fixture.

    Every read result is returned with its provenance: ``written_this_run`` or the
    declared register's evidence level. ``trace`` keeps each access in order.
    """

    def __init__(self, fixture):
        if fixture.get("provenance") != "source_only" or fixture.get("calibration") != "none" \
                or fixture.get("physical_observation") is not False:
            raise ValueError("fixture must be source_only, uncalibrated and non-physical")
        self.fixture = fixture
        cfg, ec = fixture["config_interface"], fixture["ec_window"]
        self.index_port, self.data_port = cfg["index_port"], cfg["data_port"]
        self.enter, self.exit = list(cfg["enter_sequence"]), cfg["exit_value"]
        self.ldn_index, self.global_below = cfg["ldn_index"], cfg["global_registers_below"]
        self.ec = ec
        self.declared = {(r["scope"], r["register"]): r for r in fixture["declared_registers"]}
        self.label = fixture["label"]
        self.unlocked, self.progress, self.index, self.ldn = False, 0, None, None
        self.config, self.ec_regs = {}, {}
        self.page = self.ec_index = None
        self.trace = []

    # ---------------------------------------------------------------- config space
    def _key(self, register):
        return ("global", register) if register < self.global_below else (self.ldn, register)

    def ec_base(self):
        """EC window base once LDN 0x0B's base and activation were written this run, else None."""
        ldn = self.ec["ldn"]
        hi, lo = self.config.get((ldn, self.ec["base_high_register"])), self.config.get((ldn, self.ec["base_low_register"]))
        active = self.config.get((ldn, self.ec["activate_register"]))
        if hi is None or lo is None or not active or not active & 1:
            return None
        return hi << 8 | lo

    def _ec_port(self, port):
        base = self.ec_base()
        if base is None:
            return None
        return {base + self.ec["page_offset"]: "page", base + self.ec["index_offset"]: "index",
                base + self.ec["data_offset"]: "data"}.get(port)

    def io_write(self, port, value):
        if not 0 <= value <= 0xFF:
            raise ValueError("byte value expected")
        self.trace.append(("out", port, value))
        if port == self.index_port:
            if not self.unlocked:
                if value == self.enter[self.progress]:
                    self.progress += 1
                    if self.progress == len(self.enter):
                        self.unlocked, self.progress = True, 0
                    return
                raise UnmodeledAccess(f"index write {value:#04x} while locked")
            if value == self.exit:
                self.unlocked, self.index = False, None
                return
            self.index = value
            return
        if port == self.data_port:
            if not self.unlocked or self.index is None:
                raise UnmodeledAccess("data write without an unlocked index")
            if self.index == self.ldn_index:
                self.ldn = value
            else:
                self.config[self._key(self.index)] = value
            return
        which = self._ec_port(port)
        if which == "page":
            if value == self.ec["frame_value"]:
                self.page = self.ec_index = None
            else:
                self.page = value
            return
        if which == "index":
            self.ec_index = value
            return
        if which == "data":
            if self.page is None or self.ec_index is None:
                raise UnmodeledAccess("EC data write without page and index")
            self.ec_regs[(self.page, self.ec_index)] = value
            return
        raise UnmodeledAccess(f"port {port:#06x} is not defined by the fixture")

    def io_read(self, port):
        """(value, provenance) for a defined read; raises UnmodeledAccess otherwise."""
        if port == self.data_port:
            if not self.unlocked or self.index is None:
                raise UnmodeledAccess("data read without an unlocked index")
            key = ("global", self.index) if self.index == self.ldn_index else self._key(self.index)
            if self.index == self.ldn_index and self.ldn is not None:
                return self._read(port, self.ldn, "written_this_run")
            if key in self.config:
                return self._read(port, self.config[key], "written_this_run")
            if key in self.declared:
                reg = self.declared[key]
                return self._read(port, reg["value"], reg["evidence_level"])
            raise UnmodeledAccess(f"register {key} has no declared or written value")
        if self._ec_port(port) == "data":
            key = (self.page, self.ec_index)
            if key in self.ec_regs:
                return self._read(port, self.ec_regs[key], "written_this_run")
            raise UnmodeledAccess(f"EC register {key} has no written value; contents after reset are unknown")
        raise UnmodeledAccess(f"read of port {port:#06x} is not defined by the fixture")

    def _read(self, port, value, provenance):
        self.trace.append(("in", port, value))
        return value, provenance

    # ---------------------------------------------------------------- helpers
    def config_write(self, register, value, ldn=None):
        """One register write framed as the BIOS does: enter, [select LDN], write, exit."""
        for key in self.enter:
            self.io_write(self.index_port, key)
        if ldn is not None:
            self.io_write(self.index_port, self.ldn_index)
            self.io_write(self.data_port, ldn)
        self.io_write(self.index_port, register)
        self.io_write(self.data_port, value)
        self.io_write(self.index_port, self.exit)

    def ec_write(self, page, index, value):
        """EC page/index/data write framed by the frame value, as the BIOS helpers do."""
        base = self.ec_base()
        if base is None:
            raise UnmodeledAccess("EC window not programmed this run")
        frame = self.ec["frame_value"]
        self.io_write(base + self.ec["page_offset"], frame)
        self.io_write(base + self.ec["page_offset"], page)
        self.io_write(base + self.ec["index_offset"], index)
        self.io_write(base + self.ec["data_offset"], value)
        self.io_write(base + self.ec["page_offset"], frame)

    def ec_read(self, page, index):
        base = self.ec_base()
        if base is None:
            raise UnmodeledAccess("EC window not programmed this run")
        frame = self.ec["frame_value"]
        self.io_write(base + self.ec["page_offset"], frame)
        self.io_write(base + self.ec["page_offset"], page)
        self.io_write(base + self.ec["index_offset"], index)
        try:
            return self.io_read(base + self.ec["data_offset"])
        finally:
            self.io_write(base + self.ec["page_offset"], frame)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Check the VIRT-008 peripheral map.")
    ap.add_argument("map", nargs="?", default=str(ROOT / "research/virt/peripheral-map.json"))
    args = ap.parse_args(argv)
    problems = check_map(load(args.map), load(ROOT / "research/chips/VARIANTS.json"))
    for p in problems:
        print(p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
