"""Parametric enclosure for the STM32 OLED UI board (PCB 60 x 45 mm).

Run with Blender 5.x headless:
    blender -b --python enclosure/build_enclosure.py -- [--no-render]

Builds three printable parts (front shell, back shell, button cap), validates
them by arithmetic and by mesh topology, exports STL in millimetres, renders
assembly / exploded / section previews and saves enclosure.blend.

Coordinate frame used throughout (millimetres):
    X = product "right"  = PCB KiCad y
    Y = product "up"     = PCB KiCad x   (also the OLED image-up direction)
    Z = thickness, 0 at the outer back face of the enclosure, +Z toward the face.
The PCB is rotated +90 deg CCW in plane relative to the KiCad top view.

Design language: uniform-wall rectangular instrument body, R6 plan corners and
R1 edge roundover, crisp 0.25 mm chamfers at the parting line, recessed stepped
screen window with inner chamfer, shallow counterbored button seats with domed
caps, 45 deg diagonal vent slots, stepped USB lead-in, internal rib grid and
stepped screw bosses.
"""

import bpy
import bmesh
import math
import os
import sys
import json

from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
STL_DIR = os.path.join(HERE, "stl")
RENDER_DIR = os.path.join(HERE, "renders")

# ----------------------------------------------------------------------------
# Numbers: PCB and parts (from PCB/kicad/STM32_OLED_UI.kicad_pcb + module spec)
# ----------------------------------------------------------------------------
BOARD_W, BOARD_D, BOARD_T = 60.0, 45.0, 1.6     # KiCad x, KiCad y, thickness

# Uniform shell walls
FLOOR = 2.2          # back shell floor thickness
WALL = 2.2           # side walls, front plate and bezel nominal thickness
SEAM_Z = 3.2         # parting plane between back shell and front shell
PCB_Z0 = FLOOR + 2.0 # 4.2 PCB bottom face (2.0 mm clearance for solder tails)
PCB_Z1 = PCB_Z0 + BOARD_T            # 5.8 PCB top face

# Plan outline (X, Y)
X0, X1 = -8.5, 47.6
Y0, Y1 = -2.5, 62.6
CORNER_R = 6.0       # outer plan corner radius (all four equal)
EDGE_R = 1.0         # outer top / bottom edge roundover
IN_X0, IN_X1 = X0 + WALL, X1 - WALL  # -6.3, 45.4
IN_Y0, IN_Y1 = Y0 + WALL, Y1 - WALL  # -0.3, 60.4
IN_R = CORNER_R - WALL               # 3.8

# 0.96" SSD1306 I2C module (27.3 x 27.8 mm, 4-pin header on its top edge)
MOD_PCB_W, MOD_PCB_H, MOD_T = 27.3, 27.8, 1.6
MOD_GLASS_W, MOD_GLASS_H, MOD_GLASS_T = 26.7, 19.26, 1.45
MOD_AA_W, MOD_AA_H = 21.744, 10.864
MOD_PIN_EDGE = 2.0     # pin row to module PCB edge
MOD_GLASS_OFF = 1.6    # glass top edge from header-side PCB edge
SOCKET_H = 8.5         # 2.54 mm female header height above PCB
MOD_HDR_H = 2.5        # module male header plastic height
J4_X, J4_Y = 30.0, 7.81              # socket pin-row centre (product frame)
MOD_X0, MOD_X1 = J4_Y - MOD_PCB_W / 2, J4_Y + MOD_PCB_W / 2   # -5.84, 21.46
MOD_Y1 = J4_X + MOD_PIN_EDGE                                  # 32.0 (header edge)
MOD_Y0 = MOD_Y1 - MOD_PCB_H                                   # 4.2
MOD_Z_PCB0 = PCB_Z1 + SOCKET_H + MOD_HDR_H                    # 16.8
MOD_Z_PCB1 = MOD_Z_PCB0 + MOD_T                               # 18.4
GLASS_Y1 = MOD_Y1 - MOD_GLASS_OFF                             # 30.4
GLASS_Y0 = GLASS_Y1 - MOD_GLASS_H                             # 11.14
MOD_Z_GLASS = MOD_Z_PCB1 + MOD_GLASS_T                        # 19.85
AA_CX = J4_Y
AA_CY = GLASS_Y1 - MOD_GLASS_H / 2                            # 20.77

# Front shell: flat face, single ceiling at CEIL_Z
BEZEL_GAP = 0.35                       # ceiling gap above the OLED glass
CEIL_Z = MOD_Z_GLASS + BEZEL_GAP       # 20.2 ceiling underside
FF = CEIL_Z + WALL                     # 22.4 front face

# Screen recess (stepped) + narrow window with 45 deg inner chamfer
SCR_W, SCR_H, SCR_R, SCR_DEPTH = 26.8, 15.2, 1.8, 1.0
SCR_FLOOR = FF - SCR_DEPTH             # 21.4
WIN_W, WIN_H, WIN_R = 23.4, 12.2, 1.2  # narrow aperture at the recess floor
WIN_CH = 0.6                           # inner chamfer, 45 deg, flares downward
WIN_OPEN_W, WIN_OPEN_H, WIN_OPEN_R = WIN_W + 2 * WIN_CH, WIN_H + 2 * WIN_CH, 1.7
WIN_CH_TOP_Z = SCR_FLOOR
WIN_CH_BOT_Z = SCR_FLOOR - WIN_CH

# Tactile switches SW1/2/3 and shallow counterbored button seats
BTN_X = 40.25
BTN_Y = (14.0, 30.0, 46.0)           # RST, NEXT, ENTER
SW_H = 5.0                           # actuator top above PCB top
ACT_Z = PCB_Z1 + SW_H                # 10.8
SEAT_R, SEAT_DEPTH, SEAT_LEAD = 4.7, 0.6, 0.3
SEAT_FLOOR = FF - SEAT_DEPTH         # 21.8
THRU_R = 3.1                         # through hole dia 6.2
POCKET_R, POCKET_DEPTH = 3.6, 0.6    # underside retention counterbore

# Button cap (revolved profile). Rest position: flange top on pocket ceiling,
# head base on seat floor, 0.3 mm free play before touching the actuator.
CAP_PLAY = 0.3
CAP_STEM_R, CAP_STEM_Z0 = 1.3, ACT_Z + CAP_PLAY       # 11.1
CAP_CONE_Z0 = 17.9                                     # 45 deg printable cone
CAP_FLANGE_R, CAP_FLANGE_Z0, CAP_FLANGE_Z1 = 3.4, 20.0, 20.8
CAP_NECK_R, CAP_NECK_Z1 = 2.6, 21.8
CAP_HEAD_R, HEAD_SKIRT_Z = 2.9, 22.12
DOME_RS, DOME_APEX = 5.0, 23.2                         # spherical cap apex
DOME_ZC = DOME_APEX - DOME_RS                          # 18.2
DOME_R0 = 2.4
DOME_Z0 = DOME_ZC + math.sqrt(DOME_RS ** 2 - DOME_R0 ** 2)   # 22.586

