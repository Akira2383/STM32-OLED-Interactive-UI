"""Generate a KiCad 8 project for the STM32 OLED UI board.

Writes STM32_OLED_UI.kicad_pro / .kicad_sch / .kicad_pcb under ../kicad.
Symbols and footprints come from the official KiCad 8.0.9 libraries cached in
../libcache; they are embedded so the project is self-contained.
"""

import copy
import json
import math
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_sexp as ks

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'libcache')
OUT = os.path.join(ROOT, 'kicad')
PROJECT = 'STM32_OLED_UI'

SYM_FILES = {
    'Device': 'Device.kicad_sym',
    'Connector': 'Connector.kicad_sym',
    'Regulator_Linear': 'Regulator_Linear.kicad_sym',
    'Switch': 'Switch.kicad_sym',
    'MCU_ST_STM32F1': 'MCU_ST_STM32F1.kicad_sym',
}

FP_FILES = {
    'Package_QFP:LQFP-48_7x7mm_P0.5mm': 'fp_LQFP-48_7x7mm_P0.5mm.kicad_mod.kicad_mod',
    'Package_TO_SOT_SMD:SOT-223-3_TabPin2': 'fp_SOT-223-3_TabPin2.kicad_mod.kicad_mod',
    'Resistor_SMD:R_0603_1608Metric': 'fp_R_0603_1608Metric.kicad_mod.kicad_mod',
    'Capacitor_SMD:C_0603_1608Metric': 'fp_C_0603_1608Metric.kicad_mod.kicad_mod',
    'Capacitor_SMD:C_0805_2012Metric': 'fp_C_0805_2012Metric.kicad_mod.kicad_mod',
    'LED_SMD:LED_0603_1608Metric': 'fp_LED_0603_1608Metric.kicad_mod.kicad_mod',
    'Diode_SMD:D_SOD-123': 'fp_D_SOD-123.kicad_mod.kicad_mod',
    'Fuse:Fuse_0805_2012Metric': 'fp_Fuse_0805_2012Metric.kicad_mod.kicad_mod',
    'Inductor_SMD:L_0603_1608Metric': 'fp_L_0603_1608Metric.kicad_mod.kicad_mod',
    'Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm': 'fp_Crystal_SMD_3225-4Pin_3.2x2.5mm.kicad_mod.kicad_mod',
    'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12': 'fp_USB_C_Receptacle_HRO_TYPE-C-31-M-12.kicad_mod.kicad_mod',
    'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical': 'fp_PinHeader_1x02_P2.54mm_Vertical.kicad_mod.kicad_mod',
    'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical': 'fp_PinHeader_1x03_P2.54mm_Vertical.kicad_mod.kicad_mod',
    'Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical': 'fp_PinHeader_1x05_P2.54mm_Vertical.kicad_mod.kicad_mod',
    'Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical': 'fp_PinSocket_1x04_P2.54mm_Vertical.kicad_mod.kicad_mod',
    'Button_Switch_THT:SW_PUSH_6mm_H5mm': 'fp_SW_PUSH_6mm_H5mm.kicad_mod.kicad_mod',
    'MountingHole:MountingHole_3.2mm_M3': 'fp_MountingHole_3.2mm_M3.kicad_mod.kicad_mod',
}

NC = {
    'J1': {'A6', 'A7', 'A8', 'B6', 'B7', 'B8'},
    'U2': {'2', '3', '4', '14', '17', '18', '19', '21', '22', '25', '26',
           '27', '28', '29', '30', '31', '32', '33', '38', '39', '40', '41',
           '45', '46'},
}

GND = 'GND'
P3V3 = '+3V3'


def C(ref, value, sym, fp, nets, sch, pcb, fp_ref=None):
    return dict(ref=ref, value=value, sym=sym, fp=fp, nets=nets,
                sch=sch, pcb=pcb, fp_ref=fp_ref or ref)


R0603 = 'Resistor_SMD:R_0603_1608Metric'
C0603 = 'Capacitor_SMD:C_0603_1608Metric'
C0805 = 'Capacitor_SMD:C_0805_2012Metric'

