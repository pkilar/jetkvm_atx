#!/usr/bin/env python3
"""Build / route / finish hardware/<project>/<project>.kicad_pcb from variants/<JETKVM_VARIANT>.json.

  python3 gen_pcb.py build      # project rules + placed, unrouted board
  python3 gen_pcb.py dsn OUT    # export Specctra DSN for Freerouting
  python3 gen_pcb.py ses IN     # import routed Specctra session
  python3 gen_pcb.py finish     # GND pours on both layers, stitching vias, fill
See build_all.sh for the whole pipeline.
"""
import json
import math
import os
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import parse, find, findall  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from variant import SPEC, NAME as VARIANT, MCU, MCU_SHORT, REV  # noqa: E402
PROJECT = SPEC['project']
PDIR = os.path.normpath(os.path.join(HERE, '..', PROJECT))
PCB = os.path.join(PDIR, PROJECT + '.kicad_pcb')
PRO = os.path.join(PDIR, PROJECT + '.kicad_pro')
FPDIR = '/usr/share/kicad/footprints'
SCH = os.path.join(PDIR, PROJECT + '.kicad_sch')
GLOBAL_NETS = ('GND', '+5V')   # power symbols -> global net names; labels -> "/NAME"


def kname(net):
    """KiCad net name for a spec net (local labels on the root sheet get a '/' prefix)."""
    return net if net in GLOBAL_NETS else '/' + net


def nc_netnames():
    """(ref, pin) -> 'unconnected-(...)' net names exactly as the schematic netlist names them."""
    import subprocess
    import tempfile
    out = {}
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'sch.net')
        subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadsexpr', '-o', path, SCH],
                       check=True, capture_output=True)
        doc = parse(open(path).read())[0]
    for n in findall(find(doc, 'nets'), 'net'):
        name = str(find(n, 'name')[1])
        if name.startswith('unconnected-'):
            for node in findall(n, 'node'):
                out[(str(find(node, 'ref')[1]), str(find(node, 'pin')[1]))] = name
    return out


def symbol_fields():
    """ref -> {field: value} as 'Update PCB from Schematic' would copy them."""
    doc = parse(open(SCH).read())[0]
    libs = {str(s[1]): s for s in findall(find(doc, 'lib_symbols'), 'symbol')}
    out = {}
    for s in findall(doc, 'symbol'):
        props = {str(p[1]): str(p[2]) for p in findall(s, 'property')}
        ref = props.get('Reference', '')
        if ref.startswith('#'):
            continue
        f = {k: v for k, v in props.items() if k not in ('Reference', 'Value', 'Footprint')}
        lib = libs.get(str(find(s, 'lib_id')[1]))
        for p in findall(lib, 'property') if lib else []:
            if str(p[1]) == 'ki_fp_filters':
                f['ki_fp_filters'] = str(p[2])
        out[ref] = f
    return out