# Diagonal vent slots (equal pitch, 45 deg, rounded ends, rounded mouths)
VENT_CENTER = (11.5, 45.5)
VENT_COUNT, VENT_PITCH, VENT_ANGLE = 5, 3.3, math.radians(45.0)
VENT_LEN, VENT_W, VENT_DEPTH = 15.0, 1.3, 0.8

# Status LED D1 position (product frame), visible through the countersunk hole
LED_XY = (20.0, 11.5)
LED_HOLE_R = 0.9
LED_CSK = 0.9

# Mounting holes H1..H4 (product frame), screws and heat-set inserts
HOLES = {"H1": (3.5, 3.5), "H2": (3.5, 56.5), "H3": (41.5, 3.5), "H4": (41.5, 56.5)}
FRONT_BOSSES = ("H2", "H3", "H4")    # H1 sits under the OLED module: back pin only
BOSS_LO_R, BOSS_HI_R, BOSS_STEP_Z = 4.0, 3.3, 7.6    # stepped boss dia 8.0 / 6.6
INSERT_R, INSERT_DEPTH = 2.1, 6.0    # M3 heat-set insert 4.2 bore x 6 mm deep
STANDOFF_R = 3.2                     # dia 6.4 standoffs on the back shell
PIN_R = 1.3                          # H1 alignment pin (PCB hole 3.2)
SCREW_HOLE_R = 1.7                   # M3 clearance
CSK_STEP_DEPTH, CSK_R0 = 0.70, 3.2   # stepped counterbore: dia 6.4 x 0.7 + 90 deg cone

# Internal rib grid
RIB_T, RIB_FRONT_H, RIB_BACK_H = 1.6, 2.0, 2.0
RIB_FRONT_V_FULL = (25.0, 32.5)                     # along Y, full depth
RIB_FRONT_HX = (37.5, 53.5)                         # along X, full width
RIB_FRONT_V_TOP = (9.0, 17.0)                       # along Y, top band only
RIB_BACK_Y = (6.0, 12.0, 18.0, 24.0, 30.0, 36.0, 42.0, 48.0, 54.0)
RIB_BACK_X1 = -0.6                                  # stays clear of the PCB edge

# USB-C receptacle J1 (centred at product X=28 on the bottom edge)
USB_CX = 28.0
USB_IN_W, USB_IN_TOP, USB_IN_R = 12.8, 11.3, 1.5    # through aperture
USB_OUT_W, USB_OUT_TOP, USB_OUT_R, USB_OUT_D = 16.0, 12.4, 2.0, 0.9  # lead-in step

BEVEL_FINAL = 0.25                   # crisp chamfer on feature edges

# ----------------------------------------------------------------------------
# Geometry helpers
# ----------------------------------------------------------------------------

def wipe_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def new_obj(name, verts, faces, collection=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    (collection or bpy.context.scene.collection).objects.link(ob)
    return ob


def prism(name, pts, z0, z1):
    """Closed prism: 2D CCW polygon extruded along Z."""
    n = len(pts)
    verts = [(x, y, z0) for x, y in pts] + [(x, y, z1) for x, y in pts]
    faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    return new_obj(name, verts, faces)


def stack_loft(name, rings):
    """Closed solid from stacked same-count CCW rings [(pts, z), ...] (z up)."""
    n = len(rings[0][0])
    verts = []
    for pts, z in rings:
        assert len(pts) == n
        verts += [(x, y, z) for x, y in pts]
    faces = [tuple(range(n - 1, -1, -1))]
    for k in range(len(rings) - 1):
        a, b = k * n, (k + 1) * n
        for i in range(n):
            j = (i + 1) % n
            faces.append((a + i, a + j, b + j, b + i))
    top = (len(rings) - 1) * n
    faces.append(tuple(range(top, top + n)))
    return new_obj(name, verts, faces)


def prism_y(name, pts_xz, y0, y1):
    """Prism from a CCW (X,Z) profile extruded along Y."""
    ob = prism(name, pts_xz, -y1, -y0)
    rotate_apply(ob, math.radians(90), 0, 0)
    return ob


def frustum(name, cx, cy, z0, z1, r0, r1, seg=64):
    return stack_loft(name, [(circle_pts(cx, cy, r0, seg), z0),
                             (circle_pts(cx, cy, r1, seg), z1)])


def circle_pts(cx, cy, r, seg=64):
    return [(cx + r * math.cos(2 * math.pi * i / seg),
             cy + r * math.sin(2 * math.pi * i / seg)) for i in range(seg)]


def rounded_rect(x0, y0, x1, y1, r, seg=16):
    """CCW rounded rectangle; r is a scalar or (bl, br, tr, tl)."""
    if isinstance(r, (int, float)):
        r = (r, r, r, r)
    rbl, rbr, rtr, rtl = r
    pts = []
    corners = [
        (x0 + rbl, y0 + rbl, rbl, 180, 270),
        (x1 - rbr, y0 + rbr, rbr, 270, 360),
        (x1 - rtr, y1 - rtr, rtr, 0, 90),
        (x0 + rtl, y1 - rtl, rtl, 90, 180),
    ]
    for cx, cy, rad, a0, a1 in corners:
        if rad <= 0:
            pts.append((cx, cy))
            continue
        for i in range(seg + 1):
            a = math.radians(a0 + (a1 - a0) * i / seg)
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    return pts


def capsule_pts(cx, cy, angle, length, width, seg=12):
    """CCW stadium polygon of overall length `length` and `width`."""
    r = width / 2.0
    half = (length - width) / 2.0
    pts = []
    for i in range(seg + 1):
        a = -math.pi / 2 + math.pi * i / seg
        pts.append((half + r * math.cos(a), r * math.sin(a)))
    for i in range(seg + 1):
        a = math.pi / 2 + math.pi * i / seg
        pts.append((-half + r * math.cos(a), r * math.sin(a)))
    ca, sa = math.cos(angle), math.sin(angle)
    return [(cx + u * ca - v * sa, cy + u * sa + v * ca) for u, v in pts]


def revolve(name, profile, seg=96):
    """Lathe a closed profile [(r, z), ...] starting and ending on the axis."""
    verts, rings = [], []
    for r, z in profile:
        if r <= 1e-9:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, z))
        else:
            idxs = []
            for i in range(seg):
                a = 2 * math.pi * i / seg
                idxs.append(len(verts))
                verts.append((r * math.cos(a), r * math.sin(a), z))
            rings.append(idxs)
    faces = []
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            faces += [(a[0], b[(i + 1) % seg], b[i]) for i in range(seg)]
        elif len(b) == 1:
            faces += [(a[i], a[(i + 1) % seg], b[0]) for i in range(seg)]
        else:
            faces += [(a[i], a[(i + 1) % seg], b[(i + 1) % seg], b[i]) for i in range(seg)]
    return new_obj(name, verts, faces)