PARTS = [
    # ---- USB-C input and 3V3 regulator ----
    C('J1', 'USB-C 5V', 'Connector:USB_C_Receptacle_USB2.0_16P',
      'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12',
      {'A1': GND, 'A12': GND, 'B1': GND, 'B12': GND, 'S1': GND,
       'A4': 'VBUS', 'A9': 'VBUS', 'B4': 'VBUS', 'B9': 'VBUS',
       'A5': 'CC1', 'B5': 'CC2'},
      sch=(60, 60, 0), pcb=(5.2, 30, 90)),
    C('F1', '0.5A', 'Device:Polyfuse', 'Fuse:Fuse_0805_2012Metric',
      {'1': 'VBUS', '2': 'VBUS_F'}, sch=(110, 55, 90), pcb=(11.5, 30, 0)),
    C('C1', '10uF', 'Device:C', C0805,
      {'1': 'VBUS_F', '2': GND}, sch=(110, 75, 90), pcb=(11.5, 33.5, 0)),
    C('U1', 'AMS1117-3.3', 'Regulator_Linear:AMS1117-3.3',
      'Package_TO_SOT_SMD:SOT-223-3_TabPin2',
      {'3': 'VBUS_F', '1': GND, '2': '+3V3_REG'},
      sch=(120, 95, 0), pcb=(18, 28, 0)),
    C('C2', '10uF', 'Device:C', C0805,
      {'1': '+3V3_REG', '2': GND}, sch=(140, 80, 90), pcb=(18, 33, 0)),
    C('D2', 'SS14', 'Device:D_Schottky', 'Diode_SMD:D_SOD-123',
      {'2': '+3V3_REG', '1': P3V3}, sch=(150, 100, 0), pcb=(25, 26.5, 0)),
    C('C3', '100nF', 'Device:C', C0603,
      {'1': P3V3, '2': GND}, sch=(165, 85, 90), pcb=(29, 31, 0)),
    C('R1', '5.1k', 'Device:R', R0603,
      {'1': 'CC1', '2': GND}, sch=(85, 105, 90), pcb=(8.5, 37, 0)),
    C('R2', '5.1k', 'Device:R', R0603,
      {'1': 'CC2', '2': GND}, sch=(85, 120, 90), pcb=(8.5, 22, 0)),
    C('D1', 'PWR', 'Device:LED', 'LED_SMD:LED_0603_1608Metric',
      {'2': 'LED_A', '1': GND}, sch=(60, 125, 0), pcb=(8, 17, 0)),
    C('R3', '1k', 'Device:R', R0603,
      {'1': P3V3, '2': 'LED_A'}, sch=(40, 125, 90), pcb=(13, 17, 0)),

    # ---- MCU, clock, reset, boot, decoupling ----
    C('U2', 'STM32F103C8T6', 'MCU_ST_STM32F1:STM32F103C8Tx',
      'Package_QFP:LQFP-48_7x7mm_P0.5mm',
      {'1': P3V3, '5': 'XTAL_IN', '6': 'XTAL_OUT', '7': 'NRST',
       '8': GND, '9': 'VDDA', '10': 'AIN', '11': 'KEY_NEXT',
       '12': 'KEY_ENTER', '13': 'SPARE_PA3', '15': 'SPARE_PA5',
       '16': 'SPARE_PA6', '20': 'BOOT1', '23': GND, '24': P3V3,
       '34': 'SWDIO', '35': GND, '36': P3V3, '37': 'SWCLK',
       '42': 'OLED_SCL', '43': 'OLED_SDA', '44': 'BOOT0',
       '47': GND, '48': P3V3},
      sch=(235, 150, 0), pcb=(36, 23, 0)),
    C('Y1', '8MHz', 'Device:Crystal_GND24',
      'Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm',
      {'1': 'XTAL_IN', '2': GND, '3': 'XTAL_OUT', '4': GND},
      sch=(170, 175, 0), pcb=(28, 20.5, 0)),
    C('C11', '20pF', 'Device:C', C0603,
      {'1': 'XTAL_IN', '2': GND}, sch=(170, 195, 90), pcb=(27, 17, 0)),
    C('C12', '20pF', 'Device:C', C0603,
      {'1': 'XTAL_OUT', '2': GND}, sch=(170, 155, 90), pcb=(27, 24, 0)),
    C('R4', '10k', 'Device:R', R0603,
      {'1': P3V3, '2': 'NRST'}, sch=(290, 105, 90), pcb=(17, 35, 0)),
    C('C13', '100nF', 'Device:C', C0603,
      {'1': 'NRST', '2': GND}, sch=(305, 105, 90), pcb=(22, 34.5, 0)),
    C('SW1', 'RESET', 'Switch:SW_Push', 'Button_Switch_THT:SW_PUSH_6mm_H5mm',
      {'1': 'NRST', '2': GND}, sch=(305, 120, 0), pcb=(17, 38.2, 0)),
    C('R5', '10k', 'Device:R', R0603,
      {'1': 'BOOT0', '2': GND}, sch=(290, 130, 90), pcb=(29, 35, 0)),
    C('J2', 'BOOT0', 'Connector:Conn_01x02_Pin',
      'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical',
      {'1': 'BOOT0', '2': P3V3}, sch=(290, 145, 0), pcb=(25.5, 30.5, 0)),
    C('C4', '100nF', 'Device:C', C0603,
      {'1': P3V3, '2': GND}, sch=(175, 225, 90), pcb=(34, 30, 0)),
    C('C5', '100nF', 'Device:C', C0603,
      {'1': P3V3, '2': GND}, sch=(190, 225, 90), pcb=(38, 30, 0)),
    C('C6', '100nF', 'Device:C', C0603,
      {'1': P3V3, '2': GND}, sch=(285, 205, 90), pcb=(44, 24, 0)),
    C('C7', '100nF', 'Device:C', C0603,
      {'1': P3V3, '2': GND}, sch=(285, 185, 90), pcb=(31, 14, 0)),
    C('C8', '4.7uF', 'Device:C', C0805,
      {'1': P3V3, '2': GND}, sch=(205, 225, 90), pcb=(36, 32, 0)),
    C('FB1', '600R@100MHz', 'Device:FerriteBead', 'Inductor_SMD:L_0603_1608Metric',
      {'1': P3V3, '2': 'VDDA'}, sch=(185, 245, 90), pcb=(27, 11, 0)),
    C('C9', '100nF', 'Device:C', C0603,
      {'1': 'VDDA', '2': GND}, sch=(200, 245, 90), pcb=(23, 11, 0)),
    C('C10', '1uF', 'Device:C', C0603,
      {'1': 'VDDA', '2': GND}, sch=(215, 245, 90), pcb=(27, 8, 0)),
    C('R9', '10k', 'Device:R', R0603,
      {'1': 'BOOT1', '2': GND}, sch=(270, 225, 90), pcb=(32, 11, 0)),
    C('J3', 'SWD', 'Connector:Conn_01x05_Pin',
      'Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical',
      {'1': P3V3, '2': 'SWDIO', '3': 'SWCLK', '4': GND, '5': 'NRST'},
      sch=(310, 165, 0), pcb=(55, 15, 0)),

    # ---- OLED display ----
    C('J4', 'OLED', 'Connector:Conn_01x04_Socket',
      'Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical',
      {'1': GND, '2': P3V3, '3': 'OLED_SCL', '4': 'OLED_SDA'},
      sch=(360, 60, 0), pcb=(38, 4, 0)),
    C('R6', '4.7k', 'Device:R', R0603,
      {'1': 'OLED_SCL', '2': P3V3}, sch=(390, 75, 90), pcb=(45, 8, 0)),
    C('R7', '4.7k', 'Device:R', R0603,
      {'1': 'OLED_SDA', '2': P3V3}, sch=(390, 90, 90), pcb=(48, 8, 0)),

    # ---- keys ----
    C('SW2', 'NEXT', 'Switch:SW_Push', 'Button_Switch_THT:SW_PUSH_6mm_H5mm',
      {'1': 'KEY_NEXT', '2': P3V3}, sch=(350, 130, 0), pcb=(29, 38.2, 0)),
    C('SW3', 'ENTER', 'Switch:SW_Push', 'Button_Switch_THT:SW_PUSH_6mm_H5mm',
      {'1': 'KEY_ENTER', '2': P3V3}, sch=(385, 130, 0), pcb=(41, 38.2, 0)),

    # ---- analog input ----
    C('J5', 'AIN', 'Connector:Conn_01x03_Pin',
      'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical',
      {'1': P3V3, '2': 'AIN_SENS', '3': GND},
      sch=(330, 265, 0), pcb=(5, 8, 0)),
    C('R8', '1k', 'Device:R', R0603,
      {'1': 'AIN_SENS', '2': 'AIN'}, sch=(350, 265, 90), pcb=(13, 38, 0)),
    C('C14', '100nF', 'Device:C', C0603,
      {'1': 'AIN', '2': GND}, sch=(365, 265, 90), pcb=(13, 41.5, 0)),

    # ---- spare GPIO ----
    C('J6', 'SPARE', 'Connector:Conn_01x05_Pin',
      'Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical',
      {'1': 'SPARE_PA3', '2': 'SPARE_PA5', '3': 'SPARE_PA6',
       '4': P3V3, '5': GND},
      sch=(360, 210, 0), pcb=(51, 29, 0)),
]

