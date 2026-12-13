"""DRC-style checks for the routed board.

Verifies that
  * every net's pads are electrically connected by tracks and vias,
  * copper of different nets keeps the 0.2 mm clearance on each layer,
  * copper keeps 0.3 mm from the board edge and 0.2 mm from NPTH drills.

Usage: python tools/check_routes.py [board.kicad_pcb]
"""

import math
import os
import sys
from collections import defaultdict

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_sexp as ks
import route_board as rb

CLEARANCE = 0.2
EDGE_CLEAR = 0.3
HOLE_CLEAR = 0.2
EPS = 1e-6
LAYERS = {0: 'F.Cu', 1: 'B.Cu'}


def _pad_poly(pad):
    x1, y1, x2, y2 = pad.aabb()
    return box(x1, y1, x2, y2)


def load_board(path):
    tree = ks.parse(open(path, encoding='utf-8').read())
    _, pads = rb.load_pads(path)
    net_names = {}
    for node in tree:
        if isinstance(node, list) and node and node[0] == 'net' and len(node) >= 3:
            net_names[int(node[1])] = str(node[2])

    def net_name(node):
        net = ks.child(node, 'net')
        if net is None:
            return None
        return str(net[2]) if len(net) >= 3 else str(net[1])

    segs, vias, zones = [], [], []
    for node in tree:
        if not (isinstance(node, list) and node):
            continue
        if node[0] == 'segment':
            a = ks.child(node, 'start')
            b = ks.child(node, 'end')
            lay = ks.child(node, 'layer')
            w = ks.child(node, 'width')
            segs.append(dict(net=net_name(node), layer=lay[1], width=float(w[1]),
                             a=(float(a[1]), float(a[2])),
                             b=(float(b[1]), float(b[2]))))
        elif node[0] == 'via':
            at = ks.child(node, 'at')
            size = ks.child(node, 'size')
            drill = ks.child(node, 'drill')
            vias.append(dict(net=net_name(node), x=float(at[1]), y=float(at[2]),
                             size=float(size[1]), drill=float(drill[1])))
        elif node[0] == 'zone':
            name = net_name(node)
            lay = ks.child(node, 'layer')
            # Use the outline, not filled_polygon: KiCad's fills contain
            # zero-width slits and are invalid to shapely as plain polygons.
            # Zone clearances are covered by kicad-cli DRC.
            out = ks.child(node, 'polygon')
            pts = ks.child(out, 'pts') if out else None
            if pts is not None and lay is not None:
                coords = [(float(p[1]), float(p[2])) for p in pts[1:]
                          if isinstance(p, list) and p and p[0] == 'xy']
                if len(coords) >= 3:
                    zones.append(dict(net=name, layer=lay[1],
                                      geom=Polygon(coords)))
    return tree, pads, segs, vias, zones


def net_items(pads, segs, vias, zones):
    """Copper geometry per (net, layer)."""
    per = defaultdict(list)
    for p in pads:
        if p.npth or not p.layers:
            continue
        key = p.net if p.net else f'NC:{p.ref}.{p.num}'
        for layer in p.layers:
            per[(key, layer)].append(('pad', f'{p.ref}.{p.num}', _pad_poly(p)))
    for s in segs:
        layer = 0 if s['layer'] == 'F.Cu' else 1
        geom = LineString([s['a'], s['b']]).buffer(
            s['width'] / 2, quad_segs=8, cap_style='round')
        per[(s['net'], layer)].append(('track', s['net'], geom))
    for v in vias:
        geom = Point(v['x'], v['y']).buffer(v['size'] / 2, quad_segs=12)
        for layer in (0, 1):
            per[(v['net'], layer)].append(('via', v['net'], geom))
    # Zones are intentionally excluded here: the fill is not a plain polygon
    # and its clearances are verified by kicad-cli DRC.
    return per


