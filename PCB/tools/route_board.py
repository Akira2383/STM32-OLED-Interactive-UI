"""Grid autorouter for the STM32 OLED UI board.

Reads the generated .kicad_pcb, routes every net with A* on a 0.05 mm grid
using both copper layers and through vias, then writes the tracks back.

Usage:
    python tools/route_board.py [-i board.kicad_pcb] [-o out.kicad_pcb]

Routing rules: 0.2 mm signals (0.5 mm for the VBUS_F/+3V3_REG trunk), 0.2 mm
clearance, 0.6/0.3 mm vias, 0.3 mm board-edge margin.  GND is not routed as
tracks: every SMD ground pad gets a short trace to a nearby via and the B.Cu
plane ties them together.  Pads are rectangular obstacles, which is exact for
the 0/90 degree footprints used here, so the clearance guarantee is exact for
straight grid segments.
"""

import heapq
import math
import os
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import distance_transform_edt
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_sexp as ks

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PCB = os.path.join(ROOT, 'kicad', 'STM32_OLED_UI.kicad_pcb')

BOARD_W = 60.0
BOARD_H = 45.0
GRID = 0.05
NX = int(round(BOARD_W / GRID)) + 1
NY = int(round(BOARD_H / GRID)) + 1

CLEARANCE = 0.2
TRACK_W = 0.20
VIA_SIZE = 0.60
VIA_DRILL = 0.3
EDGE_TRACK = 0.4
EDGE_VIA = 0.75

BEND_COST = 0.06
VIA_COST = 1.5
MAX_EXPANSIONS = 4_000_000

SQ2 = math.sqrt(2.0)

DIRS = [(-1, 0), (1, 0), (0, -1), (0, 1),
        (-1, -1), (1, -1), (-1, 1), (1, 1)]
DLEN = [GRID, GRID, GRID, GRID, GRID * SQ2, GRID * SQ2, GRID * SQ2, GRID * SQ2]

# 30 mil power/ground trunk.  Fine-pitch pads (LQFP-48, USB-C) cannot take a
# 0.762 mm track, so those pads get a short 0.2 mm escape stub and the wide
# trunk starts just outside the pin field.
WIDE_W = 0.762
POWER_WIDTH = {
    'VBUS': WIDE_W, 'VBUS_F': WIDE_W, '+3V3_REG': WIDE_W,
    'GND': WIDE_W, '+3V3': WIDE_W, 'VDDA': WIDE_W,
}
NECK_MAX_PAD = 0.70          # pads narrower than this are necked
STITCH_VIA = 0.60
STITCH_DRILL = 0.30
WIDE_EXTRA = 0.03            # raster safety margin for 0.762 mm trunks

ROUTE_ORDER = [
    'XTAL_IN', 'XTAL_OUT',
    'AIN_SENS', 'AIN', 'CC1', 'CC2', 'VBUS_F', '+3V3_REG', 'VBUS', 'VDDA',
    'LED_A', 'NRST',
    'KEY_NEXT', 'KEY_ENTER', 'BOOT0', 'BOOT1',
    'SPARE_PA3', 'SPARE_PA5', 'SPARE_PA6',
    'SWDIO', 'SWCLK', 'OLED_SCL', 'OLED_SDA',
    '+3V3',
]


@dataclass
class Pad:
    ref: str
    num: str
    net: str | None
    x: float
    y: float
    w: float
    h: float
    angle: float
    layers: tuple
    drill: float
    npth: bool

    def aabb(self):
        w, h = self.w, self.h
        if int(round(self.angle)) % 180 == 90:
            w, h = h, w
        return (self.x - w / 2, self.y - h / 2,
                self.x + w / 2, self.y + h / 2)

    def contains(self, x, y):
        x1, y1, x2, y2 = self.aabb()
        return x1 - 1e-9 <= x <= x2 + 1e-9 and y1 - 1e-9 <= y <= y2 + 1e-9


@dataclass
class Seg:
    net: str
    layer: int
    a: tuple
    b: tuple
    width: float


@dataclass
class Via:
    net: str
    x: float
    y: float
    size: float = VIA_SIZE
    drill: float = VIA_DRILL


@dataclass
class NetState:
    name: str
    pads: list = field(default_factory=list)
    segs: list = field(default_factory=list)
    vias: list = field(default_factory=list)
    connected: set = field(default_factory=set)
    path_nodes: set = field(default_factory=set)


def _rot(x, y, deg):
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    return x * c + y * s, -x * s + y * c


def load_pads(path):
    pcb = ks.parse(open(path, encoding='utf-8').read())
    pads = []
    for node in pcb:
        if not (isinstance(node, list) and node and node[0] == 'footprint'):
            continue
        ref = None
        for prop in ks.children(node, 'property'):
            if prop[1] == 'Reference':
                ref = prop[2]
        at = ks.child(node, 'at')
        ox, oy = float(at[1]), float(at[2])
        orot = float(at[3]) if len(at) > 3 else 0.0
        for pad in ks.children(node, 'pad'):
            pat = ks.child(pad, 'at')
            px, py = float(pat[1]), float(pat[2])
            prot = float(pat[3]) if len(pat) > 3 else 0.0
            size = ks.child(pad, 'size')
            w, h = float(size[1]), float(size[2])
            rx, ry = _rot(px, py, orot)
            net = None
            for c in pad:
                if isinstance(c, list) and c[0] == 'net':
                    if len(c) >= 3 and c[1] != '0':
                        net = c[2]
                    elif len(c) == 2:
                        net = c[1]
            layer_node = ks.child(pad, 'layers')
            lnames = [str(x) for x in layer_node[1:]] if layer_node else []
            if 'B.Cu' in lnames or '*.Cu' in lnames:
                layers = (0, 1)
            elif 'F.Cu' in lnames:
                layers = (0,)
            else:
                layers = ()
            drill = 0.0
            dnode = ks.child(pad, 'drill')
            if dnode is not None:
                vals = [v for v in dnode[1:] if not isinstance(v, list)]
                if 'oval' in vals:
                    vals = [v for v in vals if v != 'oval']
                if vals:
                    drill = float(vals[0])
            # Pad angles in the board file are absolute, not relative to the
            # footprint; positions are local and do get rotated above.
            pads.append(Pad(ref, pad[1], net, ox + rx, oy + ry, w, h,
                            prot, layers, drill,
                            pad[2] == 'np_thru_hole'))
    return pcb, pads