HOLES = [(3.5, 3.5), (56.5, 3.5), (3.5, 41.5), (56.5, 41.5)]

BOARD_W = 60.0
BOARD_H = 45.0
EDGE_R = 3.0


def uid():
    return str(uuid.uuid4())


_sym_cache = {}


def load_symbol(lib_id):
    """Return a flattened symbol tree renamed to lib_id."""
    if lib_id in _sym_cache:
        return copy.deepcopy(_sym_cache[lib_id])
    lib, name = lib_id.split(':', 1)
    text = open(os.path.join(LIB, SYM_FILES[lib]), encoding='utf-8').read()
    sym = ks.find_symbol(text, name)
    ext = ks.child(sym, 'extends')
    if ext is None:
        sym[1] = ks.QStr(lib_id)
        result = sym
    else:
        parent_name = ext[1]
        parent = ks.find_symbol(text, parent_name)
        result = copy.deepcopy(parent)
        result[1] = ks.QStr(lib_id)
        for node in result[1:]:
            if isinstance(node, list) and node and node[0] == 'symbol':
                if str(node[1]).startswith(parent_name + '_'):
                    node[1] = ks.QStr(name + str(node[1])[len(parent_name):])
        # Child properties win over the inherited ones.
        props = {}
        for node in result[1:]:
            if isinstance(node, list) and node and node[0] == 'property':
                props[node[1]] = node
        for node in sym[1:]:
            if isinstance(node, list) and node and node[0] == 'property':
                if node[1] in props:
                    props[node[1]][:] = node
                else:
                    result.append(copy.deepcopy(node))
    _sym_cache[lib_id] = copy.deepcopy(result)
    return result