def rotate_apply(ob, rx=0.0, ry=0.0, rz=0.0):
    ob.rotation_euler = (rx, ry, rz)
    with bpy.context.temp_override(object=ob, active_object=ob,
                                   selected_editable_objects=[ob]):
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)


def boolean(target, others, op="DIFFERENCE"):
    if not isinstance(others, (list, tuple)):
        others = [others]
    for o in others:
        m = target.modifiers.new(o.name, "BOOLEAN")
        m.operation = op
        m.solver = "EXACT"
        m.object = o
        with bpy.context.temp_override(object=target, active_object=target,
                                       selected_editable_objects=[target]):
            bpy.ops.object.modifier_apply(modifier=m.name)
        bpy.data.objects.remove(o, do_unlink=True)
    return target


def bevel(ob, width, segments=2, angle_deg=50.0):
    m = ob.modifiers.new("Bevel", "BEVEL")
    m.width = width
    m.segments = segments
    m.limit_method = "ANGLE"
    m.angle_limit = math.radians(angle_deg)
    m.use_clamp_overlap = True
    m.harden_normals = False
    with bpy.context.temp_override(object=ob, active_object=ob,
                                   selected_editable_objects=[ob]):
        bpy.ops.object.modifier_apply(modifier=m.name)
    return ob


