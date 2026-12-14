"""Board map: the BC-250's chips and the buses between them.

Devices come from the VIRT-008 peripheral map. A link is drawn only when the
GenCAD peripheral-path study or the firmware registry records it, and each
link checks that its supporting record is still present. Links no record
traces (APU to FCH, APU to the ISL95712 over SVI2) are left out.
"""

import json
import sys

from projections import request, result

PERIPHERAL_MAP = "research/virt/peripheral-map.json"
PATHS = "research/board/peripheral-paths.json"
REGISTRY = "research/firmware/registry.json"

# Board areas, drawn as boundaries.
GROUPS = {
    "compute": ("Compute and memory", ["robin-apu", "gddr6"]),
    "hub": ("I/O hub, storage and EC", ["bolton-fch", "bios-flash", "cbtl04083b", "rtl8111h", "nct6686d", "sio-flash"]),
    "power": ("Power delivery", ["isl69247", "isl99360", "isl95712"]),
}

# Board connectors, drawn without a boundary so links reach them cleanly.
CONNECTORS = ["m2-slot", "usb-3", "lan-port", "j4003", "i2c-header1", "tpms1"]

# Ports that the peripheral-path study traces but the peripheral map does not list.
PORTS = {
    "m2-slot": ("connector", "M.2 NVMe slot", "M2_1"),
    "usb-3": ("connector", "USB 3 ports", "USB_3_4"),
    "lan-port": ("connector", "Ethernet jack", "LAN1"),
}


def load(path):
    with open(f"{request.root}/{path}", encoding="utf-8") as handle:
        return json.load(handle)


def fail(message):
    print(f"board-map: {message}", file=sys.stderr)
    sys.exit(1)


def path_endpoints(paths, *keys):
    """Designators at either end of the traced net segments under paths[keys...]."""
    node = paths
    for key in keys:
        node = node[key]
    found = set()
    for item in node:
        for segment in item.get("segments", [item]):
            found.update(endpoint.split(":")[0] for endpoint in segment["endpoints"])
    return found


def main():
    if not request.subject_exists(PERIPHERAL_MAP):
        result(entities=[], relationships=[])
        return
    pmap = load(PERIPHERAL_MAP)
    paths = load(PATHS)
    registry = load(REGISTRY)
    devices = {d["id"]: d for d in pmap["devices"]}
    edges = {e["id"]: e for e in registry["dependency_edges"]}

    entities = {}
    members_by_group = dict(GROUPS)
    members_by_group[None] = (None, CONNECTORS)
    for group_id, (label, members) in members_by_group.items():
        if group_id is not None:
            entities[f"area:{group_id}"] = {"kind": "module", "label": label}
        for member in members:
            if member in PORTS:
                kind, name, designator = PORTS[member]
                entities[member] = {
                    "kind": kind,
                    "label": f"{name} · {designator}",
                    "data": {"subtitle": designator},
                    "evidence": [{"kind": "file", "source": PATHS}],
                }
                continue
            device = devices.get(member)
            if device is None:
                fail(f"{member} is no longer in {PERIPHERAL_MAP}")
            entities[member] = {
                "kind": device["class"].replace("_", " "),
                "label": f"{device['name']} · {device['designators'][0]}",
                "data": {
                    "subtitle": ", ".join(device["designators"]),
                    "emulation": device["virtual_substitute"]["status"],
                },
                "evidence": [{"kind": "file", "source": PERIPHERAL_MAP}],
            }

    relationships = {}
    for group_id, (_, members) in GROUPS.items():
        for member in members:
            relationships[f"contains:{group_id}->{member}"] = {
                "kind": "contains", "from": f"area:{group_id}", "to": member,
            }

    def link(kind, source, target, confidence, evidence, note):
        relationships[f"{kind}:{source}->{target}"] = {
            "kind": kind,
            "from": source,
            "to": target,
            "data": {"basis": note, "confidence": confidence},
            "evidence": [{"kind": "file", "source": evidence}],
        }

    def require_edge(edge_id):
        if edge_id not in edges:
            fail(f"registry edge {edge_id} is missing from {REGISTRY}")

    def require_path(designators, *keys):
        found = path_endpoints(paths, *keys)
        if not set(designators) <= found:
            fail(f"{'/'.join(keys)} no longer joins {designators} in {PATHS}")

    require_edge("fch-flash")
    link("spi", "bolton-fch", "bios-flash", "cad", REGISTRY, "Shared SPI clock, data and select nets (GenCAD)")
    require_path(["SU1", "U30"], "ethernet", "gpp2")
    link("pcie", "bolton-fch", "rtl8111h", "cad", PATHS, "FCH GPP lane 2 through GC22-GC25 (GenCAD)")
    require_path(["U30", "LAN1"], "ethernet", "phy_connector")
    link("mdi", "rtl8111h", "lan-port", "cad", PATHS, "Four MDI pairs to LAN1 (GenCAD)")
    require_path(["SU1", "M2U2"], "mux", "routes", "c_to_fch")
    link("pcie", "bolton-fch", "cbtl04083b", "cad", PATHS, "FCH GPP lanes 0-1 into the mux C side (GenCAD)")
    require_path(["M2U2", "M2_1"], "mux", "routes", "common_to_socket")
    link("pcie", "cbtl04083b", "m2-slot", "cad", PATHS, "Mux A side to the M-key slot (GenCAD)")
    require_edge("usb-superspeed")
    link("usb", "bolton-fch", "usb-3", "cad", REGISTRY, "SuperSpeed pairs between FCH and USB_3_4 (GenCAD)")
    require_edge("sio-flash")
    link("spi", "nct6686d", "sio-flash", "cad", REGISTRY, "EC program fetch over SIO_SPI through ORN3 (GenCAD)")
    require_edge("sio-fans")
    link("fan", "nct6686d", "j4003", "source", REGISTRY, "Fan PWM and tach nets; channel mapping unverified")
    for stage in ("PUA11", "PUA12", "PUA21", "PUA22", "PUA23", "PUA24"):
        require_edge(stage)
    link("pwm", "isl69247", "isl99360", "cad", REGISTRY, "Core and GFX PWM nets to the power stages (GenCAD)")
    link("memory", "robin-apu", "gddr6", "cad", PERIPHERAL_MAP, "Per-device reset and clock nets toward U25 (GenCAD)")
    link("smbus", "robin-apu", "i2c-header1", "cad", PERIPHERAL_MAP, "SMB0_CL_ISO / SMB0_DA_ISO on both (GenCAD)")
    link("lpc", "bolton-fch", "nct6686d", "project", PERIPHERAL_MAP,
         "BIOS sets the FCH LPC decode, then configures the EC at 0x2E (VIRT-011)")
    link("lpc", "bolton-fch", "tpms1", "source", PERIPHERAL_MAP, "LPC/TPM debug header per community reference")

    result(entities=entities, relationships=relationships, schema="architecture/v0")


main()