def symbol_pins(sym):
    pins = ks.dedupe_pins(ks.symbol_pins(sym))
    return [p for p in pins if p['number']]


def pin_outward(pin, rot):
    """Sheet-space unit vector pointing away from the body."""
    a = math.radians(pin['angle'] + 180.0)
    vx, vy = math.cos(a), math.sin(a)
    t = math.radians(rot)
    return (vx * math.cos(t) - vy * math.sin(t),
            -(vx * math.sin(t) + vy * math.cos(t)))


def pin_pos(pin, place):
    x, y, rot = place
    t = math.radians(rot)
    px, py = pin['x'], pin['y']
    return (round(x + px * math.cos(t) - py * math.sin(t), 4),
            round(y - (px * math.sin(t) + py * math.cos(t)), 4))


def check_parts():
    refs = [p['ref'] for p in PARTS]
    assert len(refs) == len(set(refs)), 'duplicate reference'
    for p in PARTS:
        pins = {q['number'] for q in symbol_pins(load_symbol(p['sym']))}
        known = set(p['nets']) | NC.get(p['ref'], set())
        missing = pins - known
        extra = known - pins
        assert not missing, f"{p['ref']} pins without net: {sorted(missing)}"
        assert not extra, f"{p['ref']} nets for unknown pins: {sorted(extra)}"