def mesh_stats(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.verts.ensure_lookup_table()
    open_edges = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    non_manifold_verts = sum(1 for v in bm.verts if not v.is_manifold)
    vol = bm.calc_volume(signed=True)
    seen = set()
    comps = 0
    for v in bm.verts:
        if v.index in seen:
            continue
        comps += 1
        stack = [v]
        seen.add(v.index)
        while stack:
            cur = stack.pop()
            for e in cur.link_edges:
                o = e.other_vert(cur)
                if o.index not in seen:
                    seen.add(o.index)
                    stack.append(o)
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    bm.free()
    return {
        "open_edges": open_edges,
        "non_manifold_verts": non_manifold_verts,
        "volume_cm3": round(vol / 1000.0, 3),
        "components": comps,
        "verts": len(ob.data.vertices),
        "tris": sum(len(p.vertices) - 2 for p in ob.data.polygons),
        "bbox": [round(min(xs), 2), round(min(ys), 2), round(min(zs), 2),
                 round(max(xs), 2), round(max(ys), 2), round(max(zs), 2)],
    }


# ----------------------------------------------------------------------------
# Part builders
# ----------------------------------------------------------------------------

def outer_box(name):
    """Full rounded instrument body, z 0..FF, R6 plan corners + R1 edge roundover."""
    ob = prism(name, rounded_rect(X0, Y0, X1, Y1, CORNER_R, seg=24), 0.0, FF)
    bevel(ob, EDGE_R, segments=6, angle_deg=30.0)
    return ob


def build_front_shell():
    front = outer_box("front")
    # split at the parting plane, keep the upper half
    boolean(front, prism("below", [(-300, -300), (300, -300), (300, 300), (-300, 300)],
                         -10.0, SEAM_Z), "DIFFERENCE")
    # uniform cavity
    boolean(front, prism("cav", rounded_rect(IN_X0, IN_Y0, IN_X1, IN_Y1, IN_R),
                         SEAM_Z - 0.5, CEIL_Z), "DIFFERENCE")

    # ---- internal ribs and stepped bosses (union) --------------------------
    adds = []
    rz0, rz1 = CEIL_Z - RIB_FRONT_H, CEIL_Z + 0.5
    for x in RIB_FRONT_V_FULL:
        adds.append(prism(f"rv{x}", [(x - RIB_T / 2, IN_Y0 - 0.5), (x + RIB_T / 2, IN_Y0 - 0.5),
                                     (x + RIB_T / 2, IN_Y1 + 0.5), (x - RIB_T / 2, IN_Y1 + 0.5)],
                          rz0, rz1))
    for y in RIB_FRONT_HX:
        adds.append(prism(f"rh{y}", [(IN_X0 - 0.5, y - RIB_T / 2), (IN_X1 + 0.5, y - RIB_T / 2),
                                     (IN_X1 + 0.5, y + RIB_T / 2), (IN_X0 - 0.5, y + RIB_T / 2)],
                          rz0, rz1))
    for x in RIB_FRONT_V_TOP:
        y_start = RIB_FRONT_HX[0] - RIB_T / 2
        adds.append(prism(f"rvt{x}", [(x - RIB_T / 2, y_start), (x + RIB_T / 2, y_start),
                                      (x + RIB_T / 2, IN_Y1 + 0.5), (x - RIB_T / 2, IN_Y1 + 0.5)],
                          rz0, rz1))
    for k in FRONT_BOSSES:
        hx, hy = HOLES[k]
        adds.append(prism("bs_lo_" + k, circle_pts(hx, hy, BOSS_LO_R), PCB_Z1 - 0.3, BOSS_STEP_Z))
        adds.append(prism("bs_hi_" + k, circle_pts(hx, hy, BOSS_HI_R), BOSS_STEP_Z - 0.2, CEIL_Z + 0.5))
    boolean(front, adds, "UNION")

    # ---- cuts ---------------------------------------------------------------
    cuts = []
    # screen recess (stepped)
    cuts.append(prism("scr_recess", rounded_rect(AA_CX - SCR_W / 2, AA_CY - SCR_H / 2,
                                                 AA_CX + SCR_W / 2, AA_CY + SCR_H / 2, SCR_R),
                      SCR_FLOOR, FF + 1.0))
    # narrow window with 45 deg inner chamfer, as one stacked cutter
    win_top = rounded_rect(AA_CX - WIN_W / 2, AA_CY - WIN_H / 2,
                           AA_CX + WIN_W / 2, AA_CY + WIN_H / 2, WIN_R)
    win_bot = rounded_rect(AA_CX - WIN_OPEN_W / 2, AA_CY - WIN_OPEN_H / 2,
                           AA_CX + WIN_OPEN_W / 2, AA_CY + WIN_OPEN_H / 2, WIN_OPEN_R)
    cuts.append(stack_loft("window", [(win_bot, CEIL_Z - 0.5),
                                      (win_bot, WIN_CH_BOT_Z),
                                      (win_top, WIN_CH_TOP_Z),
                                      (win_top, FF + 1.0)]))
    # status LED hole + countersink
    cuts.append(prism("led", circle_pts(LED_XY[0], LED_XY[1], LED_HOLE_R), CEIL_Z - 0.5, FF + 1.0))
    cuts.append(stack_loft("led_csk", [(circle_pts(LED_XY[0], LED_XY[1], LED_HOLE_R), FF - LED_CSK),
                                       (circle_pts(LED_XY[0], LED_XY[1], LED_HOLE_R + LED_CSK), FF),
                                       (circle_pts(LED_XY[0], LED_XY[1], LED_HOLE_R + LED_CSK), FF + 1.0)]))
    # button seats: shallow counterbore + lead-in + through hole + underside pocket
    for i, by in enumerate(BTN_Y):
        cuts.append(stack_loft(f"seat{i}", [
            (circle_pts(BTN_X, by, SEAT_R), SEAT_FLOOR - 0.3),
            (circle_pts(BTN_X, by, SEAT_R), FF - SEAT_LEAD),
            (circle_pts(BTN_X, by, SEAT_R + SEAT_LEAD), FF),
            (circle_pts(BTN_X, by, SEAT_R + SEAT_LEAD), FF + 1.0)]))
        cuts.append(prism(f"thru{i}", circle_pts(BTN_X, by, THRU_R), CEIL_Z - 0.5, SEAT_FLOOR + 0.02))
        cuts.append(prism(f"pocket{i}", circle_pts(BTN_X, by, POCKET_R), CEIL_Z - 0.5,
                          CEIL_Z + POCKET_DEPTH))
    # diagonal vent slots, equal pitch
    ca, sa = math.cos(VENT_ANGLE), math.sin(VENT_ANGLE)
    nrm = (-sa, ca)
    for i in range(VENT_COUNT):
        k = i - (VENT_COUNT - 1) / 2.0
        cx = VENT_CENTER[0] + k * VENT_PITCH * nrm[0]
        cy = VENT_CENTER[1] + k * VENT_PITCH * nrm[1]
        cuts.append(prism(f"vent{i}", capsule_pts(cx, cy, VENT_ANGLE, VENT_LEN, VENT_W, 12),
                          FF - VENT_DEPTH, FF + 1.0))
    # USB-C: outer lead-in step + inner aperture, open at the parting plane
    out_prof = rounded_rect(USB_CX - USB_OUT_W / 2, SEAM_Z - 0.8, USB_CX + USB_OUT_W / 2,
                            USB_OUT_TOP, (0, 0, USB_OUT_R, USB_OUT_R))
    in_prof = rounded_rect(USB_CX - USB_IN_W / 2, SEAM_Z - 0.8, USB_CX + USB_IN_W / 2,
                           USB_IN_TOP, (0, 0, USB_IN_R, USB_IN_R))
    cuts.append(prism_y("usb_out", out_prof, Y0 - 1.0, Y0 + USB_OUT_D))
    cuts.append(prism_y("usb_in", in_prof, Y0 - 1.0, IN_Y0 + 0.5))
    # heat-set insert bores with a lead-in chamfer
    for k in FRONT_BOSSES:
        hx, hy = HOLES[k]
        cuts.append(prism("bore_" + k, circle_pts(hx, hy, INSERT_R), PCB_Z1 - 0.4,
                          PCB_Z1 + INSERT_DEPTH))
        cuts.append(stack_loft("bore_lead_" + k, [
            (circle_pts(hx, hy, INSERT_R + 0.45), PCB_Z1 - 0.05),
            (circle_pts(hx, hy, INSERT_R), PCB_Z1 + 0.4)]))
    boolean(front, cuts, "DIFFERENCE")
    bevel(front, BEVEL_FINAL, segments=2, angle_deg=50.0)
    front.name = "front_shell"
    return front


def build_back_shell():
    back = outer_box("back")
    boolean(back, prism("above", [(-300, -300), (300, -300), (300, 300), (-300, 300)],
                        SEAM_Z, FF + 10.0), "DIFFERENCE")
    boolean(back, prism("cav", rounded_rect(IN_X0, IN_Y0, IN_X1, IN_Y1, IN_R),
                        FLOOR, SEAM_Z + 0.5), "DIFFERENCE")

    adds = []
    for k, (hx, hy) in HOLES.items():
        adds.append(prism("so_" + k, circle_pts(hx, hy, STANDOFF_R), FLOOR - 0.5, PCB_Z0))
    adds.append(prism("pin_H1", circle_pts(*HOLES["H1"], PIN_R, 40), PCB_Z0 - 0.2, PCB_Z1 + 0.2))
    for i, y in enumerate(RIB_BACK_Y):
        xa, xb = IN_X0 - 0.5, RIB_BACK_X1
        adds.append(prism(f"br{i}", [(xa, y - RIB_T / 2), (xb, y - RIB_T / 2),
                                     (xb, y + RIB_T / 2), (xa, y + RIB_T / 2)],
                          FLOOR - 0.5, FLOOR + RIB_BACK_H))
    boolean(back, adds, "UNION")

    cuts = []
    for k in FRONT_BOSSES:
        hx, hy = HOLES[k]
        cuts.append(prism("hole_" + k, circle_pts(hx, hy, SCREW_HOLE_R), -1.0, PCB_Z0 + 0.5))
        # stepped counterbore: dia 6.4 x 0.7 flat step, then 90 deg cone to M3 clearance
        cuts.append(prism("cstep_" + k, circle_pts(hx, hy, CSK_R0), -0.2, CSK_STEP_DEPTH))
        cuts.append(frustum("ccone_" + k, hx, hy, CSK_STEP_DEPTH,
                            CSK_STEP_DEPTH + (CSK_R0 - SCREW_HOLE_R), CSK_R0, SCREW_HOLE_R))
    boolean(back, cuts, "DIFFERENCE")
    bevel(back, BEVEL_FINAL, segments=2, angle_deg=50.0)
    back.name = "back_shell"
    return back


def build_button_cap():
    """Revolved button cap, local axis at origin, z=0 at the stem bottom."""
    prof = [
        (0.0, CAP_STEM_Z0),
        (CAP_STEM_R, CAP_STEM_Z0),
        (CAP_STEM_R, CAP_CONE_Z0),
        (CAP_FLANGE_R, CAP_FLANGE_Z0),
        (CAP_FLANGE_R, CAP_FLANGE_Z1),
        (CAP_NECK_R, CAP_FLANGE_Z1),
        (CAP_NECK_R, CAP_NECK_Z1 - 0.3),
        (CAP_HEAD_R, CAP_NECK_Z1),
        (CAP_HEAD_R, HEAD_SKIRT_Z),
    ]
    # rounded blend from the head skirt into the shallow spherical dome
    p0 = (CAP_HEAD_R, HEAD_SKIRT_Z)
    p1 = (CAP_HEAD_R, HEAD_SKIRT_Z + 0.24)
    p2 = (CAP_HEAD_R - 0.22, DOME_Z0 - 0.06)
    p3 = (DOME_R0, DOME_Z0)
    for i in range(1, 7):
        t = i / 6.0
        mt = 1.0 - t
        r = mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0]
        z = mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]
        prof.append((r, z))
    for i in range(1, 13):
        r = DOME_R0 * (1.0 - i / 12.0)
        prof.append((r, DOME_ZC + math.sqrt(DOME_RS ** 2 - r * r)))
    ob = revolve("button_cap", prof, seg=96)
    for v in ob.data.vertices:
        v.co.z -= CAP_STEM_Z0
    ob.data.update()
    return ob