def pad_nodes(pad, layer):
    x1, y1, x2, y2 = pad.aabb()
    i0 = int(math.ceil(x1 / GRID - 1e-9))
    i1 = int(math.floor(x2 / GRID + 1e-9))
    j0 = int(math.ceil(y1 / GRID - 1e-9))
    j1 = int(math.floor(y2 / GRID + 1e-9))
    i0 = max(i0, 0); i1 = min(i1, NX - 1)
    j0 = max(j0, 0); j1 = min(j1, NY - 1)
    out = []
    for j in range(j0, j1 + 1):
        for i in range(i0, i1 + 1):
            out.append((i, j))
    return out


class Router:
    def __init__(self, pads, order=ROUTE_ORDER, subset=False):
        self.pads = pads
        self.subset = subset
        self.nets = {}
        for p in pads:
            if p.net:
                self.nets.setdefault(p.net, []).append(p)
        self.order = [n for n in order if n in self.nets and n != 'GND']
        if not self.subset:
            self.order += [n for n in sorted(self.nets)
                           if n not in self.order and n != 'GND']
        self.zone_rects = {0: [], 1: []}
        self.zone_outline = None
        self.states = {n: NetState(n, self.nets[n]) for n in self.nets}
        self.routed = []
        self._static_cache = {}
        self.fanout = self._fanout_corridors()

    def _fanout_corridors(self):
        """Reserve a radial escape lane for every pad of the fine-pitch IC.

        Without this, a routed neighbour can graze a 0.5 mm-pitch pin and
        leave its only legal escape lane (0.05 mm wide) unusable.
        """
        by_ref = {}
        for p in self.pads:
            by_ref.setdefault(p.ref, []).append(p)
        if not by_ref:
            return []
        qfp_ref = max(by_ref, key=lambda r: len(by_ref[r]))
        qfp = [p for p in by_ref[qfp_ref] if p.net]
        if len(qfp) < 16:
            return []
        cx = sum(p.x for p in qfp) / len(qfp)
        cy = sum(p.y for p in qfp) / len(qfp)
        out = []
        for p in qfp:
            dx, dy = p.x - cx, p.y - cy
            if abs(dx) >= abs(dy):
                ox, oy = (1 if dx > 0 else -1), 0
            else:
                ox, oy = 0, (1 if dy > 0 else -1)
            length = 2.2
            vlength = 1.2
            hw, hv = 0.30, 0.45
            xt1 = p.x + min(0, ox * length) - hw
            xt2 = p.x + max(0, ox * length) + hw
            yt1 = p.y + min(0, oy * length) - hw
            yt2 = p.y + max(0, oy * length) + hw
            xv1 = p.x + min(0, ox * vlength) - hv
            xv2 = p.x + max(0, ox * vlength) + hv
            yv1 = p.y + min(0, oy * vlength) - hv
            yv2 = p.y + max(0, oy * vlength) + hv
            out.append(((xt1, yt1, xt2, yt2),
                        (xv1, yv1, xv2, yv2), p.net))
        return out

    # ---------------------------------------------------------- mask helpers
    @staticmethod
    def _rect(mask, x1, y1, x2, y2, layers):
        eps = 1e-6
        i0 = max(0, int(math.ceil((x1 + eps) / GRID)))
        i1 = min(NX - 1, int(math.floor((x2 - eps) / GRID)))
        j0 = max(0, int(math.ceil((y1 + eps) / GRID)))
        j1 = min(NY - 1, int(math.floor((y2 - eps) / GRID)))
        if i0 > i1 or j0 > j1:
            return
        for layer in layers:
            mask[layer, j0:j1 + 1, i0:i1 + 1] = True

    @staticmethod
    def _disc(mask, x, y, r, layers):
        i0 = max(0, int(math.ceil((x - r) / GRID)))
        i1 = min(NX - 1, int(math.floor((x + r) / GRID)))
        j0 = max(0, int(math.ceil((y - r) / GRID)))
        j1 = min(NY - 1, int(math.floor((y + r) / GRID)))
        if i0 > i1 or j0 > j1:
            return
        xs = (np.arange(i0, i1 + 1) * GRID - x) ** 2
        ys = (np.arange(j0, j1 + 1) * GRID - y) ** 2
        hit = (ys[:, None] + xs[None, :]) < r * r
        for layer in layers:
            sub = mask[layer, j0:j1 + 1, i0:i1 + 1]
            sub |= hit

    @classmethod
    def _rect2d(cls, mask, x1, y1, x2, y2):
        eps = 1e-6
        i0 = max(0, int(math.ceil((x1 + eps) / GRID)))
        i1 = min(NX - 1, int(math.floor((x2 - eps) / GRID)))
        j0 = max(0, int(math.ceil((y1 + eps) / GRID)))
        j1 = min(NY - 1, int(math.floor((y2 - eps) / GRID)))
        if i0 <= i1 and j0 <= j1:
            mask[j0:j1 + 1, i0:i1 + 1] = True

    @classmethod
    def _disc2d(cls, mask, x, y, r):
        cls._disc(mask[None, :, :], x, y, r, (0,))

    @classmethod
    def _capsule2d(cls, mask, a, b, r):
        cls._capsule(mask[None, :, :], a, b, r, 0)

    @staticmethod
    def _capsule(mask, a, b, r, layer):
        (x1, y1), (x2, y2) = a, b
        i0 = max(0, int(math.ceil((min(x1, x2) - r) / GRID)))
        i1 = min(NX - 1, int(math.floor((max(x1, x2) + r) / GRID)))
        j0 = max(0, int(math.ceil((min(y1, y2) - r) / GRID)))
        j1 = min(NY - 1, int(math.floor((max(y1, y2) + r) / GRID)))
        if i0 > i1 or j0 > j1:
            return
        xs = np.arange(i0, i1 + 1) * GRID
        ys = np.arange(j0, j1 + 1) * GRID
        vx, vy = x2 - x1, y2 - y1
        ll = vx * vx + vy * vy
        if ll <= 1e-12:
            dist = (xs[None, :] - x1) ** 2 + (ys[:, None] - y1) ** 2
        else:
            px = xs[None, :] - x1
            py = ys[:, None] - y1
            t = (px * vx + py * vy) / ll
            t = np.clip(t, 0.0, 1.0)
            dx = px - t * vx
            dy = py - t * vy
            dist = dx * dx + dy * dy
        sub = mask[layer, j0:j1 + 1, i0:i1 + 1]
        sub |= dist < r * r

    def _edge_mask(self, mask, margin, layers):
        m = int(math.ceil(margin / GRID))
        if m <= 0:
            return
        for layer in layers:
            mask[layer, :, :m] = True
            mask[layer, :, NX - m:] = True
            mask[layer, :m, :] = True
            mask[layer, NY - m:, :] = True

    @staticmethod
    def _edge_mask2d(mask, margin):
        m = int(math.ceil(margin / GRID))
        if m <= 0:
            return
        mask[:, :m] = True
        mask[:, NX - m:] = True
        mask[:m, :] = True
        mask[NY - m:, :] = True

    def build_static(self, net, width):
        key = (net, width)
        if key in self._static_cache:
            return self._static_cache[key]
        half = width / 2
        extra = WIDE_EXTRA if width > TRACK_W + 1e-9 else 0.0
        block = np.zeros((2, NY, NX), dtype=bool)
        vblock = np.zeros((NY, NX), dtype=bool)
        for p in self.pads:
            if p.net is not None and p.net == net:
                continue
            if p.npth:
                # NPTH / no copper: keep the drill clear on both layers.
                r = max(p.w, p.h) / 2
                self._disc(block, p.x, p.y, r + half + CLEARANCE + extra, (0, 1))
                self._disc2d(vblock, p.x, p.y,
                             r + VIA_SIZE / 2 + CLEARANCE + extra)
                continue
            layers = p.layers
            if not layers:
                continue
            x1, y1, x2, y2 = p.aabb()
            g = half + CLEARANCE + extra
            self._rect(block, x1 - g, y1 - g, x2 + g, y2 + g, layers)
            gv = VIA_SIZE / 2 + CLEARANCE + extra
            self._rect2d(vblock, x1 - gv, y1 - gv, x2 + gv, y2 + gv)
        for trect, vrect, owner in self.fanout:
            if owner == net:
                continue
            self._rect2d(vblock, *vrect)
        # Never put a via centre on or inside any pad, including same-net pads.
        for p in self.pads:
            if p.npth or not p.layers:
                continue
            x1, y1, x2, y2 = p.aabb()
            self._rect2d(vblock, x1 - 0.02, y1 - 0.02, x2 + 0.02, y2 + 0.02)
        self._edge_mask(block, EDGE_TRACK + half + extra, (0, 1))
        self._edge_mask2d(vblock, EDGE_VIA + extra)
        self._static_cache[key] = (block, vblock)
        return block, vblock

    def build_soft(self, net):
        """Penalty field that keeps other nets out of the QFP fanout lanes."""
        soft = np.zeros((NY, NX), dtype=np.float32)
        for trect, _, owner in self.fanout:
            if owner == net:
                continue
            x1, y1, x2, y2 = trect
            i0 = max(0, int(math.ceil(x1 / GRID - 1e-9)))
            i1 = min(NX - 1, int(math.floor(x2 / GRID + 1e-9)))
            j0 = max(0, int(math.ceil(y1 / GRID - 1e-9)))
            j1 = min(NY - 1, int(math.floor(y2 / GRID + 1e-9)))
            if i0 <= i1 and j0 <= j1:
                soft[j0:j1 + 1, i0:i1 + 1] += 0.35
        return soft

    def build_dynamic(self, net, width):
        half = width / 2
        extra = WIDE_EXTRA if width > TRACK_W + 1e-9 else 0.0
        block = np.zeros((2, NY, NX), dtype=bool)
        vblock = np.zeros((NY, NX), dtype=bool)
        for seg in self.routed:
            if seg.net == net:
                continue
            r = half + seg.width / 2 + CLEARANCE + extra
            self._capsule(block, seg.a, seg.b, r, seg.layer)
            rv = VIA_SIZE / 2 + seg.width / 2 + CLEARANCE + extra
            self._capsule2d(vblock, seg.a, seg.b, rv)
        for via in self.routed_vias:
            if via.net == net:
                continue
            r = half + via.size / 2 + CLEARANCE + extra
            self._disc(block, via.x, via.y, r, (0, 1))
            rv = VIA_SIZE / 2 + via.size / 2 + CLEARANCE + extra
            self._disc2d(vblock, via.x, via.y, rv)
        return block, vblock

    @property
    def routed_vias(self):
        out = []
        for st in self.states.values():
            out.extend(st.vias)
        return out

    # ----------------------------------------------------------------- A*
    def astar(self, block, via_ok, soft, source_mask, goal_mask):
        goals_any = goal_mask[0] | goal_mask[1]
        if not goals_any.any():
            return None
        hmap = distance_transform_edt(~goals_any, sampling=GRID).astype(np.float32)

        g = {}
        parent = {}
        heap = []
        cnt = 0
        for layer in (0, 1):
            js, iss = np.nonzero(source_mask[layer])
            for j, i in zip(js.tolist(), iss.tolist()):
                state = (((layer * NY + j) * NX + i) * 9) + 8
                if state in g:
                    continue
                g[state] = 0.0
                parent[state] = -1
                hv = float(hmap[j, i])
                heapq.heappush(heap, (hv, cnt, state))
                cnt += 1

        expansions = 0
        dirs = DIRS
        dlen = DLEN
        while heap:
            f, _, state = heapq.heappop(heap)
            g0 = g.get(state)
            if g0 is None:
                continue
            expansions += 1
            if expansions > MAX_EXPANSIONS:
                return None
            d = state % 9
            t = state // 9
            i = t % NX
            t //= NX
            j = t % NY
            layer = t // NY
            if goal_mask[layer, j, i]:
                return self._reconstruct(parent, state)

            base = g0
            bend = BEND_COST
            for nd in range(8):
                di, dj = dirs[nd]
                ni = i + di
                nj = j + dj
                if ni < 0 or ni >= NX or nj < 0 or nj >= NY:
                    continue
                if block[layer, nj, ni]:
                    continue
                ng = base + dlen[nd]
                if d != 8 and nd != d:
                    ng += bend
                if layer == 0:
                    ng += float(soft[nj, ni])
                ns = (((layer * NY + nj) * NX + ni) * 9) + nd
                old = g.get(ns)
                if old is not None and old <= ng:
                    continue
                g[ns] = ng
                parent[ns] = state
                hv = float(hmap[nj, ni])
                heapq.heappush(heap, (ng + hv, cnt, ns))
                cnt += 1

            if via_ok[j, i] and not block[1 - layer, j, i]:
                nl = 1 - layer
                ng = base + VIA_COST
                ns = (((nl * NY + j) * NX + i) * 9) + 8
                old = g.get(ns)
                if old is None or ng < old:
                    g[ns] = ng
                    parent[ns] = state
                    hv = float(hmap[j, i])
                    heapq.heappush(heap, (ng + hv, cnt, ns))
                    cnt += 1
        return None

    @staticmethod
    def _reconstruct(parent, state):
        path = []
        while state != -1:
            d = state % 9
            t = state // 9
            i = t % NX
            t //= NX
            j = t % NY
            layer = t // NY
            path.append((i, j, layer, d))
            state = parent[state]
        path.reverse()
        # Drop direction bookkeeping, collapse repeated nodes.
        out = []
        for i, j, layer, _ in path:
            if out and out[-1][0] == i and out[-1][1] == j and out[-1][2] == layer:
                continue
            out.append((i, j, layer))
        if len(out) <= 2:
            return out
        # Remove collinear intermediate points (same layer only).
        simp = [out[0]]
        for k in range(1, len(out) - 1):
            ax, ay, al = simp[-1]
            bx, by, bl = out[k]
            cx, cy, cl = out[k + 1]
            if al == bl == cl:
                cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
                dot = (bx - ax) * (cx - bx) + (by - ay) * (cy - by)
                if cross == 0 and dot > 0:
                    continue
            simp.append(out[k])
        simp.append(out[-1])
        return simp

    # -------------------------------------------------------------- routing
    def _access_cells(self, pad, layer, block):
        nodes = pad_nodes(pad, layer)
        free = [(i, j) for i, j in nodes if not block[layer, j, i]]
        return free, nodes

    def route_net(self, net, max_starts=12):
        width = POWER_WIDTH.get(net, TRACK_W)
        if width > TRACK_W and net != 'GND':
            ok, msg = self._route_wide(net, width)
            if ok:
                return True, msg
            print(f'{msg}; retrying {net} at {TRACK_W} mm')
            width = TRACK_W
        static_block, static_via = self.build_static(net, width)
        dyn_block, dyn_via = self.build_dynamic(net, width)
        block = static_block | dyn_block
        vblock = static_via | dyn_via
        via_ok = ~vblock
        soft = self.build_soft(net)

        pads = self.states[net].pads
        scored = []
        for p in pads:
            n = 0
            for layer in p.layers:
                n += len(self._access_cells(p, layer, block)[0])
            scored.append((n, p))
        scored.sort(key=lambda t: t[0])
        candidates = [p for _, p in scored[:max_starts]]

        last_msg = f'{net}: no start pad'
        for start in candidates:
            st = NetState(net, pads)
            ok, msg = self._route_attempt(net, st, start, width, block,
                                          via_ok, soft)
            if ok:
                self.states[net] = st
                self.routed.extend(st.segs)
                return True, (f'{net}: {len(st.segs)} segs, {len(st.vias)} vias '
                              f'(start {start.ref}.{start.num})')
            last_msg = msg
        return False, last_msg

    def _route_wide(self, net, width):
        """Route a 30 mil net, necking down only at fine-pitch pads."""
        pads = self.states[net].pads
        static_block, static_via = self.build_static(net, width)
        dyn_block, dyn_via = self.build_dynamic(net, width)
        block = static_block | dyn_block
        vblock = static_via | dyn_via
        via_ok = ~vblock
        soft = self.build_soft(net)
        narrow_static, narrow_via_static = self.build_static(net, TRACK_W)
        ndyn, ndyn_via = self.build_dynamic(net, TRACK_W)
        narrow_block = narrow_static | ndyn
        narrow_via_ok = ~(narrow_via_static | ndyn_via)

        centres = {}
        for p in pads:
            centres.setdefault(p.ref, []).append((p.x, p.y))
        centres = {r: (sum(x for x, _ in v) / len(v),
                       sum(y for _, y in v) / len(v))
                   for r, v in centres.items()}

        st = NetState(net, pads)
        pending = {}
        for p in pads:
            free = 0
            for layer in p.layers:
                free += len(self._access_cells(p, layer, block)[0])
            if free and min(p.w, p.h) >= NECK_MAX_PAD:
                continue
            stub = self._make_stub(p, block, narrow_block,
                                   centres.get(p.ref, (p.x, p.y)))
            if stub is None:
                if not self._narrow_bridge(net, p, st, block, narrow_block,
                                           narrow_via_ok, soft):
                    return False, f'{net}: cannot neck {p.ref}.{p.num}'
                continue
            tip, tx, ty = stub
            st.segs.append(Seg(net, tip[2], (p.x, p.y), (tx, ty), TRACK_W))
            pending[id(p)] = tip

        # Seed one tree only; every other neck is reached as a goal so the
        # finished net is a single connected copper tree.
        if pending:
            pid = next(iter(pending))
            start_pad = next(p for p in pads if id(p) == pid)
            tip = pending.pop(pid)
            st.connected.add(pid)
            st.path_nodes.add(tip)
        else:
            avail = []
            for p in pads:
                cells = []
                for layer in p.layers:
                    free, _ = self._access_cells(p, layer, block)
                    cells += [(i, j, layer) for i, j in free]
                if cells:
                    avail.append((len(cells), p, cells))
            if not avail:
                return False, f'{net}: no pad can host the wide trunk'
            _, start_pad, cells = min(avail, key=lambda t: t[0])
            ci, cj, cl = min(cells, key=lambda c: (
                c[0] * GRID - start_pad.x) ** 2 + (c[1] * GRID - start_pad.y) ** 2)
            st.segs.append(Seg(net, cl, (start_pad.x, start_pad.y),
                               (ci * GRID, cj * GRID), width))
            st.path_nodes.add((ci, cj, cl))
            st.connected.add(id(start_pad))

        ok, msg = self._grow_tree(net, st, width, block, via_ok, soft,
                                  pending)
        if ok:
            self.states[net] = st
            self.routed.extend(st.segs)
            msg = f'{net}: {len(st.segs)} segs, {len(st.vias)} vias (30 mil)'
        return ok, msg

    def _narrow_bridge(self, net, pad, st, wide_block, narrow_block,
                       narrow_via_ok, soft):
        """Neck a boxed-in pad to another pad of the same net at 0.2 mm.

        The wide trunk then starts from that other pad.  This is how the
        USB-C VBUS pins and the LQFP VDDA pin reach a wide trunk.
        """
        src = np.zeros((2, NY, NX), dtype=bool)
        for layer in pad.layers:
            free, _ = self._access_cells(pad, layer, narrow_block)
            for i, j in free:
                src[layer, j, i] = True
        if not src.any():
            return False
        goal = np.zeros((2, NY, NX), dtype=bool)
        targets = []
        for q in st.pads:
            if q is pad:
                continue
            wide = 0
            for layer in q.layers:
                wide += len(self._access_cells(q, layer, wide_block)[0])
            if wide == 0:
                continue
            for layer in q.layers:
                free, _ = self._access_cells(q, layer, narrow_block)
                for i, j in free:
                    goal[layer, j, i] = True
            targets.append(q)
        if not goal.any():
            return False
        path = self.astar(narrow_block, narrow_via_ok, soft, src, goal)
        if path is None:
            return False
        prev = None
        for (i, j, layer) in path:
            if prev is not None:
                pi, pj, pl = prev
                if pl == layer:
                    st.segs.append(Seg(net, layer,
                                       (pi * GRID, pj * GRID),
                                       (i * GRID, j * GRID), TRACK_W))
                else:
                    st.vias.append(Via(net, i * GRID, j * GRID))
            prev = (i, j, layer)
        bi, bj, bl = path[0]
        if math.hypot(bi * GRID - pad.x, bj * GRID - pad.y) > 1e-9:
            st.segs.append(Seg(net, bl, (pad.x, pad.y),
                               (bi * GRID, bj * GRID), TRACK_W))
        ei, ej, el = path[-1]
        hit = None
        for q in targets:
            if el in q.layers and q.contains(ei * GRID, ej * GRID):
                hit = q
                break
        if hit is None:
            return False
        # The target pad stays unconnected so the wide tree must reach it;
        # the narrow bridge already ties this pad to that target.
        st.connected.add(id(pad))
        return True

    def _make_stub(self, pad, block, narrow_block, centre):
        pref = math.degrees(math.atan2(pad.y - centre[1],
                                       pad.x - centre[0]))
        angles = sorted(range(0, 360, 15),
                        key=lambda d: abs(((d - pref + 180) % 360) - 180))
        for length in (0.8, 1.0, 1.2, 1.5, 1.8, 2.1, 2.4, 2.8, 3.2):
            for deg in angles:
                a = math.radians(deg)
                tx = pad.x + math.cos(a) * length
                ty = pad.y + math.sin(a) * length
                if not (0.6 <= tx <= BOARD_W - 0.6 and
                        0.6 <= ty <= BOARD_H - 0.6):
                    continue
                ci, cj = int(round(tx / GRID)), int(round(ty / GRID))
                if not (0 <= ci < NX and 0 <= cj < NY):
                    continue
                layer = None
                for lay in pad.layers:
                    if not block[lay, cj, ci]:
                        layer = lay
                        break
                if layer is None:
                    continue
                if not self._stub_clear(pad, tx, ty, narrow_block, layer):
                    continue
                return (ci, cj, layer), tx, ty
        return None

    @staticmethod
    def _stub_clear(pad, tx, ty, narrow_block, layer):
        steps = int(max(abs(tx - pad.x), abs(ty - pad.y)) / GRID) + 1
        for k in range(steps + 1):
            f = k / steps
            i = int(round((pad.x + (tx - pad.x) * f) / GRID))
            j = int(round((pad.y + (ty - pad.y) * f) / GRID))
            if not (0 <= i < NX and 0 <= j < NY):
                return False
            if narrow_block[layer, j, i]:
                return False
        return True

    def _route_attempt(self, net, st, start, width, block, via_ok, soft):
        pads = st.pads
        start_cells = []
        for layer in start.layers:
            free, _ = self._access_cells(start, layer, block)
            start_cells += [(i, j, layer) for i, j in free]
        if not start_cells:
            return False, f'{net}: start pad {start.ref}.{start.num} has no free cell'
        st.connected.add(id(start))
        # Stub from the pad centre to its closest free grid node.
        bx, by = start.x, start.y
        ci, cj, cl = min(start_cells, key=lambda c: (c[0] * GRID - bx) ** 2 + (c[1] * GRID - by) ** 2)
        st.segs.append(Seg(net, cl, (bx, by), (ci * GRID, cj * GRID), width))
        st.path_nodes.add((ci, cj, cl))
        ok, msg = self._grow_tree(net, st, width, block, via_ok, soft)
        if ok:
            msg = f'{net}: {len(st.segs)} segs, {len(st.vias)} vias'
        return ok, msg

    def _grow_tree(self, net, st, width, block, via_ok, soft, pending=None):
        pending = pending or {}
        pads = st.pads
        while len(st.connected) < len(pads):
            goal_mask = np.zeros((2, NY, NX), dtype=bool)
            target_pads = [p for p in pads if id(p) not in st.connected]
            for p in target_pads:
                if id(p) in pending:
                    i, j, layer = pending[id(p)]
                    goal_mask[layer, j, i] = True
                    continue
                for layer in p.layers:
                    free, _ = self._access_cells(p, layer, block)
                    for i, j in free:
                        goal_mask[layer, j, i] = True
            if not goal_mask.any():
                return False, f'{net}: no free access cells on remaining pads'

            source_mask = np.zeros((2, NY, NX), dtype=bool)
            for i, j, layer in st.path_nodes:
                source_mask[layer, j, i] = True
            for p in pads:
                if id(p) not in st.connected:
                    continue
                for layer in p.layers:
                    free, _ = self._access_cells(p, layer, block)
                    for i, j in free:
                        source_mask[layer, j, i] = True

            path = self.astar(block, via_ok, soft, source_mask, goal_mask)
            if path is None:
                return False, f'{net}: no path to {len(target_pads)} pad(s)'

            prev = None
            for (i, j, layer) in path:
                if prev is not None:
                    pi, pj, pl = prev
                    if pl == layer:
                        st.segs.append(Seg(net, layer,
                                           (pi * GRID, pj * GRID),
                                           (i * GRID, j * GRID), width))
                    else:
                        st.vias.append(Via(net, i * GRID, j * GRID))
                prev = (i, j, layer)
                st.path_nodes.add((i, j, layer))

            reach = set(path)
            touched = []
            for p in target_pads:
                if id(p) in pending:
                    if pending[id(p)] in reach:
                        touched.append((p, *pending[id(p)], True))
                    continue
                for (i, j, layer) in path:
                    if layer in p.layers and p.contains(i * GRID, j * GRID):
                        touched.append((p, i, j, layer, False))
                        break
            if not touched:
                return False, f'{net}: path did not reach a target pad'
            for p, i, j, layer, already in touched:
                st.connected.add(id(p))
                if already:
                    pending.pop(id(p), None)
                    continue
                px, py = p.x, p.y
                if math.hypot(i * GRID - px, j * GRID - py) > 1e-9:
                    st.segs.append(Seg(net, layer, (px, py),
                                       (i * GRID, j * GRID), width))
        return True, f'{net}: {len(st.segs)} segs, {len(st.vias)} vias'

    # ------------------------------------------------------- ground plane
    def route_gnd_to_plane(self):
        """Tie every SMD ground pad to the planes with a nearby via.

        Each pad first tries a 30 mil stub; pads boxed in by fine-pitch
        neighbours fall back to 0.2 mm.  The main ground conductor is the
        F.Cu / B.Cu pour built afterwards, which is far wider than 30 mil.
        """
        net = 'GND'
        st = NetState(net, self.nets[net])
        variants = []
        for width in (WIDE_W, TRACK_W):
            sb, sv = self.build_static(net, width)
            db, dv = self.build_dynamic(net, width)
            variants.append((width, sb | db, ~(sv | dv)))
        soft = self.build_soft(net)

        # Keep vias out of SMD pads: a via in a 0603 pad steals solder and
        # is hard to inspect.  A short trace to the nearest free spot is
        # preferable for a hand-soldered board.
        pad_area = np.zeros((NY, NX), dtype=bool)
        keep = VIA_DRILL / 2 + 0.05
        for q in self.pads:
            if q.npth or not q.layers:
                continue
            x1, y1, x2, y2 = q.aabb()
            self._rect2d(pad_area, x1 - keep, y1 - keep, x2 + keep, y2 + keep)

        for p in st.pads:
            if p.npth or not p.layers:
                continue
            if 1 in p.layers:          # THT barrel already reaches B.Cu
                st.connected.add(id(p))
                continue
            path = None
            used = TRACK_W
            for width, block, via_ok in variants:
                free, _ = self._access_cells(p, 0, block)
                if not free:
                    continue
                if width > TRACK_W + 1e-9:
                    ci0 = int(round(p.x / GRID))
                    cj0 = int(round(p.y / GRID))
                    if not (0 <= ci0 < NX and 0 <= cj0 < NY) or block[0, cj0, ci0]:
                        continue
                src = np.zeros((2, NY, NX), dtype=bool)
                for i, j in free:
                    src[0, j, i] = True
                for radius in (2.0, 3.5, 6.0, 10.0):
                    goal = np.zeros((2, NY, NX), dtype=bool)
                    i0 = max(0, int((p.x - radius) / GRID))
                    i1 = min(NX - 1, int((p.x + radius) / GRID))
                    j0 = max(0, int((p.y - radius) / GRID))
                    j1 = min(NY - 1, int((p.y + radius) / GRID))
                    sub_ok = (via_ok[j0:j1 + 1, i0:i1 + 1]
                              & ~block[0, j0:j1 + 1, i0:i1 + 1]
                              & ~pad_area[j0:j1 + 1, i0:i1 + 1])
                    goal[0, j0:j1 + 1, i0:i1 + 1] = sub_ok
                    if not goal.any():
                        continue
                    ptry = self.astar(block, via_ok, soft, src, goal)
                    if ptry is not None:
                        path = ptry
                        used = width
                        break
                if path is not None:
                    break
            if path is None:
                return False, f'{net}: no via near {p.ref}.{p.num}'
            prev = None
            for (i, j, layer) in path:
                if prev is not None:
                    pi, pj, pl = prev
                    if pl == layer:
                        st.segs.append(Seg(net, layer,
                                           (pi * GRID, pj * GRID),
                                           (i * GRID, j * GRID), used))
                    else:
                        st.vias.append(Via(net, i * GRID, j * GRID))
                prev = (i, j, layer)
            bi, bj, bl = path[0]
            if math.hypot(bi * GRID - p.x, bj * GRID - p.y) > 1e-9:
                st.segs.append(Seg(net, 0, (p.x, p.y),
                                   (bi * GRID, bj * GRID), used))
            ei, ej, _ = path[-1]
            st.vias.append(Via(net, ei * GRID, ej * GRID))
            st.connected.add(id(p))

        # The same plane cell may serve two adjacent pads: keep one via.
        seen = set()
        uniq = []
        for v in st.vias:
            key = (round(v.x, 4), round(v.y, 4))
            if key in seen:
                continue
            seen.add(key)
            uniq.append(v)
        st.vias = uniq

        self.states[net] = st
        self.routed.extend(st.segs)
        return True, f'{net}: {len(st.segs)} segs, {len(st.vias)} vias to plane'

    def add_stitch_vias(self):
        """Ring the free board periphery with GND vias tying both pours."""
        net = 'GND'
        st = self.states[net]
        block = np.zeros((2, NY, NX), dtype=bool)
        for p in self.pads:
            if p.npth:
                self._disc(block, p.x, p.y,
                           max(p.w, p.h) / 2 + STITCH_VIA / 2 + CLEARANCE,
                           (0, 1))
                continue
            if not p.layers:
                continue
            x1, y1, x2, y2 = p.aabb()
            g = STITCH_VIA / 2 + CLEARANCE
            self._rect(block, x1 - g, y1 - g, x2 + g, y2 + g, p.layers)
        for s in self.routed:
            self._capsule(block, s.a, s.b,
                          STITCH_VIA / 2 + s.width / 2 + CLEARANCE, s.layer)
        for v in self.routed_vias:
            self._disc(block, v.x, v.y,
                       STITCH_VIA / 2 + v.size / 2 + CLEARANCE, (0, 1))
        self._edge_mask(block, STITCH_VIA / 2 + 0.3, (0, 1))

        outline = box(0, 0, BOARD_W, BOARD_H)
        outline = outline.buffer(-3.0, join_style=1).buffer(3.0, join_style=1)
        inner = outline.buffer(-(STITCH_VIA / 2 + 0.3), join_style=1)

        def add(x, y):
            i, j = int(round(x / GRID)), int(round(y / GRID))
            if not (0 <= i < NX and 0 <= j < NY):
                return False
            if block[0, j, i] or not inner.contains(Point(x, y)):
                return False
            st.vias.append(Via(net, x, y, STITCH_VIA, STITCH_DRILL))
            self._disc(block, x, y, STITCH_VIA + CLEARANCE, (0, 1))
            return True

        added = 0
        for inset, step in ((1.2, 2.6), (3.2, 3.4)):
            xs = np.arange(inset, BOARD_W - inset + 1e-9, step)
            ys = np.arange(inset, BOARD_H - inset + 1e-9, step)
            for x in xs:
                for y in (inset, BOARD_H - inset):
                    added += 1 if add(float(x), float(y)) else 0
            for y in ys:
                for x in (inset, BOARD_W - inset):
                    added += 1 if add(float(x), float(y)) else 0
        return added

    def build_zone(self, layer, clearance=0.35, edge=0.5, cell=0.2):
        """Ground pour for one copper layer as axis-aligned rectangles."""
        obstacles = []
        for s in self.routed:
            if s.net == 'GND' or s.layer != layer:
                continue
            obstacles.append(LineString([s.a, s.b]).buffer(
                s.width / 2 + clearance, quad_segs=8, cap_style='round'))
        for v in self.routed_vias:
            if v.net == 'GND':
                continue
            obstacles.append(Point(v.x, v.y).buffer(
                v.size / 2 + clearance, quad_segs=12))
        for p in self.pads:
            if p.npth:
                obstacles.append(Point(p.x, p.y).buffer(
                    max(p.w, p.h) / 2 + 0.5, quad_segs=24))
                continue
            if p.net == 'GND' or not p.layers:
                continue
            if layer in p.layers:
                obstacles.append(box(*p.aabb()).buffer(clearance))
        outline = box(0, 0, BOARD_W, BOARD_H)
        outline = outline.buffer(-3.0, join_style=1).buffer(3.0, join_style=1)
        board = outline.buffer(-edge, join_style=1)
        region = board.difference(unary_union(obstacles)) if obstacles else board
        self.zone_outline = [(round(x, 4), round(y, 4))
                             for x, y in board.exterior.coords[:-1]]

        import shapely
        nx = int(round(BOARD_W / cell))
        ny = int(round(BOARD_H / cell))
        xs = (np.arange(nx) + 0.5) * cell
        ys = (np.arange(ny) + 0.5) * cell
        X, Y = np.meshgrid(xs, ys)
        filled = shapely.contains_xy(region, X, Y)

        rects = []
        open_runs = {}
        for j in range(ny):
            row = filled[j]
            runs = []
            i = 0
            while i < nx:
                if not row[i]:
                    i += 1
                    continue
                k = i
                while k + 1 < nx and row[k + 1]:
                    k += 1
                runs.append((i, k + 1))
                i = k + 1
            cur = set(runs)
            for r in list(open_runs):
                if r not in cur:
                    rects.append((r[0] * cell, open_runs[r] * cell,
                                  r[1] * cell, j * cell))
                    del open_runs[r]
            for r in cur:
                if r not in open_runs:
                    open_runs[r] = j
        for r, j0 in open_runs.items():
            rects.append((r[0] * cell, j0 * cell, r[1] * cell, ny * cell))
        self.zone_rects[layer] = [r for r in rects
                                  if (r[2] - r[0]) > 0.05 and (r[3] - r[1]) > 0.05]
        return self.zone_rects[layer]

    def prune_zone_islands(self):
        """Drop pour rectangles that ended up isolated from the ground net."""
        shapes = []
        rect_polys = {0: [], 1: []}
        for layer in (0, 1):
            for (x1, y1, x2, y2) in self.zone_rects[layer]:
                poly = box(x1, y1, x2, y2)
                rect_polys[layer].append(((x1, y1, x2, y2), poly))
                shapes.append(poly)
        for p in self.pads:
            if p.net == 'GND' and p.layers and not p.npth:
                shapes.append(box(*p.aabb()))
        for s in self.routed:
            if s.net == 'GND':
                shapes.append(LineString([s.a, s.b]).buffer(
                    s.width / 2, cap_style='round'))
        for v in self.routed_vias:
            if v.net == 'GND':
                shapes.append(Point(v.x, v.y).buffer(v.size / 2))
        if not shapes:
            return
        merged = unary_union(shapes)
        comps = list(merged.geoms) if hasattr(merged, 'geoms') else [merged]
        main = max(comps, key=lambda c: c.area)
        for layer in (0, 1):
            keep = [rect for rect, poly in rect_polys[layer]
                    if poly.intersects(main)]
            self.zone_rects[layer] = keep

    def run(self):
        report = []
        ok = True
        for net in self.order:
            good, msg = self.route_net(net)
            report.append(msg)
            print(msg)
            if not good:
                ok = False
                break
        if ok and 'GND' in self.nets:
            good, msg = self.route_gnd_to_plane()
            report.append(msg)
            print(msg)
            if good:
                n = self.add_stitch_vias()
                print(f'GND: {n} perimeter stitching vias')
                self.build_zone(0)
                self.build_zone(1)
                self.prune_zone_islands()
                print(f'GND: {len(self.zone_rects[0])} rects on F.Cu, '
                      f'{len(self.zone_rects[1])} rects on B.Cu')
            else:
                ok = False
        return ok, report