def write_schematic():
    lines = []
    out = lines.append
    root_uuid = uid()
    out('(kicad_sch')
    out('\t(version 20231120)')
    out('\t(generator "eeschema")')
    out('\t(generator_version "8.0")')
    out(f'\t(uuid "{root_uuid}")')
    out('\t(paper "A3")')
    out('\t(title_block')
    out('\t\t(title "STM32F103C8T6 OLED Interactive UI")')
    out('\t\t(date "2026-12-12")')
    out('\t\t(rev "A")')
    out('\t\t(comment 1 "Connectivity-first schematic: every pin is tied by a net label.")')
    out('\t)')
    out('\t(lib_symbols')
    for lib_id in sorted({p['sym'] for p in PARTS}):
        block = ks.dump(load_symbol(lib_id), 2)
        out(block)
    out('\t)')

    for p in PARTS:
        sym = load_symbol(p['sym'])
        place = p['sch']
        x, y, rot = place
        out('\t(symbol')
        out(f'\t\t(lib_id "{p["sym"]}")')
        out(f'\t\t(at {x} {y} {rot})')
        out('\t\t(unit 1)')
        out('\t\t(exclude_from_sim no)')
        out('\t\t(in_bom yes)')
        out('\t\t(on_board yes)')
        out('\t\t(dnp no)')
        out(f'\t\t(uuid "{uid()}")')
        out(f'\t\t(property "Reference" "{p["ref"]}" (at {x} {y - 2.2} 0)')
        out('\t\t\t(effects (font (size 1.27 1.27)))')
        out('\t\t)')
        out(f'\t\t(property "Value" "{p["value"]}" (at {x} {y + 2.2} 0)')
        out('\t\t\t(effects (font (size 1.27 1.27)))')
        out('\t\t)')
        out(f'\t\t(property "Footprint" "{p["fp"]}" (at {x} {y} 0)')
        out('\t\t\t(effects (font (size 1.27 1.27)) (hide yes))')
        out('\t\t)')
        out(f'\t\t(property "Datasheet" "~" (at {x} {y} 0)')
        out('\t\t\t(effects (font (size 1.27 1.27)) (hide yes))')
        out('\t\t)')
        out(f'\t\t(property "Description" "" (at {x} {y} 0)')
        out('\t\t\t(effects (font (size 1.27 1.27)) (hide yes))')
        out('\t\t)')
        for pin in symbol_pins(sym):
            out(f'\t\t(pin "{pin["number"]}" (uuid "{uid()}"))')
        out('\t\t(instances')
        out(f'\t\t\t(project "{PROJECT}"')
        out(f'\t\t\t\t(path "/{root_uuid}"')
        out(f'\t\t\t\t\t(reference "{p["ref"]}")')
        out('\t\t\t\t\t(unit 1)')
        out('\t\t\t\t)')
        out('\t\t\t)')
        out('\t\t)')
        out('\t)')

        # Group pins that share a connection point (stacked power pins).
        groups = {}
        for pin in symbol_pins(sym):
            pos = pin_pos(pin, place)
            groups.setdefault(pos, []).append(pin)
        for pos, pins in groups.items():
            numbers = [q['number'] for q in pins]
            nets = {p['nets'].get(n) for n in numbers}
            if len(nets) > 1:
                raise ValueError(f'{p["ref"]} stacked pins disagree: {pos} {numbers} {nets}')
            net = nets.pop()
            px, py = pos
            if net is None:
                out(f'\t(no_connect (at {px} {py}) (uuid "{uid()}"))')
                continue
            ox, oy = pin_outward(pins[0], rot)
            ex, ey = round(px + ox * 3.81, 4), round(py + oy * 3.81, 4)
            out(f'\t(wire (pts (xy {px} {py}) (xy {ex} {ey}))')
            out('\t\t(stroke (width 0) (type default))')
            out(f'\t\t(uuid "{uid()}")')
            out('\t)')
            if abs(ox) > abs(oy):
                lrot = 0 if ox > 0 else 180
                just = 'left' if ox > 0 else 'right'
            else:
                lrot = 90 if oy < 0 else 270
                just = 'left' if oy < 0 else 'right'
            out(f'\t(label "{net}" (at {ex} {ey} {lrot})')
            out(f'\t\t(effects (font (size 1.27 1.27)) (justify {just} bottom))')
            out(f'\t\t(uuid "{uid()}")')
            out('\t)')

    notes = [
        (20, 270, 'USB-C 5V -> 0.5A fuse -> AMS1117-3.3 -> SS14 -> +3V3 rail'),
        (20, 276, 'SWD 3V3 is tied to +3V3; D2 blocks backfeed into the regulator.'),
        (20, 282, 'OLED module usually has 4.7k pull-ups; R6/R7 are optional in that case.'),
        (20, 288, 'Keys are active-high (PA1/PA2, internal pull-down). BOOT0 jumper open = run.'),
        (20, 294, 'PA0 ADC input: 1k series + 100nF to GND.'),
    ]
    for nx, ny, text in notes:
        out(f'\t(text "{text}" (at {nx} {ny} 0)')
        out('\t\t(effects (font (size 1.5 1.5)) (justify left bottom))')
        out(f'\t\t(uuid "{uid()}")')
        out('\t)')

    out('\t(sheet_instances')
    out('\t\t(path "/" (page "1"))')
    out('\t)')
    out(')')
    path = os.path.join(OUT, PROJECT + '.kicad_sch')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines) + '\n')
    return root_uuid