def check_numbers():
    """Design-rule checks by arithmetic, run before any mesh is built."""
    checks = []

    def chk(name, cond, detail):
        checks.append((name, bool(cond), detail))
        if not cond:
            raise AssertionError(f"design check failed: {name}: {detail}")

    # board and module fit inside the uniform cavity
    chk("board X clearance", IN_X0 <= 0 and IN_X1 - 45.0 >= 0.3, f"inner {IN_X0}..{IN_X1}")
    chk("board Y clearance", IN_Y0 <= 0 and IN_Y1 - 60.0 >= 0.3, f"inner {IN_Y0}..{IN_Y1}")
    chk("module in cavity X", MOD_X0 - IN_X0 >= 0.3 and IN_X1 - MOD_X1 >= 0.3,
        f"module {MOD_X0:.2f}..{MOD_X1:.2f}")
    chk("module in cavity Y", MOD_Y0 - IN_Y0 >= 0.3 and IN_Y1 - MOD_Y1 >= 0.3,
        f"module {MOD_Y0:.2f}..{MOD_Y1:.2f}")
    chk("ceiling over glass", 0.25 <= CEIL_Z - MOD_Z_GLASS <= 0.7,
        f"gap {CEIL_Z - MOD_Z_GLASS:.2f} mm (optional foam pad)")
    pin_top = PCB_Z1 + 8.5
    chk("ceiling over header pins", CEIL_Z - pin_top >= 4.0, f"gap {CEIL_Z - pin_top:.2f}")
    # screen recess / window
    chk("window margins to active area", (WIN_W - MOD_AA_W) / 2 >= 0.6 and (WIN_H - MOD_AA_H) / 2 >= 0.6,
        f"{(WIN_W - MOD_AA_W) / 2:.2f} / {(WIN_H - MOD_AA_H) / 2:.2f} mm")
    chk("chamfer opening inside glass", WIN_OPEN_W <= MOD_GLASS_W and WIN_OPEN_H <= MOD_GLASS_H,
        f"{WIN_OPEN_W} x {WIN_OPEN_H} vs glass {MOD_GLASS_W} x {MOD_GLASS_H}")
    chk("recess leaves plate", SCR_FLOOR - CEIL_Z >= 1.0, f"{SCR_FLOOR - CEIL_Z:.2f} mm")
    chk("recess inside front face", AA_CX - SCR_W / 2 > IN_X0 and AA_CX + SCR_W / 2 < IN_X1,
        f"X {AA_CX - SCR_W / 2:.2f}..{AA_CX + SCR_W / 2:.2f}")
    # buttons
    chk("seat above cavity plate", SEAT_FLOOR - CEIL_Z >= 1.2, f"{SEAT_FLOOR - CEIL_Z:.2f} mm")
    chk("cap head clears hole", CAP_HEAD_R <= THRU_R - 0.15, f"{CAP_HEAD_R} vs {THRU_R}")
    chk("cap neck clears hole", CAP_NECK_R <= THRU_R - 0.3, f"{CAP_NECK_R} vs {THRU_R}")
    chk("cap flange in pocket", CAP_FLANGE_R <= POCKET_R - 0.15, f"{CAP_FLANGE_R} vs {POCKET_R}")
    chk("cap flange retained", CAP_FLANGE_R > THRU_R, f"{CAP_FLANGE_R} > {THRU_R}")
    chk("cap head clears seat", CAP_HEAD_R <= SEAT_R - 1.5, f"{CAP_HEAD_R} vs {SEAT_R}")
    chk("cap free play", 0.2 <= CAP_STEM_Z0 - ACT_Z <= 0.4, f"{CAP_STEM_Z0 - ACT_Z:.2f} mm")
    chk("cap stem above actuator", CAP_STEM_Z0 >= ACT_Z, f"{CAP_STEM_Z0}")
    chk("cap seat travel", SEAT_DEPTH >= 0.5, f"{SEAT_DEPTH} mm recess")
    chk("cap protrusion", 0.5 <= DOME_APEX - FF <= 1.2, f"{DOME_APEX - FF:.2f} mm")
    chk("cap flange rests in pocket", abs(CAP_FLANGE_Z1 - (CEIL_Z + POCKET_DEPTH)) < 1e-6,
        f"{CAP_FLANGE_Z1} == {CEIL_Z + POCKET_DEPTH}")
    # ribs: clear of module, buttons, bosses and the PCB
    rib_front_bot = CEIL_Z - RIB_FRONT_H
    chk("front ribs above headers", rib_front_bot - pin_top >= 3.0, f"gap {rib_front_bot - pin_top:.2f}")
    for x in RIB_FRONT_V_FULL:
        chk(f"front rib X={x} clear of module", x - RIB_T / 2 > MOD_X1 + 0.5,
            f"{x - RIB_T / 2:.2f} > {MOD_X1:.2f}")
        for by in BTN_Y:
            gap = abs(x - BTN_X) - RIB_T / 2 - (SEAT_R + SEAT_LEAD)
            chk(f"front rib X={x} clear of button Y={by}", gap >= 1.5, f"gap {gap:.2f}")
    for y in RIB_FRONT_HX:
        if y < MOD_Y1 + 4.0:
            chk(f"front rib Y={y} clear of module", y - RIB_T / 2 > MOD_Y1 + 0.5,
                f"{y - RIB_T / 2:.2f} > {MOD_Y1:.2f}")
        for by in BTN_Y:
            gap = abs(y - by) - RIB_T / 2 - (SEAT_R + SEAT_LEAD)
            chk(f"front rib Y={y} clear of button Y={by}", gap >= 1.5, f"gap {gap:.2f}")
    chk("back ribs clear of PCB edge", RIB_BACK_X1 <= -0.4, f"X <= {RIB_BACK_X1}")
    chk("back ribs below module", FLOOR + RIB_BACK_H <= MOD_Z_PCB0 - 5.0,
        f"top {FLOOR + RIB_BACK_H:.1f}")
    # vents on the open forehead deck
    for i in range(VENT_COUNT):
        k = i - (VENT_COUNT - 1) / 2.0
        cx = VENT_CENTER[0] + k * VENT_PITCH * (-math.sin(VENT_ANGLE))
        cy = VENT_CENTER[1] + k * VENT_PITCH * math.cos(VENT_ANGLE)
        vpts = capsule_pts(cx, cy, VENT_ANGLE, VENT_LEN, VENT_W, 12)
        vxs = [p[0] for p in vpts]
        vys = [p[1] for p in vpts]
        chk(f"vent {i} inside deck", min(vxs) > X0 + 8.0 and max(vxs) < X1 - 12.0 and
            min(vys) > AA_CY + SCR_H / 2 + 3.0 and max(vys) < Y1 - 6.0,
            f"X {min(vxs):.1f}..{max(vxs):.1f}, Y {min(vys):.1f}..{max(vys):.1f}")
        for by in BTN_Y:
            dx = max(min(vxs) - BTN_X, BTN_X - max(vxs), 0.0)
            dy = max(min(vys) - by, by - max(vys), 0.0)
            chk(f"vent {i} clear of button Y={by}", math.hypot(dx, dy) >= SEAT_R + SEAT_LEAD + 2.0,
                f"dist {math.hypot(dx, dy):.1f}")
    chk("vent depth leaves plate", (FF - VENT_DEPTH) - CEIL_Z >= 1.0,
        f"{FF - VENT_DEPTH - CEIL_Z:.2f} mm")
    # fastener stack: DIN 965 M3x10 from the back
    screw_tip = CSK_STEP_DEPTH + 10.0
    insert_top = PCB_Z1 + INSERT_DEPTH
    engagement = min(screw_tip, insert_top) - PCB_Z1
    chk("screw engagement", 3.5 <= engagement <= INSERT_DEPTH, f"{engagement:.2f} mm of 5 mm insert")
    chk("boss wall upper", BOSS_HI_R - INSERT_R >= 1.0, f"{BOSS_HI_R - INSERT_R:.2f} mm")
    chk("boss wall step", BOSS_LO_R - BOSS_HI_R >= 0.5, f"{BOSS_LO_R - BOSS_HI_R:.2f} mm")
    chk("screw hole radius", SCREW_HOLE_R <= 1.7, f"{SCREW_HOLE_R}")
    # USB-C opening
    chk("usb inner covers overmold", USB_IN_W >= 12.2 and USB_IN_TOP >= PCB_Z1 + 1.65 + 3.3,
        f"{USB_IN_W} x top {USB_IN_TOP}")
    chk("usb step wider than aperture", USB_OUT_W > USB_IN_W and USB_OUT_TOP > USB_IN_TOP,
        f"{USB_OUT_W} x {USB_OUT_TOP}")
    chk("usb opening above back sill", SEAM_Z < PCB_Z1 + 1.65 - 3.0 + 0.4, f"sill {SEAM_Z}")
    return checks