def write_routed(pcb_tree, router, out_path):
    # Reuse the existing formatting helpers by round-tripping the parsed tree.
    body = ks.dump(pcb_tree, 0)
    # Insert tracks immediately before the final closing paren.
    idx = body.rstrip().rfind(')')
    head = body[:idx]
    tail = body[idx:]
    extra = []
    seen = set()
    for st in router.states.values():
        for seg in st.segs:
            key = (seg.net, seg.layer,
                   round(seg.a[0], 4), round(seg.a[1], 4),
                   round(seg.b[0], 4), round(seg.b[1], 4))
            if key in seen:
                continue
            seen.add(key)
            extra.append(
                f'\t(segment (start {seg.a[0]:.6f} {seg.a[1]:.6f}) '
                f'(end {seg.b[0]:.6f} {seg.b[1]:.6f}) '
                f'(width {seg.width:.3f}) (layer "{["F.Cu", "B.Cu"][seg.layer]}") '
                f'(net {router_net_id(pcb_tree, seg.net)}) (uuid "{uuid.uuid4()}"))')
        for via in st.vias:
            key = ('via', round(via.x, 4), round(via.y, 4), via.net)
            if key in seen:
                continue
            seen.add(key)
            extra.append(
                f'\t(via (at {via.x:.6f} {via.y:.6f}) (size {via.size:.3f}) '
                f'(drill {via.drill:.3f}) (layers "F.Cu" "B.Cu") '
                f'(net {router_net_id(pcb_tree, via.net)}) (uuid "{uuid.uuid4()}"))')

    gid = router_net_id(pcb_tree, 'GND')
    for layer, lname in ((0, 'F.Cu'), (1, 'B.Cu')):
        rects = router.zone_rects.get(layer) or []
        if not rects:
            continue
        z = ['\t(zone', f'\t\t(net {gid})', '\t\t(net_name "GND")',
             f'\t\t(layer "{lname}")', f'\t\t(uuid "{uuid.uuid4()}")',
             '\t\t(hatch edge 0.5)', '\t\t(connect_pads yes (clearance 0.3))',
             '\t\t(min_thickness 0.2)',
             '\t\t(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3))',
             '\t\t(polygon', '\t\t\t(pts']
        for (x, y) in router.zone_outline:
            z.append(f'\t\t\t\t(xy {x:.3f} {y:.3f})')
        z += ['\t\t\t)', '\t\t)']
        for (x1, y1, x2, y2) in rects:
            z += ['\t\t(filled_polygon', f'\t\t\t(layer "{lname}")', '\t\t\t(pts',
                  f'\t\t\t\t(xy {x1:.3f} {y1:.3f})',
                  f'\t\t\t\t(xy {x2:.3f} {y1:.3f})',
                  f'\t\t\t\t(xy {x2:.3f} {y2:.3f})',
                  f'\t\t\t\t(xy {x1:.3f} {y2:.3f})',
                  '\t\t\t)', '\t\t)']
        z.append('\t)')
        extra.append('\n'.join(z))

    text = head + '\n'.join(extra) + '\n' + tail
    with open(out_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    print('wrote', out_path)
    normalize_board(out_path)


def find_kicad_cli():
    for name in ('kicad-cli', 'kicad-cli.exe'):
        exe = shutil.which(name)
        if exe:
            return exe
    for entry in os.environ.get('PATH', '').split(os.pathsep):
        if entry.lower().endswith(('kicad-cli', 'kicad-cli.exe')) and os.path.isfile(entry):
            return entry
    return None


def normalize_board(path):
    """Let KiCad rewrite the board: current format plus real zone fills.

    The router writes portable KiCad 8 files and approximates GND with filled
    polygon strips.  Re-saving through KiCad drops the legacy fill strategy and
    upgrades the file version, so the shipped project loads cleanly in KiCad 10.
    """
    exe = find_kicad_cli()
    if not exe:
        print('warning: kicad-cli not found; board keeps the KiCad 8 legacy fills')
        return False
    report = path + '.drc.tmp'
    try:
        subprocess.run(
            [exe, 'pcb', 'drc', '--refill-zones', '--save-board',
             '--format', 'json', '-o', report, path],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        if os.path.exists(report):
            os.remove(report)
    print('upgraded board format and refilled zones with', exe)
    return True


_net_ids = {}


def router_net_id(pcb_tree, name):
    global _net_ids
    if not _net_ids:
        for node in pcb_tree:
            if isinstance(node, list) and node and node[0] == 'net':
                _net_ids[str(node[2])] = int(node[1])
    return _net_ids[name]


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('-i', '--input', default=DEFAULT_PCB)
    ap.add_argument('-o', '--output')
    ap.add_argument('--nets', default=None, help='comma separated subset')
    args = ap.parse_args(argv)

    pcb_tree, pads = load_pads(args.input)
    # Re-routing is idempotent: drop any previous tracks, vias and zones.
    pcb_tree[:] = [n for n in pcb_tree
                   if not (isinstance(n, list) and n and
                           n[0] in ('segment', 'via', 'zone'))]
    order = ROUTE_ORDER
    if args.nets:
        order = [n.strip() for n in args.nets.split(',')]
    router = Router(pads, order, subset=bool(args.nets))
    ok, _ = router.run()
    if ok and args.output:
        write_routed(pcb_tree, router, args.output)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