# ---------------------------------------------------------------- PCB

def load_footprint(fp_lib):
    text = open(os.path.join(LIB, FP_FILES[fp_lib]), encoding='utf-8').read()
    tree = ks.parse(text)
    tree[1] = ks.QStr(fp_lib)
    drop = {'version', 'generator', 'generator_version', 'descr', 'tags',
            'model', 'property'}
    kept = [tree[0]]
    for node in tree[1:]:
        if isinstance(node, list) and node:
            if node[0] in {'version', 'generator', 'generator_version',
                           'descr', 'tags', 'model'}:
                continue
            if node[0] == 'property' and node[1] in ('ki_keywords', 'ki_fp_filters'):
                continue
        kept.append(node)
    tree[:] = kept
    return tree


def freshen_uuids(node):
    for child in node:
        if isinstance(child, list):
            if child and child[0] == 'uuid' and len(child) > 1:
                child[1] = ks.QStr(uid())
            else:
                freshen_uuids(child)


def set_prop(fp_tree, name, value):
    for node in fp_tree:
        if isinstance(node, list) and node and node[0] == 'property' and node[1] == name:
            node[2] = ks.QStr(value)
            return


def assign_pad_nets(fp_tree, nets, net_ids):
    for node in fp_tree:
        if not (isinstance(node, list) and node and node[0] == 'pad'):
            continue
        num = node[1]
        net = nets.get(num)
        # Strip any inherited net, then insert the right one before uuid.
        node[:] = [c for c in node if not (isinstance(c, list) and c and c[0] == 'net')]
        net_node = ks.Sym(['net', str(0 if net is None else net_ids[net]),
                           ks.QStr('' if net is None else net)])
        idx = len(node)
        for i, c in enumerate(node):
            if isinstance(c, list) and c and c[0] == 'uuid':
                idx = i
                break
        node.insert(idx, net_node)