# ---------------------------------------------------------------- layout
# Board-relative mm, (0, 0) = top-left corner. The optocoupler block (U2-U5,
# R5-R12) and the ATX front-panel header J3 have the same relative layout on
# both boards and sit against the right edge (J3 between the two right-hand
# mounting holes); the column next to them holds J5 (MCU link / external MCU),
# J2 (ISP) directly below it, then SW1.
OX, OY = 100.0, 60.0       # board top-left corner in KiCad page coordinates
CORNER = 1.5
LAYOUTS = {
    # J1 faces the top edge, U1 below it (UART pins face J1, opto GPIOs and ISP face the column)
    'atmega328p': dict(W=49.8, H=35.5, col_x=23.0, col=dict(j6=1.95, j5=5.95, j2=17.3, sw=29.4), refs={'J5': (29.95, 11.0, 90), 'D1': (4.0, 10.45)}, silk=[], place={
        'U1': (14.3, 24.2, 0), 'J1': (17.44, 17.0, 180),
        'Y1': (5.6, 26.3, 270), 'C1': (1.9, 25.0, 90), 'C2': (9.0, 31.1, 0),
        'C5': (7.5, 22.1, 90), 'C6': (5.0, 22.1, 90), 'C8': (21.5, 24.8, 90), 'C7': (20.3, 31.3, 0),
        'D1': (4.0, 8.5, 0), 'C4': (4.0, 12.1, 0), 'R4': (4.0, 14.5, 0), 'R3': (4.0, 16.9, 0), 'R2': (4.0, 19.2, 0),
        'R1': (14.5, 31.5, 0), 'C3': (14.5, 34.1, 0),
    }),
    # USB-C on the left edge, J1 faces the bottom edge below U1
    'atmega32u4': dict(W=57.0, H=39.0, col_x=30.2, col=dict(j5=3.8, j2=15.1, sw=27.2, j6=34.2), refs={'J6': (33.65, 37.5), 'J2': (29.85, 17.6), 'SW1': (33.65, 22.75)}, silk=[('USB', 1.0, 19.8, 0.8, 0, 'left')], place={
        # U1 sits 1 mm below the top edge so one track fits above it; the crystal band and
        # everything below it are 2 mm lower than on a 37 mm board, J1 hangs over the bottom edge
        'U1': (18.9, 8.1, 0), 'J7': (4.2, 13.45, 270), 'J1': (16.0, 22.0, 0),
        'R16': (10.9, 9.7, 90), 'R17': (10.9, 13.2, 90), 'C9': (8.3, 4.6, 90), 'C8': (10.9, 4.4, 90),
        'Y1': (18.4, 17.9, 180), 'C1': (21.65, 18.0, 270), 'C2': (14.5, 18.75, 180),
        'R13': (27.8, 2.4, 0), 'C7': (27.6, 17.0, 90), 'R2': (24.5, 17.1, 0), 'R3': (24.5, 19.2, 0),
        'R4': (27.6, 20.6, 90), 'D1': (28.3, 25.0, 90), 'C4': (28.3, 30.0, 90),
        'D2': (5.5, 22.5, 0), 'R14': (5.5, 25.3, 0), 'R15': (5.5, 27.8, 0),
        'C10': (9.9, 25.3, 90), 'C5': (9.9, 29.1, 90), 'C6': (5.5, 30.6, 0),
        'R1': (28.27, 33.0, 0), 'C3': (28.27, 35.4, 0),
    }),
}
LAYOUT = LAYOUTS[VARIANT]
W, H = LAYOUT['W'], LAYOUT['H']
OPTO_X = W - 13.3              # the corner holes must clear the top/bottom optos
# J5 / J2 / SW1 / J6 column: THT headers (pin 1 = top-left) and SW1 turned 90 degrees,
# which at 6.9 mm is the widest part. col_x is the column's left courtyard edge.
COL_X = LAYOUT['col_x'] + 3.45  # column centre
HDR_X = COL_X - 1.27           # x of the headers' odd-pin (pin 1) column
COL = LAYOUT['col']
J3_X, J3_Y = W - 2.0, 8.85     # 1x8 THT header, pin 1 at the top, between H2 and H4
ROWS = {'U3': 4.0, 'U2': 12.5, 'U4': 21.0, 'U5': 29.5}
PLACE = {
    'J5': (HDR_X, COL['j5'], 0), 'J2': (HDR_X, COL['j2'], 0), 'SW1': (COL_X, COL['sw'], 90),
    'J6': (HDR_X, COL['j6'], 90),   # 1x2 on its side: pin 2 right of pin 1
    'J3': (J3_X, J3_Y, 0),
    'H1': (3.5, 3.5, 0), 'H2': (W - 3.5, 3.5, 0), 'H3': (3.5, H - 3.5, 0), 'H4': (W - 3.5, H - 3.5, 0),
}
PLACE.update(LAYOUT['place'])
# optocoupler rows: U2/U3 LED side left, U4/U5 LED side right (rotated 180)
for u, rin, rout in (('U3', 'R6', 'R10'), ('U2', 'R5', 'R9')):
    y = ROWS[u]
    PLACE[u] = (OPTO_X, y, 0)
    PLACE[rin] = (OPTO_X - 4.5, y + 4.0, 0)
    PLACE[rout] = (OPTO_X + 4.5, y + 4.0, 0)
for u, rin, rout in (('U4', 'R7', 'R11'), ('U5', 'R8', 'R12')):
    y = ROWS[u]
    PLACE[u] = (OPTO_X, y, 180)
    PLACE[rin] = (OPTO_X + 4.5, y + 4.0, 0)
    PLACE[rout] = (OPTO_X - 4.5, y + 4.0, 0)