# ----------------------------------------------------------------------------
# Render-scene helpers (stand-in PCB, module, components, materials)
# ----------------------------------------------------------------------------

def make_mat(name, color, rough=0.5, metal=0.0, emission=None, emit_strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emission:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_strength
    return mat


def box(name, x0, y0, z0, x1, y1, z1, mat, bevel_w=0.0):
    ob = prism(name, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)
    if bevel_w > 0:
        bevel(ob, bevel_w, 3, 40.0)
    ob.data.materials.append(mat)
    return ob


def build_pcb_assembly():
    """Simplified but dimensionally true PCB + OLED module + parts for renders."""
    objs = []
    m_pcb = make_mat("PCB_black", (0.01, 0.011, 0.014), 0.3)
    m_modpcb = make_mat("Module_blue", (0.01, 0.04, 0.24), 0.32)
    m_glass = make_mat("OLED_glass", (0.004, 0.004, 0.006), 0.08)
    m_chip = make_mat("Chip_black", (0.02, 0.02, 0.022), 0.45)
    m_metal = make_mat("Metal", (0.72, 0.72, 0.75), 0.28, 1.0)
    m_gold = make_mat("Gold", (0.85, 0.6, 0.18), 0.3, 1.0)
    m_plastic = make_mat("Header_plastic", (0.025, 0.025, 0.03), 0.5)
    m_smd = make_mat("SMD_tan", (0.45, 0.32, 0.18), 0.5)
    m_cap = make_mat("SMD_cap", (0.35, 0.28, 0.18), 0.5)
    m_led = make_mat("LED", (0.9, 0.85, 0.8), 0.2, emission=(1.0, 0.25, 0.12), emit_strength=22.0)

    objs.append(box("pcb", 0, 0, PCB_Z0, 45.0, 60.0, PCB_Z1, m_pcb, 0.3))

    objs.append(box("j4_socket", 2.73, 28.73, PCB_Z1, 12.89, 31.27, PCB_Z1 + SOCKET_H, m_plastic, 0.25))
    objs.append(box("mod_hdr", 2.73, 28.73, PCB_Z1 + SOCKET_H, 12.89, 31.27,
                    PCB_Z1 + SOCKET_H + MOD_HDR_H, m_plastic, 0.2))
    objs.append(box("mod_pcb", MOD_X0, MOD_Y0, MOD_Z_PCB0, MOD_X1, MOD_Y1, MOD_Z_PCB1, m_modpcb, 0.25))
    gx0, gx1 = AA_CX - MOD_GLASS_W / 2, AA_CX + MOD_GLASS_W / 2
    objs.append(box("mod_glass", gx0, GLASS_Y0, MOD_Z_PCB1, gx1, GLASS_Y1, MOD_Z_GLASS, m_glass, 0.3))

    aa = box("oled_aa", -MOD_AA_W / 2, -MOD_AA_H / 2, 0, MOD_AA_W / 2, MOD_AA_H / 2, 0.05, m_glass, 0)
    aa.location = (AA_CX, AA_CY, MOD_Z_GLASS + 0.01)
    tex_path = os.path.join(HERE, "assets", "screen_ui.png")
    m_screen = make_mat("OLED_screen", (0, 0, 0), 0.2)
    nt = m_screen.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(tex_path)
    tex.interpolation = "Cubic"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 6.0
    bsdf.inputs["Base Color"].default_value = (0, 0, 0, 1)
    aa.data.materials.clear()
    aa.data.materials.append(m_screen)
    uv = aa.data.uv_layers.new(name="UVMap")
    for poly in aa.data.polygons:
        for li in poly.loop_indices:
            co = aa.data.vertices[aa.data.loops[li].vertex_index].co
            uv.data[li].uv = ((co.x + MOD_AA_W / 2) / MOD_AA_W, (co.y + MOD_AA_H / 2) / MOD_AA_H)
    objs.append(aa)

    objs.append(box("u2", 19.0, 32.5, PCB_Z1, 28.0, 39.5, PCB_Z1 + 1.05, m_chip, 0.2))
    objs.append(box("u1", 28.2, 13.0, PCB_Z1, 31.8, 19.6, PCB_Z1 + 1.65, m_chip, 0.25))
    objs.append(box("u1_tab", 28.8, 12.2, PCB_Z1, 31.2, 13.4, PCB_Z1 + 0.4, m_metal, 0.1))
    objs.append(box("y1", 19.75, 27.8, PCB_Z1, 22.65, 31.0, PCB_Z1 + 0.8, m_metal, 0.15))
    objs.append(box("d1", 19.2, 11.1, PCB_Z1, 20.8, 11.9, PCB_Z1 + 0.55, m_led, 0.12))
    objs.append(box("usbc", 23.53, 0.07, PCB_Z1, 32.47, 8.9, PCB_Z1 + 3.3, m_metal, 0.45))

    for name, px0, px1, py in (("j3", 13.73, 26.43, 55.0), ("j6", 27.73, 40.43, 52.6),
                               ("j2", 12.53, 17.61, 44.5), ("j5", 12.73, 20.35, 5.0)):
        objs.append(box(name + "_bar", px0, py - 1.27, PCB_Z1, px1, py + 1.27, PCB_Z1 + 2.5, m_plastic, 0.18))
        n = 5 if name in ("j3", "j6") else (3 if name == "j5" else 2)
        start = {"j3": 15.0, "j6": 29.0, "j2": 13.8, "j5": 14.0}[name]
        for i in range(n):
            px = start + 2.54 * i
            objs.append(box(f"{name}_pin{i}", px - 0.32, py - 0.32, PCB_Z1 + 2.5,
                            px + 0.32, py + 0.32, PCB_Z1 + 8.5, m_gold, 0.0))

    smd = [(15.0, 20.0, 1.6, 0.8, m_smd), (18.4, 34.4, 1.6, 0.8, m_smd), (13.2, 35.1, 2.0, 1.25, m_cap),
           (21.3, 25.0, 2.0, 1.25, m_cap), (23.9, 30.0, 3.6, 1.6, m_chip), (42.5, 31.0, 2.0, 1.25, m_cap),
           (10.6, 30.0, 2.0, 1.25, m_cap), (36.7, 16.9, 1.6, 0.8, m_smd), (34.5, 6.0, 1.6, 0.8, m_smd),
           (34.5, 9.5, 1.6, 0.8, m_smd), (43.0, 19.8, 1.6, 0.8, m_cap), (38.6, 30.6, 1.6, 0.8, m_cap)]
    for i, (bx, by, sx, sy, mat) in enumerate(smd):
        cx, cy = by, bx
        objs.append(box(f"smd{i}", cx - sx / 2, cy - sy / 2, PCB_Z1, cx + sx / 2, cy + sy / 2,
                        PCB_Z1 + 0.55, mat, 0.1))

    for i, bx in enumerate(BTN_Y):
        by = BTN_X
        objs.append(box(f"sw{i}", by - 3.0, bx - 3.0, PCB_Z1, by + 3.0, bx + 3.0, PCB_Z1 + 3.5, m_chip, 0.25))
        act = prism(f"act{i}", circle_pts(by, bx, 1.75, 32), PCB_Z1 + 3.5, ACT_Z)
        act.data.materials.append(m_metal)
        objs.append(act)
    return objs


# ----------------------------------------------------------------------------
# Validation, export, render
# ----------------------------------------------------------------------------

def export_stl(ob, path, offset=(0.0, 0.0, 0.0)):
    """Export a copy shifted so the part sits on z=0 at the origin."""
    d = ob.copy()
    d.data = ob.data.copy()
    d.location = (0, 0, 0)
    for v in d.data.vertices:
        v.co.x -= offset[0]
        v.co.y -= offset[1]
        v.co.z -= offset[2]
    d.data.update()
    bpy.context.scene.collection.objects.link(d)
    bpy.ops.object.select_all(action="DESELECT")
    d.select_set(True)
    bpy.context.view_layer.objects.active = d
    bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True,
                          global_scale=1.0, apply_modifiers=True, ascii_format=False)
    bpy.data.objects.remove(d, do_unlink=True)


