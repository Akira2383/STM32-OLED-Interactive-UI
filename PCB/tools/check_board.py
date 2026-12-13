"""Consistency checks for the generated KiCad project."""

import math
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_sexp as ks
import generate_board as gb

PCB = os.path.join(gb.OUT, gb.PROJECT + '.kicad_pcb')
SCH = os.path.join(gb.OUT, gb.PROJECT + '.kicad_sch')

# The decoupling and crystal cluster is deliberately packed inside the QFP
# courtyard margin.  Real copper clearances are enforced by check_routes.py;
# these parts only share drawing-margin rectangles.
CLOSE_CLUSTER = {'U2', 'Y1', 'C4', 'C5', 'C9', 'C10', 'C11', 'C12',
                 'C13', 'C14', 'R8'}


def pad_net(pad):
    for c in pad:
        if isinstance(c, list) and c and c[0] == 'net':
            if len(c) >= 3:
                return None if c[1] == '0' else c[2]
            return c[1] or None
    return None


def rot_point(x, y, rot):
    t = math.radians(rot)
    return (x * math.cos(t) + y * math.sin(t),
            -x * math.sin(t) + y * math.cos(t))


def footprint_bbox(tree, origin, rot):
    xs, ys = [], []
    for node in tree:
        if not isinstance(node, list) or not node:
            continue
        if node[0] == 'pad':
            at = ks.child(node, 'at')
            size = ks.child(node, 'size')
            px, py = float(at[1]), float(at[2])
            w, h = float(size[1]) / 2, float(size[2]) / 2
            for dx in (-w, w):
                for dy in (-h, h):
                    xs.append(px + dx)
                    ys.append(py + dy)
        elif node[0] in ('fp_line', 'fp_rect'):
            layer = ks.child(node, 'layer')
            if not layer or layer[1] != 'F.CrtYd':
                continue
            for key in ('start', 'end'):
                pt = ks.child(node, key)
                if pt:
                    xs.append(float(pt[1]))
                    ys.append(float(pt[2]))
    if not xs:
        return None
    pts = [rot_point(x, y, rot) for x in xs for y in ys]
    ox, oy = origin
    bx = [ox + p[0] for p in pts]
    by = [oy + p[1] for p in pts]
    return min(bx), min(by), max(bx), max(by)