SILK = [  # (text, x, y, size, angle, justify) board-relative
    ('J3', J3_X, J3_Y - 2.3, 0.8, 0, 'center'),
]
# J3 pin names left of its pads (ATX front-panel pinout)
for i, s in enumerate(('RST', 'RST', 'PWR', 'PWR', 'HDD+', 'HDD-', 'PLD+', 'PLD-')):
    SILK.append((s, J3_X - 1.65, J3_Y + 2.54 * i, 0.8, 0, 'right'))
# J5 row names left of the MCU-side pads, J6 pin names below its pads
for i, s in enumerate(('RST', 'PWR', 'HDD', 'PLD')):
    SILK.append((s, HDR_X - 1.45, COL['j5'] + 2.54 * i, 0.8, 0, 'right'))   # clear of the header outline
SILK += [('5V', HDR_X, COL['j6'] + 2.0, 0.8, 0, 'center'), ('GND', HDR_X + 2.54, COL['j6'] + 2.0, 0.8, 0, 'center')]


def mm(v):
    return pcbnew.FromMM(v)


def pt(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


# ------------------------------------------------------------------ project
def write_project():
    base = json.load(open('/usr/share/kicad/template/kicad.kicad_pro'))
    if os.path.exists(PRO):
        try:
            base = json.load(open(PRO))
        except ValueError:
            pass
    base.setdefault('meta', {})['filename'] = PROJECT + '.kicad_pro'
    ds = base['board']['design_settings']
    ds['rules'].update({
        'min_clearance': 0.2, 'min_track_width': 0.2, 'min_via_diameter': 0.6, 'min_through_hole_diameter': 0.3,
        'min_via_annular_width': 0.13, 'min_copper_edge_clearance': 0.5, 'min_hole_to_hole': 0.5,
        'min_hole_clearance': 0.25, 'min_silk_clearance': 0.0, 'min_text_height': 0.8, 'min_text_thickness': 0.12,
    })
    ds['track_widths'] = [0.0, 0.25, 0.3, 0.5]
    ds['via_dimensions'] = [{'diameter': 0.0, 'drill': 0.0}, {'diameter': 0.6, 'drill': 0.3}, {'diameter': 0.8, 'drill': 0.4}]

    def cls(name, tw, via=0.6, drill=0.3, prio=0):
        return {'bus_width': 12, 'clearance': 0.2, 'diff_pair_gap': 0.25, 'diff_pair_via_gap': 0.25,
                'diff_pair_width': 0.2, 'line_style': 0, 'microvia_diameter': 0.3, 'microvia_drill': 0.1,
                'name': name, 'pcb_color': 'rgba(0, 0, 0, 0.000)', 'priority': prio,
                'schematic_color': 'rgba(0, 0, 0, 0.000)', 'track_width': tw, 'tuning_profile': '',
                'via_diameter': via, 'via_drill': drill, 'wire_width': 6}
    ns = base['net_settings']
    ns['meta'] = {'version': 5}
    ns['classes'] = [cls('Default', 0.25, prio=2147483647), cls('Power', 0.5, 0.8, 0.4, 0), cls('USB', 0.3, prio=1)]
    pats = [{'netclass': 'Power', 'pattern': kname(n)} for n in ('GND', '+5V', 'VKVM', 'VBUS')]
    pats += [{'netclass': 'USB', 'pattern': kname(n)} for n in ('USB_DP', 'USB_DM', 'USB_DP_MCU', 'USB_DM_MCU')]
    ns['netclass_patterns'] = pats
    ns.pop('netclass_assignments', None)
    json.dump(base, open(PRO, 'w'), indent=2)


# ------------------------------------------------------------------ build
def sync_fp_fields(fp, fields):
    """Copy symbol fields to the footprint like 'Update PCB from Schematic' (filters are a footprint attribute)."""
    for k, v in fields.items():
        if k == 'ki_fp_filters':
            fp.SetFilters(v)
        else:
            fp.SetField(k, v)
    for f in fp.GetFields():
        if f.GetName() != 'Reference':
            f.SetVisible(False)


def resync_fields():
    board = pcbnew.LoadBoard(PCB)
    fields = symbol_fields()
    for fp in board.GetFootprints():
        sync_fp_fields(fp, fields.get(fp.GetReference(), {}))
    pcbnew.SaveBoard(PCB, board)
    write_project()


def place_ref(fp, ref, x, y):
    """Fixed reference spots. Returns False for references left to auto_refs()."""
    t = fp.Reference()
    if ref in ('H1', 'H2', 'H3', 'H4', 'J3'):
        t.SetVisible(False)
        return True
    pos = None
    opto_r = {'R5', 'R6', 'R7', 'R8', 'R9', 'R10', 'R11', 'R12'}
    if ref in opto_r:
        pos = (x + 2.9, y) if x < OPTO_X else (x - 2.9, y)
    elif ref in LAYOUT['refs']:
        pos = LAYOUT['refs'][ref]
    elif ref in ('U1', 'U2', 'U3', 'U4', 'U5'):
        pos = (x, y)          # inside the package outline, clear of the resistor labels
    if pos:
        t.SetPosition(pt(pos[0], pos[1]))
        t.SetTextAngleDegrees(pos[2] if len(pos) > 2 else 0)
        return True
    return False


def auto_refs(board, todo):
    """Put each reference in todo on the first free spot around its part (above,
    below, right, left, then turned 90 degrees). Free = inside the board, clear of
    every pad, of other parts' bodies (F.Fab outline) and of silkscreen already placed.
    A reference with no free spot is hidden (it stays on the fab layer)."""
    def box(bb, m=0.0):
        return (pcbnew.ToMM(bb.GetLeft()) - m, pcbnew.ToMM(bb.GetTop()) - m,
                pcbnew.ToMM(bb.GetRight()) + m, pcbnew.ToMM(bb.GetBottom()) + m)

    def hit(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    pads, crt, body, silk = [], {}, {}, []
    for fp in board.GetFootprints():
        pads += [box(p.GetBoundingBox(), 0.2) for p in fp.Pads()]
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        if cy.OutlineCount():
            crt[fp.GetReference()] = box(cy.BBox())
        fab = [box(g.GetBoundingBox()) for g in fp.GraphicalItems() if g.GetLayer() == pcbnew.F_Fab]
        if fab:
            body[fp.GetReference()] = (min(f[0] for f in fab), min(f[1] for f in fab),
                                       max(f[2] for f in fab), max(f[3] for f in fab))
        if fp.GetReference() not in todo and fp.Reference().IsVisible():
            silk.append(box(fp.Reference().GetBoundingBox(), 0.15))
        silk += [box(g.GetBoundingBox(), 0.1) for g in fp.GraphicalItems() if g.GetLayer() == pcbnew.F_SilkS]
    silk += [box(d.GetBoundingBox(), 0.15) for d in board.GetDrawings() if d.GetLayer() == pcbnew.F_SilkS]
    lim = (OX + 0.3, OY + 0.3, OX + W - 0.3, OY + H - 0.3)
    hidden = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref not in todo:
            continue
        t = fp.Reference()
        own = [box(p.GetBoundingBox()) for p in fp.Pads()] + [box(g.GetBoundingBox()) for g in fp.GraphicalItems()
                                                               if g.GetLayer() in (pcbnew.F_Fab, pcbnew.F_SilkS)]
        l, tp, r, b = (min(o[0] for o in own), min(o[1] for o in own), max(o[2] for o in own), max(o[3] for o in own))
        cx, cy = (l + r) / 2, (tp + b) / 2
        done = False
        for ang in (0, 90):
            t.SetTextAngleDegrees(ang)
            t.SetPosition(pcbnew.VECTOR2I(mm(cx), mm(cy)))
            bx = box(t.GetBoundingBox())
            w, h, g = bx[2] - bx[0], bx[3] - bx[1], 0.25
            above, below, right, left = tp - h / 2 - g, b + h / 2 + g, r + w / 2 + g, l - w / 2 - g
            cands = [(cx, above), (cx, below), (right, cy), (left, cy),
                     (l + w / 2, above), (r - w / 2, above), (l + w / 2, below), (r - w / 2, below),
                     (right, tp + h / 2), (right, b - h / 2), (left, tp + h / 2), (left, b - h / 2)]
            for x, y in cands:
                t.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
                tb = box(t.GetBoundingBox())
                if tb[0] < lim[0] or tb[1] < lim[1] or tb[2] > lim[2] or tb[3] > lim[3]:
                    continue
                if any(hit(tb, p) for p in pads) or any(hit(tb, s) for s in silk):
                    continue
                if any(hit(tb, c) for k, c in body.items() if k != ref):
                    continue
                silk.append(box(t.GetBoundingBox(), 0.15))
                done = True
                break
            if done:
                break
        if not done:
            t.SetVisible(False)
            hidden.append(ref)
    return hidden


def add_text(board, s, x, y, size, angle=0, justify='center', layer=pcbnew.F_SilkS):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetPosition(pt(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(max(0.12, size * 0.15)))
    t.SetTextAngleDegrees(angle)
    t.SetHorizJustify({'left': pcbnew.GR_TEXT_H_ALIGN_LEFT, 'right': pcbnew.GR_TEXT_H_ALIGN_RIGHT,
                       'center': pcbnew.GR_TEXT_H_ALIGN_CENTER}[justify])
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    board.Add(t)


def outline(board):
    r = CORNER
    segs = [((r, 0), (W - r, 0)), ((W, r), (W, H - r)), ((W - r, H), (r, H)), ((0, H - r), (0, r))]
    for a, b in segs:
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(pt(*a))
        s.SetEnd(pt(*b))
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.1))
        board.Add(s)
    for cx, cy, a0 in ((r, r, 180), (W - r, r, 270), (W - r, H - r, 0), (r, H - r, 90)):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_ARC)
        s.SetCenter(pt(cx, cy))
        sx = cx + r * math.cos(math.radians(a0))
        sy = cy + r * math.sin(math.radians(a0))
        s.SetStart(pt(sx, sy))
        s.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T), True)
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(mm(0.1))
        board.Add(s)


