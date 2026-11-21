"""Read-only GenCAD inventory; no electrical safety/connectivity inference."""
import argparse
import hashlib
import json
from pathlib import Path


def analyze(path):
    raw = Path(path).read_bytes()
    lines = raw.decode("utf-8", errors="replace").splitlines()
    section, active = None, None
    sections, components, shapes, devices, board, issues = [], {}, {}, {}, [], []
    signal_count = node_count = 0
    for n, original in enumerate(lines, 1):
        line = original.strip()
        if not line or line.startswith("#"):
            continue
        if line == "$END":
            sections.append("END")
            section = active = None
            continue
        if line.startswith("$END"):
            expected = line[4:]
            if expected != section:
                issues.append(f"line {n}: close {expected} does not match {section}")
            section = active = None
            continue
        if line.startswith("$"):
            if section:
                issues.append(f"line {n}: unclosed {section}")
            section, active = line[1:], None
            sections.append(section)
            continue
        words = line.split()
        cmd = words[0]
        if section == "BOARD" and cmd in ("LINE", "ARC", "CIRCLE"):
            board.append(words)
        elif section == "SHAPES":
            if cmd == "SHAPE":
                active = words[1]
                shapes[active] = {}
            elif cmd == "PIN" and active and len(words) >= 6:
                shapes[active][words[1]] = {
                    "padstack": words[2], "x": words[3],
                    "y": words[4], "layer": words[5]}
        elif section == "COMPONENTS":
            if cmd == "COMPONENT":
                active = words[1]
                components[active] = {}
            elif active and cmd in ("PLACE", "LAYER", "ROTATION", "SHAPE", "DEVICE"):
                components[active][cmd.lower()] = words[1:]
        elif section == "DEVICES":
            if cmd == "DEVICE":
                active = words[1]
                devices[active] = None
            elif cmd == "PART" and active:
                devices[active] = line[5:]
        elif section == "SIGNALS":
            if cmd == "SIGNAL":
                signal_count += 1
            elif cmd == "NODE":
                node_count += 1
    if section:
        issues.append(f"EOF inside ${section}; export incomplete")
    if "SIGNALS" not in sections:
        issues.append("Missing $SIGNALS: cannot trace electrical nets")
    if "END" not in sections:
        issues.append("Missing $END end-of-file marker")
    if lines and not lines[-1].startswith("$"):
        issues.append("File ends without GenCAD section marker")
    shape_errors = [f"{name}: missing shape {c.get('shape', [None])[0]}"
                    for name, c in components.items()
                    if c.get("shape", [None])[0] not in shapes]
    highlights = []
    for name in ("J1000", "J2000", "J2001", "J4003", "J4004",
                 "CPU_FAN1", "I2C_HEADER1", "AUTO_PWRON1", "CLRCMOS1",
                 "TPMS1", "J2", "BIOS_A1", "UIO1", "SIO1_R"):
        c = components.get(name)
        if not c:
            continue
        shape = c.get("shape", [None])[0]
        highlights.append({
            "component": name, "layer": c.get("layer", [None])[0],
            "shape": shape, "pads_in_shape": len(shapes.get(shape, {})),
            "part": devices.get(c.get("device", [None])[0])})
    return {
        "source_filename": Path(path).name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw), "lines": len(lines),
        "sections": sections,
        "counts": {
            "components": len(components), "shapes": len(shapes),
            "pins": sum(map(len, shapes.values())),
            "device_entries": len(devices),
            "signals": signal_count, "nodes": node_count},
        "complete": not issues, "issues": issues,
        "shape_errors": shape_errors[:25], "highlights": highlights,
        "notes": [
            "Placement and footprints do not prove net connectivity.",
            "Shape pads may include mechanical pads, not just connector pins.",
            "DEVICES is truncated; missing parts do not prove missing hardware.",
            "No wiring or power-sequencing safety conclusion follows."]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input")
    cli.add_argument("--output", type=Path)
    cli.add_argument("--strict", action="store_true")
    args = cli.parse_args()
    result = analyze(args.input)
    data = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(data)
    else:
        print(data, end="")
    if args.strict and not result["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