def write_pcb():
    all_nets = {}
    for p in PARTS:
        for net in p['nets'].values():
            all_nets.setdefault(net, len(all_nets) + 1)
    net_ids = all_nets

    out = []
    w = out.append
    w('(kicad_pcb')
    w('\t(version 20240108)')
    w('\t(generator "pcbnew")')
    w('\t(generator_version "8.0")')
    w('\t(general (thickness 1.6))')
    w('\t(paper "A4")')
    w('\t(layers')
    std = [(0, 'F.Cu', 'signal'), (31, 'B.Cu', 'signal'),
           (32, 'B.Adhes', 'user', 'B.Adhesive'),
           (33, 'F.Adhes', 'user', 'F.Adhesive'),
           (34, 'B.Paste', 'user'), (35, 'F.Paste', 'user'),
           (36, 'B.SilkS', 'user', 'B.Silkscreen'),
           (37, 'F.SilkS', 'user', 'F.Silkscreen'),
           (38, 'B.Mask', 'user'), (39, 'F.Mask', 'user'),
           (40, 'Dwgs.User', 'user', 'User.Drawings'),
           (41, 'Cmts.User', 'user', 'User.Comments'),
           (42, 'Eco1.User', 'user', 'User.Eco1'),
           (43, 'Eco2.User', 'user', 'User.Eco2'),
           (44, 'Edge.Cuts', 'user'), (45, 'Margin', 'user'),
           (46, 'B.CrtYd', 'user', 'B.Courtyard'),
           (47, 'F.CrtYd', 'user', 'F.Courtyard'),
           (48, 'B.Fab', 'user'), (49, 'F.Fab', 'user')]
    for entry in std:
        w('\t\t(' + ' '.join(f'"{e}"' if isinstance(e, str) else str(e)
                              for e in entry) + ')')
    w('\t)')
    w('\t(setup')
    w('\t\t(pad_to_mask_clearance 0)')
    w('\t)')
    w(f'\t(net 0 "")')
    for net, nid in all_nets.items():
        w(f'\t(net {nid} "{net}")')

    for p in PARTS:
        tree = load_footprint(p['fp'])
        freshen_uuids(tree)
        x, y, rot = p['pcb']
        set_prop(tree, 'Reference', p['ref'])
        set_prop(tree, 'Value', p['value'])
        assign_pad_nets(tree, {k: v for k, v in p['nets'].items()}, net_ids)
        # Insert uuid + at right after the layer line.
        insert_at = 2
        for i, node in enumerate(tree):
            if isinstance(node, list) and node and node[0] == 'layer':
                insert_at = i + 1
                break
        tree[insert_at:insert_at] = [
            ks.Sym(['uuid', ks.QStr(uid())]),
            ks.Sym(['at', fmt(x), fmt(y), fmt(rot)]),
        ]
        w(ks.dump(tree, 1))

    for i, (hx, hy) in enumerate(HOLES, 1):
        tree = load_footprint('MountingHole:MountingHole_3.2mm_M3')
        freshen_uuids(tree)
        set_prop(tree, 'Reference', f'H{i}')
        set_prop(tree, 'Value', 'M3')
        assign_pad_nets(tree, {}, net_ids)
        insert_at = 2
        for j, node in enumerate(tree):
            if isinstance(node, list) and node and node[0] == 'layer':
                insert_at = j + 1
                break
        tree[insert_at:insert_at] = [
            ks.Sym(['uuid', ks.QStr(uid())]),
            ks.Sym(['at', fmt(hx), fmt(hy), '0']),
        ]
        w(ks.dump(tree, 1))

    # Board outline with rounded corners.
    def line(x1, y1, x2, y2):
        w(f'\t(gr_line (start {fmt(x1)} {fmt(y1)}) (end {fmt(x2)} {fmt(y2)})')
        w('\t\t(stroke (width 0.1) (type default)) (layer "Edge.Cuts")')
        w(f'\t\t(uuid "{uid()}")')
        w('\t)')

    def arc(x1, y1, mx, my, x2, y2):
        w(f'\t(gr_arc (start {fmt(x1)} {fmt(y1)}) (mid {fmt(mx)} {fmt(my)}) (end {fmt(x2)} {fmt(y2)})')
        w('\t\t(stroke (width 0.1) (type default)) (layer "Edge.Cuts")')
        w(f'\t\t(uuid "{uid()}")')
        w('\t)')

    c = math.sqrt(0.5) * EDGE_R
    line(EDGE_R, 0, BOARD_W - EDGE_R, 0)
    line(BOARD_W, EDGE_R, BOARD_W, BOARD_H - EDGE_R)
    line(BOARD_W - EDGE_R, BOARD_H, EDGE_R, BOARD_H)
    line(0, BOARD_H - EDGE_R, 0, EDGE_R)
    arc(0, EDGE_R, EDGE_R - c, EDGE_R - c, EDGE_R, 0)
    arc(BOARD_W - EDGE_R, 0, BOARD_W - EDGE_R + c, EDGE_R - c, BOARD_W, EDGE_R)
    arc(BOARD_W, BOARD_H - EDGE_R, BOARD_W - EDGE_R + c, BOARD_H - EDGE_R + c,
        BOARD_W - EDGE_R, BOARD_H)
    arc(EDGE_R, BOARD_H, EDGE_R - c, BOARD_H - EDGE_R + c, 0, BOARD_H - EDGE_R)

    def text(tx, ty, s, size=1.0, rot=0):
        w(f'\t(gr_text "{s}" (at {fmt(tx)} {fmt(ty)} {rot}) (layer "F.SilkS")')
        w(f'\t\t(uuid "{uid()}")')
        w(f'\t\t(effects (font (size {size} {size}) (thickness 0.15)) (justify left bottom))')
        w('\t)')

    text(10, 21.3, 'USB-C 5V')
    text(40, 16, 'OLED', 1.0)
    text(53.6, 29, 'SWD', 0.9, 90)
    text(15.2, 42.5, 'RST', 0.8, 90)
    text(26.9, 42.5, 'NEXT', 0.8, 90)
    text(38.9, 42.5, 'ENTER', 0.8, 90)
    text(5.5, 16, 'AIN', 0.9)
    text(53.6, 40, 'SPARE', 0.8, 90)
    text(19.5, 32.7, 'BOOT0', 0.7)
    text(7.5, 12, 'STM32F103C8T6 OLED UI', 0.75)
    text(7.5, 13.7, 'REV A  2026-12', 0.6)

    w(')')
    path = os.path.join(OUT, PROJECT + '.kicad_pcb')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(out) + '\n')