def build():
    board = pcbnew.BOARD()
    nets = {}
    fields = symbol_fields() if os.path.exists(SCH) else {}
    ncnames = nc_netnames() if os.path.exists(SCH) else {}
    todo = set()
    for n in sorted(set(ncnames.values())):
        nets[n] = pcbnew.NETINFO_ITEM(board, n)
        board.Add(nets[n])
    for name in SPEC['nets']:
        ni = pcbnew.NETINFO_ITEM(board, kname(name))
        board.Add(ni)
        nets[name] = ni
    for c in SPEC['components']:
        lib, name = c['footprint'].split(':')
        fp = pcbnew.FootprintLoad('%s/%s.pretty' % (FPDIR, lib), name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetParent(board)
        fp.SetReference(c['ref'])
        fp.SetValue(c['value'])
        fp.SetPath(pcbnew.KIID_PATH('/' + c['uuid']))
        if hasattr(fp, 'SetSheetname'):
            fp.SetSheetname('/')
            fp.SetSheetfile(PROJECT + '.kicad_sch')
        x, y, rot = PLACE[c['ref']]
        fp.SetPosition(pt(x, y))
        fp.SetOrientationDegrees(rot)
        ref = fp.Reference()
        ref.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        ref.SetTextThickness(mm(0.12))
        fp.Value().SetVisible(False)
        sync_fp_fields(fp, fields.get(c['ref'], {}))
        if not place_ref(fp, c['ref'], x, y):
            todo.add(c['ref'])
        for pad in fp.Pads():
            net = c['pins'].get(pad.GetNumber())  # spec name -> nets[] keyed by spec name
            if net and net != 'NC':
                pad.SetNet(nets[net])
                if c['ref'] in ('J7', 'U1') and net == 'GND' and pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                    # fine-pitch GND pads (USB-C 0.3 mm, TQFP 0.5 mm wide) often get only one
                    # thermal spoke between their neighbours: connect them solid
                    pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
            elif (c['ref'], pad.GetNumber()) in ncnames:
                pad.SetNet(nets[ncnames[(c['ref'], pad.GetNumber())]])
        board.Add(fp)
    outline(board)
    for s, x, y, size, ang, just in SILK + LAYOUT['silk']:
        add_text(board, s, x, y, size, ang, just)
    hidden = auto_refs(board, todo)
    if hidden:
        print('references hidden (no free silkscreen spot):', ' '.join(sorted(hidden)))
    # back legend: turned 90 degrees behind the optocoupler block, the one strip with no
    # through-hole pins on either board
    for i, (s, size) in enumerate([
            ('JetKVM ATX - %s - rev %s' % (MCU, REV), 1.0),
            ('J5 jumpers on: onboard MCU drives optos', 0.8),
            ('J5 off: external MCU on J5 2/4/6/8 (3.3 V)', 0.8),
            ('external MCU GND = J2 pin 6 or J6 pin 2', 0.8),
            ('J5: 1-2 RST  3-4 PWR  5-6 HDD  7-8 PLED', 0.8),
            ('J3: 1,2 RST  3,4 PWR  5 HDD+  6 HDD-', 0.8),
            ('7 PLED+  8 PLED-  (motherboard header)', 0.8)]):
        add_text(board, s, OPTO_X + 4.4 - 1.4 * i - (0.15 if i else 0), H / 2, size, 90, 'center', pcbnew.B_SilkS)
    pcbnew.SaveBoard(PCB, board)
    write_project()
    sanity(pcbnew.LoadBoard(PCB))


def sanity(board):
    edge = board.GetBoardEdgesBoundingBox()
    boxes = []
    for fp in board.GetFootprints():
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        if not cy.OutlineCount():
            continue
        bb = cy.BBox()
        boxes.append((fp.GetReference(), bb))
        l, r = pcbnew.ToMM(bb.GetLeft()) - OX, pcbnew.ToMM(bb.GetRight()) - OX
        t, b = pcbnew.ToMM(bb.GetTop()) - OY, pcbnew.ToMM(bb.GetBottom()) - OY
        if fp.GetReference() in ('J1', 'J7'):
            print('%s courtyard x[%.2f, %.2f] y[%.2f, %.2f]' % (fp.GetReference(), l, r, t, b))
        elif l < -0.01 or t < -0.01 or r > W + 0.01 or b > H + 0.01:
            print('OUTSIDE', fp.GetReference(), round(l, 2), round(t, 2), round(r, 2), round(b, 2))
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i][1], boxes[j][1]
            if a.Intersects(b):
                print('COURTYARD BBOX OVERLAP', boxes[i][0], boxes[j][0])
    print('footprints', len(board.GetFootprints()), 'nets', board.GetNetCount())