def check_connectivity(pads, segs, vias, zones):
    problems = []
    nets = defaultdict(list)
    for p in pads:
        if p.net:
            nets[p.net].append(p)
    for net, plist in sorted(nets.items()):
        geoms = []
        for p in plist:
            geoms.append(_pad_poly(p))
        for s in segs:
            if s['net'] == net:
                geoms.append(LineString([s['a'], s['b']]).buffer(
                    s['width'] / 2, quad_segs=8, cap_style='round'))
        for v in vias:
            if v['net'] == net:
                geoms.append(Point(v['x'], v['y']).buffer(v['size'] / 2, quad_segs=12))
        for z in zones:
            if z['net'] == net:
                geoms.append(z['geom'])
        if not geoms:
            problems.append(f'{net}: no copper')
            continue
        u = unary_union(geoms)
        comps = list(u.geoms) if hasattr(u, 'geoms') else [u]
        comps = [c for c in comps if c.area > 1e-9]
        if not comps:
            problems.append(f'{net}: no copper')
            continue
        pad_pts = [Point(p.x, p.y) for p in plist]
        main = None
        for c in comps:
            if c.covers(pad_pts[0]):
                main = c
                break
        if main is None:
            problems.append(f'{net}: first pad is not on any copper')
            continue
        for p, pt in zip(plist, pad_pts):
            if not main.covers(pt):
                problems.append(f'{net}: pad {p.ref}.{p.num} not connected')
        floating = [c for c in comps if c is not main and c.area > 0.05]
        if floating:
            problems.append(f'{net}: {len(floating)} floating copper island(s), '
                            f'{sum(c.area for c in floating):.2f} mm^2')
    return problems


def check_clearance(pads, segs, vias, zones):
    problems = []
    per = net_items(pads, segs, vias, zones)
    for layer in (0, 1):
        items = []
        for (net, lay), geoms in per.items():
            if lay != layer:
                continue
            for kind, name, geom in geoms:
                items.append((net, kind, name, geom))
        if len(items) < 2:
            continue
        tree = STRtree([g for _, _, _, g in items])
        for idx, (net, kind, name, geom) in enumerate(items):
            hits = tree.query(geom, predicate='dwithin',
                              distance=CLEARANCE - EPS)
            for j in hits:
                if j <= idx:
                    continue
                onet, okind, oname, ogeom = items[j]
                if onet == net:
                    continue
                d = geom.distance(ogeom)
                if d < CLEARANCE - EPS:
                    problems.append(
                        f'{LAYERS[layer]}: {net} {kind} {name} <-> '
                        f'{onet} {okind} {oname}: {d:.4f} mm')
    return problems


def check_edge_and_holes(pads, segs, vias, zones):
    problems = []
    board = (box(0, 0, rb.BOARD_W, rb.BOARD_H)
             .buffer(-3.0, join_style=1).buffer(3.0, join_style=1))
    inner = board.buffer(-EDGE_CLEAR + 1e-6, join_style=1)
    copper = []
    for p in pads:
        if p.layers and not p.npth:
            copper.append((f'{p.ref}.{p.num}', _pad_poly(p)))
    for s in segs:
        copper.append((s['net'], LineString([s['a'], s['b']]).buffer(
            s['width'] / 2, quad_segs=8, cap_style='round')))
    for v in vias:
        copper.append((v['net'], Point(v['x'], v['y']).buffer(
            v['size'] / 2, quad_segs=12)))
    # Zone outlines are omitted here: their clearances/edge distances are
    # checked by kicad-cli DRC, and the outline ignores NPTH holes.

    for name, geom in copper:
        if not inner.covers(geom):
            problems.append(f'{name}: closer than {EDGE_CLEAR} mm to board edge')

    holes = [p for p in pads if p.npth]
    for p in holes:
        r = max(p.w, p.h) / 2
        hole = Point(p.x, p.y).buffer(r, quad_segs=24)
        for name, geom in copper:
            d = geom.distance(hole)
            if d < HOLE_CLEAR - EPS:
                problems.append(f'{name}: {d:.4f} mm from NPTH {p.ref}.{p.num}')
    return problems


def main(argv):
    path = argv[0] if argv else rb.DEFAULT_PCB
    _, pads, segs, vias, zones = load_board(path)
    nets = {p.net for p in pads if p.net}
    lengths = defaultdict(float)
    via_count = defaultdict(int)
    for s in segs:
        lengths[s['net']] += math.dist(s['a'], s['b'])
    for v in vias:
        via_count[v['net']] += 1
    print(f'{len(pads)} pads, {len(nets)} nets, '
          f'{len(segs)} tracks, {len(vias)} vias')
    for net in sorted(nets):
        print(f'  {net:12s} {lengths[net]:7.2f} mm  vias {via_count[net]}')

    problems = []
    problems += check_connectivity(pads, segs, vias, zones)
    problems += check_clearance(pads, segs, vias, zones)
    problems += check_edge_and_holes(pads, segs, vias, zones)
    if problems:
        print(f'\n{len(problems)} PROBLEM(S):')
        for p in problems:
            print(' -', p)
        return 1
    print('\nall route checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