def fmt(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v)


def write_project(root_uuid):
    pro = {
        'board': {'design_settings': {'defaults': {}}},
        'libraries': {'pinned_footprint_libs': [], 'pinned_symbol_libs': []},
        'meta': {'filename': PROJECT + '.kicad_pro', 'version': 1},
        'net_settings': {
            'classes': [{
                'name': 'Default', 'clearance': 0.2, 'track_width': 0.25,
                'via_diameter': 0.6, 'via_drill': 0.3,
                'diff_pair_gap': 0.25, 'diff_pair_width': 0.2,
                'microvia_diameter': 0.3, 'microvia_drill': 0.1,
                'wire_width': 6, 'bus_width': 12,
            }],
            'meta': {'version': 3},
        },
        'pcbnew': {'last_paths': {}},
        'schematic': {'annotate_start_num': 0, 'legacy_lib_dir': '',
                      'legacy_lib_list': []},
        'sheets': [[root_uuid, 'Root']],
        'text_variables': {},
    }
    path = os.path.join(OUT, PROJECT + '.kicad_pro')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(pro, f, indent=2)
        f.write('\n')


def write_bom():
    rows = ['Reference,Value,Footprint,Qty,Note']
    note = {
        'J1': 'USB-C 16P receptacle, power only',
        'U1': 'AMS1117-3.3, 1A LDO, SOT-223',
        'U2': 'STM32F103C8T6, LQFP-48',
        'Y1': '8 MHz, 10 pF load, 3225',
        'D2': 'SS14 Schottky, blocks SWD backfeed',
        'F1': 'polyfuse 0.5 A hold',
        'R6': 'DNP if the OLED module already has pull-ups',
        'R7': 'DNP if the OLED module already has pull-ups',
    }
    for p in sorted(PARTS, key=lambda q: (q['ref'][0], int(''.join(c for c in q['ref'] if c.isdigit()) or 0))):
        rows.append(f"{p['ref']},{p['value']},{p['fp']},1,{note.get(p['ref'], '')}")
    with open(os.path.join(OUT, 'BOM.csv'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(rows) + '\n')


def main():
    os.makedirs(OUT, exist_ok=True)
    check_parts()
    root_uuid = write_schematic()
    write_pcb()
    write_project(root_uuid)
    write_bom()
    print(f'wrote {PROJECT} to {OUT}')
    print(f'root uuid {root_uuid}')
    print(f'{len(PARTS)} parts, {len(HOLES)} mounting holes')


if __name__ == '__main__':
    main()