# ------------------------------------------------------------------ routing I/O
def export_dsn(path):
    board = pcbnew.LoadBoard(PCB)
    ok = pcbnew.ExportSpecctraDSN(board, path)
    print('DSN export', ok, path)


def import_ses(path):
    board = pcbnew.LoadBoard(PCB)
    ok = pcbnew.ImportSpecctraSES(board, path)
    print('SES import', ok)
    pcbnew.SaveBoard(PCB, board)
    write_project()


# ------------------------------------------------------------------ pours
def stitch_islands(board, gnd, zones, via_dia=0.6, via_drill=0.3):
    """Give every GND pour island that is cut off from the main pour of its layer
    one via into the other layer's main pour. Without it, a pad whose thermal
    spokes only reach such an island fails DRC (starved thermal), and the
    island is dead copper. Returns the number of vias added."""
    holes = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.HasHole():
                d = p.GetDrillSize()
                holes.append((p.GetPosition(), max(pcbnew.ToMM(d.x), pcbnew.ToMM(d.y)) / 2))
    gnd_vias = []
    for t in board.GetTracks():
        if t.GetClass() == 'PCB_VIA':
            holes.append((t.GetPosition(), pcbnew.ToMM(t.GetDrillValue()) / 2))
            if t.GetNetCode() == gnd.GetNetCode():
                gnd_vias.append(t.GetPosition())
    pads = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            bb = p.GetBoundingBox()
            pads.append((pcbnew.ToMM(bb.GetLeft()) - 0.3, pcbnew.ToMM(bb.GetTop()) - 0.3,
                         pcbnew.ToMM(bb.GetRight()) + 0.3, pcbnew.ToMM(bb.GetBottom()) + 0.3))
    ring = [(0.0, 0.0)] + [(math.cos(a) * (via_dia / 2 + 0.05), math.sin(a) * (via_dia / 2 + 0.05))
                           for a in [k * math.pi / 6 for k in range(12)]]

    def main_index(polys):
        areas = [polys.Outline(i).Area() for i in range(polys.OutlineCount())]
        return areas.index(max(areas))

    added = 0
    for layer, other in ((pcbnew.F_Cu, pcbnew.B_Cu), (pcbnew.B_Cu, pcbnew.F_Cu)):
        polys = zones[layer].GetFilledPolysList(layer)
        opolys = zones[other].GetFilledPolysList(other)
        if polys.OutlineCount() < 2 or not opolys.OutlineCount():
            continue
        main, omain = main_index(polys), main_index(opolys)
        for i in range(polys.OutlineCount()):
            if i == main or any(polys.Contains(v, i) for v in gnd_vias):
                continue            # main pour, or already joined to the other layer by a GND via
            bb = polys.Outline(i).BBox()
            x0, x1 = pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetRight())
            y0, y1 = pcbnew.ToMM(bb.GetTop()), pcbnew.ToMM(bb.GetBottom())
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            cands = [(x0 + 0.1 * a, y0 + 0.1 * b) for a in range(int((x1 - x0) / 0.1) + 1)
                     for b in range(int((y1 - y0) / 0.1) + 1)]
            cands.sort(key=lambda c: (c[0] - cx) ** 2 + (c[1] - cy) ** 2)
            for x, y in cands:
                if any(l <= x <= r and t <= y <= b for l, t, r, b in pads):
                    continue
                if any(math.hypot(x - pcbnew.ToMM(h.x), y - pcbnew.ToMM(h.y)) < via_drill / 2 + 0.5 + r + 0.02
                       for h, r in holes):
                    continue
                pts = [pcbnew.VECTOR2I(mm(x + dx), mm(y + dy)) for dx, dy in ring]
                if not all(polys.Contains(q, i) for q in pts) or not all(opolys.Contains(q, omain) for q in pts):
                    continue
                v = pcbnew.PCB_VIA(board)
                v.SetViaType(pcbnew.VIATYPE_THROUGH)
                v.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
                try:
                    v.SetWidth(mm(via_dia))
                except TypeError:
                    v.SetWidth(pcbnew.F_Cu, mm(via_dia))
                v.SetDrill(mm(via_drill))
                v.SetNet(gnd)
                board.Add(v)
                holes.append((v.GetPosition(), via_drill / 2))
                gnd_vias.append(v.GetPosition())
                added += 1
                break
    return added