def look_at(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def add_camera(name, loc, target, lens=60.0, ortho=None):
    cam_data = bpy.data.cameras.new(name)
    cam = bpy.data.objects.new(name, cam_data)
    bpy.context.scene.collection.objects.link(cam)
    cam.location = loc
    if ortho:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho
    else:
        cam_data.lens = lens
    cam_data.clip_start = 1.0
    cam_data.clip_end = 5000.0
    look_at(cam, target)
    return cam


def add_area_light(name, loc, target, power, size, color=(1, 1, 1)):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = power
    ld.size = size
    ld.color = color
    ob = bpy.data.objects.new(name, ld)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    look_at(ob, target)
    return ob


def setup_render(samples=128, res=(1400, 1050)):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.device = "GPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type in ("OPTIX", "CUDA")
    except Exception as e:
        print("GPU setup failed, CPU fallback:", e)
        scene.cycles.device = "CPU"
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.62, 0.66, 0.72, 1.0)
    bg.inputs["Strength"].default_value = 0.35


def render_to(cam, path):
    scene = bpy.context.scene
    scene.camera = cam
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("rendered", path)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    do_render = "--no-render" not in argv

    checks = check_numbers()
    print("=== design checks ===")
    for n, ok, d in checks:
        print(f"  [{'OK' if ok else 'FAIL'}] {n}: {d}")

    wipe_scene()
    os.makedirs(STL_DIR, exist_ok=True)
    os.makedirs(RENDER_DIR, exist_ok=True)

    print("=== building shells ===")
    front = build_front_shell()
    back = build_back_shell()
    cap = build_button_cap()

    report = {}
    for ob in (front, back, cap):
        st = mesh_stats(ob)
        report[ob.name] = st
        print(f"  {ob.name}: {st}")
        assert st["open_edges"] == 0, f"{ob.name} has open edges"
        assert st["non_manifold_verts"] == 0, f"{ob.name} non-manifold verts"
        assert st["components"] == 1, f"{ob.name} has {st['components']} shells"
        assert st["volume_cm3"] > 0, f"{ob.name} inverted normals"

    export_stl(front, os.path.join(STL_DIR, "front_shell.stl"), offset=(0.0, 0.0, SEAM_Z))
    export_stl(back, os.path.join(STL_DIR, "back_shell.stl"))
    export_stl(cap, os.path.join(STL_DIR, "button_cap.stl"))
    with open(os.path.join(HERE, "validation.json"), "w", encoding="utf-8") as f:
        json.dump({"checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
                   "meshes": report}, f, indent=2, ensure_ascii=False)

    if not do_render:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "enclosure.blend"))
        return

    # ---- render scene --------------------------------------------------------
    m_body = make_mat("Body_charcoal", (0.016, 0.018, 0.024), 0.5)
    m_accent = make_mat("Cap_orange", (0.8, 0.14, 0.02), 0.42)
    m_reset = make_mat("Cap_gray", (0.6, 0.61, 0.62), 0.42)
    m_floor = make_mat("Floor", (0.42, 0.44, 0.47), 0.72)
    m_cut = make_mat("Cut_face", (0.95, 0.28, 0.05), 0.6)

    front.data.materials.clear(); front.data.materials.append(m_body)
    back.data.materials.clear(); back.data.materials.append(m_body)
    cap.data.materials.clear(); cap.data.materials.append(m_accent)

    all_pcb = build_pcb_assembly()

    caps = [cap]
    cap.location = (BTN_X, BTN_Y[0], CAP_STEM_Z0)
    cap.name = "cap_0"
    for i in (1, 2):
        c = cap.copy()
        c.data = cap.data.copy()
        bpy.context.scene.collection.objects.link(c)
        c.location = (BTN_X, BTN_Y[i], CAP_STEM_Z0)
        c.name = f"cap_{i}"
        caps.append(c)
    caps[0].data.materials.clear(); caps[0].data.materials.append(m_reset)
    for c in caps[1:]:
        c.data.materials.clear(); c.data.materials.append(m_accent)

    for ob in [front, back] + caps:
        ob.data.set_sharp_from_angle(angle=math.radians(16))

    floor = prism("floor", [(-400, -400), (400, -400), (400, 400), (-400, 400)], -1.0, 0.0)
    floor.data.materials.append(m_floor)

    setup_render(samples=128)

    target = (19.5, 30.0, 9.0)
    add_area_light("key", (85, -75, 150), target, 380000, 95, (1.0, 0.97, 0.93))
    add_area_light("fill", (-90, -30, 95), target, 110000, 130, (0.82, 0.88, 1.0))
    add_area_light("rim", (20, 130, 135), target, 300000, 90, (0.95, 0.97, 1.0))

    cam_hero = add_camera("cam_hero", (80, -82, 128), (19.0, 27.5, 8.0), lens=68)
    render_to(cam_hero, os.path.join(RENDER_DIR, "hero.png"))

    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 1050, 1250
    cam_top = add_camera("cam_top", (19.55, 30.05, 230), (19.55, 30.05, 0), ortho=77)
    cam_top.rotation_euler = (0, 0, 0)
    render_to(cam_top, os.path.join(RENDER_DIR, "top.png"))
    scene.render.resolution_x, scene.render.resolution_y = 1400, 1050

    # close-up: screen recess, vents, button seats
    cam_detail = add_camera("cam_detail", (44, -6, 96), (17.5, 28.0, 21.0), lens=62)
    render_to(cam_detail, os.path.join(RENDER_DIR, "detail.png"))

    # ---- exploded view -------------------------------------------------------
    dz_pcb, dz_caps, dz_front = 40.0, 68.0, 98.0
    for ob in all_pcb:
        ob.location.z += dz_pcb
    for c in caps:
        c.location.z += dz_caps
    front.location.z += dz_front
    bpy.context.view_layer.update()
    floor.hide_render = True
    add_area_light("key2", (85, -90, 250), (19.5, 30, 72), 700000, 130)
    add_area_light("fill2", (-100, 0, 180), (19.5, 30, 72), 260000, 150, (0.82, 0.88, 1.0))
    cam_exp = add_camera("cam_exploded", (112, -150, 215), (19.5, 30, 58), lens=68)
    scene.render.resolution_x, scene.render.resolution_y = 1200, 1400
    render_to(cam_exp, os.path.join(RENDER_DIR, "exploded.png"))
    scene.render.resolution_x, scene.render.resolution_y = 1400, 1050

    # ---- interior view: front shell flipped open-side up --------------------
    front.location.z = 0.0
    for c in caps:
        c.location.z -= dz_caps
    for ob in all_pcb:
        ob.location.z -= dz_pcb
    bpy.context.view_layer.update()

    y_sum = Y0 + Y1
    inner_view = front.copy()
    inner_view.data = front.data.copy()
    inner_view.location = (0.0, 0.0, 0.0)
    for v in inner_view.data.vertices:
        v.co.y = y_sum - v.co.y
        v.co.z = FF - v.co.z
    inner_view.data.update()
    bpy.context.scene.collection.objects.link(inner_view)
    hidden_all = [front, back] + caps + all_pcb
    for o in hidden_all:
        o.hide_render = True
    add_area_light("key3", (70, -70, 150), (19.5, 30, 8), 420000, 110, (1.0, 0.97, 0.93))
    add_area_light("fill3", (-80, 20, 110), (19.5, 30, 8), 150000, 130, (0.82, 0.88, 1.0))
    cam_int = add_camera("cam_interior", (74, -78, 118), (19.5, 30.0, 6), lens=62)
    render_to(cam_int, os.path.join(RENDER_DIR, "interior.png"))
    bpy.data.objects.remove(inner_view, do_unlink=True)
    for o in hidden_all:
        o.hide_render = False
    bpy.context.view_layer.update()

    # ---- section renders -----------------------------------------------------
    floor.hide_render = True

    def make_section(axis, plane):
        srcs = [front, back] + caps + all_pcb
        dups = []
        for ob in srcs:
            d = ob.copy(); d.data = ob.data.copy()
            d.location = ob.location.copy()
            d.rotation_euler = ob.rotation_euler.copy()
            d.scale = ob.scale.copy()
            bpy.context.scene.collection.objects.link(d)
            dups.append(d)
        if axis == "Y":
            xa, ya, xb, yb = -300.0, plane, 300.0, 300.0
        else:
            xa, ya, xb, yb = plane, -300.0, 300.0, 300.0
        keep = []
        for d, src in zip(dups, srcs):
            cutter = prism("cut", [(xa, ya), (xb, ya), (xb, yb), (xa, yb)], -100.0, 200.0)
            m = d.modifiers.new("cut", "BOOLEAN")
            m.operation = "DIFFERENCE"
            m.solver = "EXACT"
            m.object = cutter
            with bpy.context.temp_override(object=d, active_object=d, selected_editable_objects=[d]):
                bpy.ops.object.modifier_apply(modifier=m.name)
            bpy.data.objects.remove(cutter, do_unlink=True)
            if len(d.data.polygons) == 0:
                bpy.data.objects.remove(d, do_unlink=True)
                continue
            d.data.materials.clear()
            for mm in src.data.materials:
                d.data.materials.append(mm)
            d.data.materials.append(m_cut)
            cut_idx = len(d.data.materials) - 1
            for poly in d.data.polygons:
                c = poly.center
                if poly.material_index == 0 and ((axis == "Y" and abs(c.y - plane) < 0.02) or
                                                 (axis == "X" and abs(c.x - plane) < 0.02)):
                    poly.material_index = cut_idx
            d.data.set_sharp_from_angle(angle=math.radians(16))
            keep.append(d)
        return keep

    to_hide = [front, back] + caps + all_pcb
    for axis, plane, tag, cam_loc, cam_tgt, lens in (
        ("Y", AA_CY, "section_screen", (34, 136, 88), (18, 20.77, 11), 50),
        ("X", BTN_X, "section_button", (198, 30, 98), (40.25, 30.0, 11), 64),
    ):
        dups = make_section(axis, plane)
        for o in to_hide:
            o.hide_render = True
        cam_s = add_camera("cam_" + tag, cam_loc, cam_tgt, lens=lens)
        render_to(cam_s, os.path.join(RENDER_DIR, tag + ".png"))
        for d in dups:
            bpy.data.objects.remove(d, do_unlink=True)
        for o in to_hide:
            o.hide_render = False

    floor.hide_render = False
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "enclosure.blend"))
    print("saved enclosure.blend")


if __name__ == "__main__":
    main()
