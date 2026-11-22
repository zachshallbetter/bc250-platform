"""Read-only GenCAD inventory and signal-topology verification.

Net membership does NOT establish safe voltage, polarity, rail current, internal
component behavior, power sequencing, PCB revision match or safe programming.
NC is a label for no-connect pins, not a physical connection between them.
"""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


def analyze(path, selected_components=(), selected_nets=(), max_peers=24, include_graph=False):
    src = Path(path)
    raw = src.read_bytes()
    lines = raw.decode('utf-8', errors='replace').splitlines()
    section = None
    shape = None
    component = None
    signal = None
    sections = []
    closed = []
    components = {}
    shapes = {}
    devices = {}
    board = []
    signals = {}
    pad_count = 0
    errors = []
    header = {}

    for number, original in enumerate(lines, 1):
        line = original.strip()
        if not line or line.startswith('#'):
            continue
        if line == '$END':
            if section is not None:
                errors.append(f'{number}: premature $END inside {section}')
            closed.append('END')
            section = shape = component = signal = None
            continue
        if line.startswith('$END'):
            name = line[4:].upper()
            if section != name:
                errors.append(f'{number}: closing {name}, expected {section}')
            closed.append(name)
            section = shape = component = signal = None
            continue
        if line.startswith('$'):
            if section is not None:
                errors.append(f'{number}: opened {line} inside unclosed {section}')
            section = line[1:].upper()
            sections.append(section)
            shape = component = signal = None
            continue
        words = line.split()
        key = words[0].upper()
        if section == 'HEADER' and key in ('GENCAD', 'REVISION', 'UNITS', 'ORIGIN'):
            header[key] = words[1:]
        elif section == 'BOARD' and key in ('LINE', 'CIRCLE', 'ARC'):
            board.append(words)
        elif section == 'PADS' and key == 'PAD':
            pad_count += 1
        elif section == 'SHAPES':
            if key == 'SHAPE' and len(words) >= 2:
                shape = words[1]
                if shape in shapes:
                    errors.append(f'{number}: duplicate shape {shape}')
                shapes[shape] = {}
            elif key == 'PIN' and shape and len(words) >= 6:
                pin = words[1]
                if pin in shapes[shape]:
                    errors.append(f'{number}: duplicate {shape} pin {pin}')
                shapes[shape][pin] = {'padstack': words[2], 'x': words[3], 'y': words[4], 'layer': words[5]}
        elif section == 'COMPONENTS':
            if key == 'COMPONENT' and len(words) >= 2:
                component = words[1]
                if component in components:
                    errors.append(f'{number}: duplicate component {component}')
                components[component] = {}
            elif component and key in ('PLACE', 'ROTATION', 'LAYER', 'SHAPE', 'DEVICE'):
                components[component][key.lower()] = words[1:]
        elif section == 'DEVICES':
            if key == 'DEVICE' and len(words) >= 2:
                component = words[1]
                devices[component] = None
            elif key == 'PART' and component:
                devices[component] = line[len(words[0]):].strip()
        elif section == 'SIGNALS':
            if key == 'SIGNAL' and len(words) >= 2:
                signal = line[7:].strip().strip('"')
                if signal in signals:
                    errors.append(f'{number}: duplicate signal {signal}')
                signals[signal] = []
            elif key == 'NODE':
                if signal is None or len(words) < 3:
                    errors.append(f'{number}: node outside signal or missing component/pin')
                else:
                    signals[signal].append((words[1], words[2]))

    if section is not None:
        errors.append(f'EOF inside ${section}')
    required = {'HEADER', 'BOARD', 'SHAPES', 'COMPONENTS', 'DEVICES', 'SIGNALS'}
    missing = sorted(required - set(sections))
    if missing:
        errors.append('Missing ' + ', '.join('$' + x for x in missing) + ' sections')
    # GenCAD exports may terminate with $ENDSIGNALS, without an additional $END.
    if sections and (not closed or closed[-1] not in (sections[-1], 'END')):
        errors.append('last opened section lacks closing marker')

    attached = defaultdict(list)
    seen_nodes = {}
    for net, nodes in signals.items():
        for comp, pin in nodes:
            key = (comp, pin)
            attached[comp].append((pin, net))
            if key in seen_nodes:
                errors.append(f'duplicate node membership {comp}.{pin}: {seen_nodes[key]} / {net}')
            seen_nodes[key] = net
            if comp not in components:
                errors.append(f'node references undeclared component {comp} ({net})')
                continue
            sh = components[comp].get('shape', [None])[0]
            if sh not in shapes:
                errors.append(f'component {comp} uses undefined shape {sh}')
            elif pin not in shapes[sh]:
                errors.append(f'node {comp}.{pin} missing from shape {sh} ({net})')
    for comp, meta in components.items():
        sh = meta.get('shape', [None])[0]
        if sh not in shapes:
            errors.append(f'component {comp} has undefined shape {sh}')

    def describe_net(net):
        if net not in signals:
            raise ValueError(f'unknown signal: {net}')
        nodes = signals[net]
        return {
            'name': net, 'nodes': len(nodes),
            'is_no_connect_group': net.upper() == 'NC',
            'node_sample': [{'component': c, 'pin': p} for c, p in nodes[:max_peers]],
            'sample_truncated': len(nodes) > max_peers,
        }

    def describe_component(name):
        if name not in components:
            raise ValueError(f'unknown component: {name}')
        meta = components[name]
        shape_name = meta.get('shape', [None])[0]
        pins = shapes.get(shape_name, {})
        conn = []
        for pin, net in sorted(attached[name], key=lambda item: (len(item[0]), item[0])):
            count = len(signals[net])
            conn.append({'pin': pin, 'signal': net, 'node_count_on_signal': count,
                         'is_no_connect': net.upper() == 'NC',
                         'peer_sample': [] if net.upper() == 'NC' else [
                             {'component': c, 'pin': p}
                             for c, p in signals[net] if (c, p) != (name, pin)
                         ][:max_peers]})
        return {'name': name, 'component': meta, 'shape': shape_name,
                'shape_pin_count': len(pins), 'net_memberships': conn}

    highlights = []
    for name in ('J1000', 'J2000', 'J2001', 'J4003', 'J4004', 'CPU_FAN1',
                 'I2C_HEADER1', 'AUTO_PWRON1', 'CLRCMOS1', 'TPMS1', 'J2',
                 'BIOS_A1', 'UIO1', 'SIO1_R'):
        meta = components.get(name)
        if meta is not None:
            sh = meta.get('shape', [None])[0]
            device = meta.get('device', [None])[0]
            highlights.append({'component': name, 'layer': meta.get('layer', [None])[0],
                               'shape': sh, 'pads_in_shape': len(shapes.get(sh, {})),
                               'part': devices.get(device)})

    counts = {'components': len(components), 'shapes': len(shapes),
              'shape_pins': sum(map(len, shapes.values())),
              'pads': pad_count, 'devices': len(devices),
              'signals': len(signals), 'nodes': sum(map(len, signals.values()))}
    if include_graph and errors:
        raise ValueError('Refusing graph export from invalid or truncated GenCAD source')
    graph = None
    if include_graph:
        graph = {
            'schema_version': '0.1',
            'origin': 'external_source',
            'source_sha256': hashlib.sha256(raw).hexdigest(),
            'physical_electrical_validation': False,
            'components': [
                {
                    'ref': ref,
                    'shape': meta.get('shape', [None])[0],
                    'device_key': meta.get('device', [None])[0],
                    'part_claim': devices.get(meta.get('device', [None])[0]),
                }
                for ref, meta in sorted(components.items())
            ],
            'signals': [
                {
                    'name': name,
                    'is_no_connect_group': name.upper() == 'NC',
                    'nodes': [
                        {'component': comp, 'pin': pin}
                        for comp, pin in nodes
                    ],
                }
                for name, nodes in sorted(signals.items())
            ],
        }

    report = {'source': {'filename': src.name, 'bytes': len(raw), 'lines': len(lines),
                       'sha256': hashlib.sha256(raw).hexdigest()},
            'header': header, 'sections': sections, 'closed_sections': closed,
            'counts': counts, 'complete': not errors, 'issues': errors,
            'large_signal_groups': [{'signal': net, 'nodes': len(nodes)}
                                    for net, nodes in sorted(signals.items(), key=lambda kv: -len(kv[1]))[:12]],
            'highlights': highlights,
            'components': [describe_component(x) for x in selected_components],
            'nets': [describe_net(x) for x in selected_nets],
            'caveats': ['Node membership is not an electrically verified schematic.',
                        'NC is a no-connect group, never an electrically shared net.',
                        'Board revision, voltage, safe wiring and sequencing remain unverified.']}
    if graph is not None:
        report['graph'] = graph
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--component', action='append', default=[])
    parser.add_argument('--net', action='append', default=[])
    parser.add_argument('--output', type=Path)
    parser.add_argument('--strict', action='store_true')
    parser.add_argument('--graph', action='store_true', help='include full source-only graph; refuses malformed inputs')
    args = parser.parse_args(argv)
    try:
        report = analyze(args.input, args.component, args.net, include_graph=args.graph)
    except ValueError as exc:
        parser.error(str(exc))
    content = json.dumps(report, indent=2) + '\n'
    if args.output:
        args.output.write_text(content, encoding='utf-8')
    else:
        print(content, end='')
    if args.strict and not report['complete']:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())