def finish():
    board = pcbnew.LoadBoard(PCB)
    for z in list(board.Zones()):
        board.Delete(z)             # Delete, not Remove: Remove leaves the zone owned by Python and corrupts the board
    gnd = board.FindNet(kname('GND'))
    inset = 0.3
    zones = {}                      # keep the Python objects: board.Zones() can return untyped ones here
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(board)
        zones[layer] = z
        z.SetLayer(layer)
        z.SetNet(gnd)
        z.SetIsRuleArea(False)
        z.SetLocalClearance(mm(0.25))
        z.SetMinThickness(mm(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(mm(0.3))
        z.SetThermalReliefSpokeWidth(mm(0.4))
        z.SetAssignedPriority(0)
        for x, y in ((inset, inset), (W - inset, inset), (W - inset, H - inset), (inset, H - inset)):
            z.AppendCorner(pt(x, y), -1)
        board.Add(z)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    stitched = 0
    for _ in range(3):              # a new via can reshape the fill: repeat until stable
        n = stitch_islands(board, gnd, zones)
        if not n:
            break
        stitched += n
        filler.Fill(board.Zones())
    print('GND island stitching vias:', stitched)
    pcbnew.SaveBoard(PCB, board)
    write_project()
    print('zones', board.Zones().size() if hasattr(board.Zones(), 'size') else len(board.Zones()))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'build'
    if cmd == 'build':
        build()
    elif cmd == 'dsn':
        export_dsn(sys.argv[2])
    elif cmd == 'ses':
        import_ses(sys.argv[2])
    elif cmd == 'finish':
        finish()
    elif cmd == 'fields':
        resync_fields()
    elif cmd == 'sanity':
        sanity(pcbnew.LoadBoard(PCB))