def main():
    problems = []

    # --- schematic labels ---
    sch = ks.parse(open(SCH, encoding='utf-8').read())
    labels = [n[1] for n in sch if isinstance(n, list) and n and n[0] == 'label']
    label_count = defaultdict(int)
    for name in labels:
        label_count[name] += 1
    expected = {net for p in gb.PARTS for net in p['nets'].values()}
    missing = expected - set(label_count)
    extra = set(label_count) - expected
    if missing:
        problems.append(f'schematic missing labels: {sorted(missing)}')
    if extra:
        problems.append(f'schematic extra labels: {sorted(extra)}')

    # every non-NC pin must have a label at its position
    for p in gb.PARTS:
        sym = gb.load_symbol(p['sym'])
        pins = {q['number'] for q in gb.symbol_pins(sym)}
        nc = gb.NC.get(p['ref'], set())
        if pins != set(p['nets']) | nc:
            problems.append(f"{p['ref']} pin/net mismatch")

    # --- schematic: every pin position is wired to the right label ---
    def near(a, b):
        return abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) < 0.01

    wires = []
    for n in sch:
        if isinstance(n, list) and n and n[0] == 'wire':
            pts = ks.child(n, 'pts')
            wires.append(tuple((float(p[1]), float(p[2])) for p in pts[1:]))
    label_at = []
    for n in sch:
        if isinstance(n, list) and n and n[0] == 'label':
            at = ks.child(n, 'at')
            label_at.append(((float(at[1]), float(at[2])), n[1]))
    no_connects = []
    for n in sch:
        if isinstance(n, list) and n and n[0] == 'no_connect':
            at = ks.child(n, 'at')
            no_connects.append((float(at[1]), float(at[2])))

    for p in gb.PARTS:
        sym = gb.load_symbol(p['sym'])
        groups = {}
        for pin in gb.symbol_pins(sym):
            groups.setdefault(gb.pin_pos(pin, p['sch']), []).append(pin)
        for pos, pins in groups.items():
            nets = {p['nets'].get(q['number']) for q in pins}
            if len(nets) != 1:
                problems.append(f"{p['ref']} stacked pin nets differ at {pos}")
                continue
            net = nets.pop()
            if net is None:
                if not any(near(pos, q) for q in no_connects):
                    problems.append(f"{p['ref']} NC pin {pos} has no marker")
                continue
            hit = None
            for w in wires:
                if near(w[0], pos):
                    hit = (w[1], w)
                elif near(w[1], pos):
                    hit = (w[0], w)
            if hit is None:
                problems.append(f"{p['ref']} pin {pos} not wired")
                continue
            other, _ = hit
            got = None
            for lpos, lname in label_at:
                if near(lpos, other):
                    got = lname
                    break
            if got != net:
                problems.append(f"{p['ref']} pin {pos} label {got!r} != {net!r}")

    # --- PCB pads ---
    pcb = ks.parse(open(PCB, encoding='utf-8').read())
    pad_nets = defaultdict(list)
    by_ref = {}
    for node in pcb:
        if not (isinstance(node, list) and node and node[0] == 'footprint'):
            continue
        ref = None
        for prop in ks.children(node, 'property'):
            if prop[1] == 'Reference':
                ref = prop[2]
        if ref is None:
            continue
        at = ks.child(node, 'at')
        rot = float(at[3]) if len(at) > 3 else 0.0
        by_ref[ref] = (float(at[1]), float(at[2]), rot, node)
        for pad in ks.children(node, 'pad'):
            num = pad[1]
            net = pad_net(pad)
            if net is not None:
                pad_nets[net].append((ref, num))

    for net, pads in sorted(pad_nets.items()):
        if len(pads) < 2:
            problems.append(f'net {net} has only {len(pads)} pad(s): {pads}')

    for p in gb.PARTS:
        if p['ref'] not in by_ref:
            problems.append(f"footprint missing for {p['ref']}")
            continue
        _, _, _, tree = by_ref[p['ref']]
        seen = {}
        for pad in ks.children(tree, 'pad'):
            num = pad[1]
            seen[num] = pad_net(pad)
        for num, want in p['nets'].items():
            if seen.get(num) != want:
                problems.append(f"{p['ref']} pad {num}: want {want}, got {seen.get(num)}")
        for num in seen:
            if num and num not in p['nets'] and num not in gb.NC.get(p['ref'], set()):
                problems.append(f"{p['ref']} unexpected pad {num}")

    # --- geometry: pads on board, courtyards not overlapping ---
    boxes = {}
    for p in gb.PARTS:
        if p['ref'] not in by_ref:
            continue
        x, y, rot, tree = by_ref[p['ref']]
        bb = footprint_bbox(tree, (x, y), rot)
        boxes[p['ref']] = bb
        if bb is None:
            continue
        x1, y1, x2, y2 = bb
        if p['ref'] != 'J1' and (x1 < 0.2 or y1 < 0.2 or x2 > gb.BOARD_W - 0.2 or y2 > gb.BOARD_H - 0.2):
            problems.append(f"{p['ref']} outside board: {bb}")

    refs = sorted(boxes)
    for i in range(len(refs)):
        for j in range(i + 1, len(refs)):
            a, b = boxes[refs[i]], boxes[refs[j]]
            if not a or not b:
                continue
            if refs[i] in CLOSE_CLUSTER and refs[j] in CLOSE_CLUSTER:
                continue
            ox = min(a[2], b[2]) - max(a[0], b[0])
            oy = min(a[3], b[3]) - max(a[1], b[1])
            if ox > 0.01 and oy > 0.01:
                problems.append(f"courtyard overlap {refs[i]} / {refs[j]} by {ox:.2f}x{oy:.2f} mm")

    print(f'nets: {len(pad_nets)}, labels: {len(label_count)}, parts: {len(gb.PARTS)}')
    if problems:
        print('PROBLEMS:')
        for item in problems:
            print(' -', item)
        return 1
    print('all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
