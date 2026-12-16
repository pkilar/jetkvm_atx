#!/usr/bin/env python3
"""Generate hardware/<project>/<project>.kicad_sch from variants/<JETKVM_VARIANT>.json.

Net-label style: every connected pin gets a short wire stub that ends in a
local label (or a GND/+5V power symbol); unused pins get no-connect flags.
Re-run after editing the variant spec:  JETKVM_VARIANT=atmega328p python3 gen_sch.py
"""
import copy
import os
import re
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexp import Q, qs, parse, ser, num, find, findall  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from variant import SPEC, NAME as VARIANT, MCU, REV  # noqa: E402
PROJECT = SPEC['project']
OUT = os.path.normpath(os.path.join(HERE, '..', PROJECT, PROJECT + '.kicad_sch'))
SYMDIR = '/usr/share/kicad/symbols'
GRID = 1.27
STUB = 2.54
POWER_SYMS = {'GND': 'power:GND', '+5V': 'power:+5V'}
FLAG_NETS = [n for n in ('GND', '+5V', 'VKVM', 'VBUS') if n in SPEC['nets']]

NS = uuid.UUID('6f1c1a52-6a0e-4c55-9d43-2f3c1b9a7e10')


def uid(*k):
    return str(uuid.uuid5(NS, '/'.join(map(str, k))))


ROOT = uid('root-sheet')

# ---------------------------------------------------------------- library
_libs = {}


def libfile(name):
    if name not in _libs:
        _libs[name] = parse(open('%s/%s.kicad_sym' % (SYMDIR, name)).read())[0]
    return _libs[name]


def resolve(libname, name):
    """Return a flattened copy of symbol 'name' (bare name, extends resolved)."""
    syms = {str(e[1]): e for e in findall(libfile(libname), 'symbol')}
    s = copy.deepcopy(syms[name])
    ext = find(s, 'extends')
    if not ext:
        return s
    parent = resolve(libname, str(ext[1]))
    pname = str(parent[1])
    child_props = {str(p[1]): p for p in findall(s, 'property')}
    new = ['symbol', Q(name)]
    last_prop = 1
    for e in parent[2:]:
        if isinstance(e, list) and e[0] == 'property' and str(e[1]) in child_props:
            new.append(child_props.pop(str(e[1])))
            last_prop = len(new) - 1
        elif isinstance(e, list) and e[0] == 'property':
            new.append(e)
            last_prop = len(new) - 1
        elif isinstance(e, list) and e[0] == 'symbol':
            e = copy.deepcopy(e)
            e[1] = Q(name + str(e[1])[len(pname):])
            new.append(e)
        else:
            new.append(e)
    for p in child_props.values():
        last_prop += 1
        new.insert(last_prop, p)
    return new


_cache = {}


def libsym(lib_id):
    if lib_id not in _cache:
        libname, name = lib_id.split(':', 1)
        s = resolve(libname, name)
        s[1] = Q(lib_id)
        _cache[lib_id] = s
    return _cache[lib_id]


def units(sym):
    for sub in findall(sym, 'symbol'):
        m = re.match(r'.*_(\d+)_(\d+)$', str(sub[1]))
        if int(m.group(1)) in (0, 1) and int(m.group(2)) in (0, 1):
            yield sub


def pins_of(sym):
    out = []
    for sub in units(sym):
        for p in findall(sub, 'pin'):
            at = find(p, 'at')
            out.append(dict(num=str(find(p, 'number')[1]), name=str(find(p, 'name')[1]),
                            x=float(at[1]), y=float(at[2]),
                            a=int(float(at[3])) if len(at) > 3 else 0,
                            length=float(find(p, 'length')[1])))
    return out


def graphic_pts(sym):
    pts = []
    for sub in units(sym):
        for g in sub[2:]:
            if not isinstance(g, list):
                continue
            if g[0] == 'rectangle':
                pts += [(float(find(g, 'start')[1]), float(find(g, 'start')[2])),
                        (float(find(g, 'end')[1]), float(find(g, 'end')[2]))]
            elif g[0] == 'polyline':
                pts += [(float(xy[1]), float(xy[2])) for xy in findall(find(g, 'pts'), 'xy')]
            elif g[0] == 'circle':
                c = find(g, 'center')
                r = float(find(g, 'radius')[1])
                pts += [(float(c[1]) - r, float(c[2]) - r), (float(c[1]) + r, float(c[2]) + r)]
            elif g[0] == 'arc':
                pts += [(float(find(g, k)[1]), float(find(g, k)[2])) for k in ('start', 'mid', 'end')]
    return pts


# ---------------------------------------------------------------- geometry
def rot(x, y, r):
    """Rotate a screen vector counter-clockwise (as seen on screen, y down)."""
    for _ in range((r // 90) % 4):
        x, y = y, -x
    return x, y


def xf(x, y, r):
    """Library coordinates (y up) -> screen offset (y down) for rotation r."""
    return rot(x, -y, r)


OUTWARD = {0: (-1, 0), 90: (0, -1), 180: (1, 0), 270: (0, 1)}  # library vectors


def label_angle(dx, dy):
    return {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}[(dx, dy)]


def power_rot(net, dx, dy):
    if net == 'GND':  # default graphic points down
        return {(0, 1): 0, (1, 0): 90, (0, -1): 180, (-1, 0): 270}[(dx, dy)]
    return {(0, -1): 0, (-1, 0): 90, (0, 1): 180, (1, 0): 270}[(dx, dy)]  # +5V points up


def snap(v):
    return round(round(v / GRID) * GRID, 4)


def text_len(s, size=1.27):
    return len(s) * size * 0.95 + 0.8


# ---------------------------------------------------------------- items
items = []          # top-level schematic items (lists)
symbols_used = set()
pwr_count = [0]


def effects(size=1.27, justify=None, hide=False, bold=False):
    font = ['font', ['size', size, size]]
    if bold:
        font.append(['bold', 'yes'])
    e = ['effects', font]
    if justify:
        e.append(['justify'] + justify.split())
    if hide:
        e.append(['hide', 'yes'])
    return e


def place_symbol(lib_id, ref, value, footprint, x, y, r, key, extra_props=None, prop_override=None):
    sym = libsym(lib_id)
    symbols_used.add(lib_id)
    inst = ['symbol', ['lib_id', qs(lib_id)], ['at', num(x), num(y), r], ['unit', 1], ['body_style', 1]]
    for flag in ('exclude_from_sim', 'in_bom', 'on_board', 'in_pos_files'):
        f = find(sym, flag)
        inst.append([flag, f[1] if f else ('no' if flag == 'exclude_from_sim' else 'yes')])
    inst += [['dnp', 'no'], ['uuid', qs(key)]]
    for p in findall(sym, 'property'):
        name = str(p[1])
        if name.startswith('ki_') or p[1] == 'private':   # library-only data, not instance fields
            continue
        val = {'Reference': ref, 'Value': value, 'Footprint': footprint}.get(name)
        at = find(p, 'at')
        px, py = float(at[1]), float(at[2])
        pa = int(float(at[3])) if len(at) > 3 else 0
        ox, oy = xf(px, py, r)
        ang = (pa + r) % 180
        if prop_override and name in prop_override:
            ox, oy, ang = prop_override[name]
        prop = ['property', qs(name), Q(p[2]) if val is None else qs(val), ['at', num(x + ox), num(y + oy), ang]]
        for e in p[3:]:
            if isinstance(e, list) and e[0] != 'at':
                prop.append(copy.deepcopy(e))
        inst.append(prop)
    for name, val in (extra_props or {}).items():
        inst.append(['property', qs(name), qs(val), ['at', num(x), num(y), 0], effects(hide=True)])
    for n in sorted({p['num'] for p in pins_of(sym)}, key=lambda s: (len(s), s)):
        inst.append(['pin', qs(n), ['uuid', qs(uid(key, 'pin', n))]])
    inst.append(['instances', ['project', qs(PROJECT), ['path', qs('/' + ROOT), ['reference', qs(ref)], ['unit', 1]]]])
    items.append(inst)


def wire(x1, y1, x2, y2, key):
    items.append(['wire', ['pts', ['xy', num(x1), num(y1)], ['xy', num(x2), num(y2)]],
                  ['stroke', ['width', 0], ['type', 'default']], ['uuid', qs(uid(key))]])


def label(net, x, y, a, key):
    just = 'left bottom' if a in (0, 90) else 'right bottom'
    items.append(['label', qs(net), ['at', num(x), num(y), a], effects(justify=just), ['uuid', qs(uid(key))]])


def power(net, x, y, r, key):
    pwr_count[0] += 1
    ref = '#PWR%03d' % pwr_count[0]
    place_symbol(POWER_SYMS[net], ref, net, '', x, y, r, uid(key))


def no_connect(x, y, key):
    items.append(['no_connect', ['at', num(x), num(y)], ['uuid', qs(uid(key))]])


def text(s, x, y, key, size=1.27, bold=False):
    items.append(['text', qs(s), ['exclude_from_sim', 'no'], ['at', num(x), num(y), 0],
                  effects(size=size, justify='left bottom', bold=bold), ['uuid', qs(uid(key))]])


# ---------------------------------------------------------------- components
comps = {c['ref']: c for c in SPEC['components']}
flag_comps = []
for i, net in enumerate(FLAG_NETS):
    flag_comps.append(dict(ref='#FLG%02d' % (i + 1), lib_id='power:PWR_FLAG', value='PWR_FLAG',
                           footprint='', uuid=uid('flag', net), pins={'1': net}))
comps.update({c['ref']: c for c in flag_comps})

ROT = {r: 90 for r in ['R5', 'R6', 'R7', 'R8', 'R9', 'R10', 'R11', 'R12', 'R2', 'R16', 'R17']}


def footprint_of(c, r):
    """Local (relative to origin) connection geometry + bounding box."""
    sym = libsym(c['lib_id'])
    pts = [xf(x, y, r) for x, y in graphic_pts(sym)]
    conns = []
    by_pos = {}
    for p in pins_of(sym):
        net = c['pins'].get(p['num'], 'NC')
        px, py = xf(p['x'], p['y'], r)
        vx, vy = OUTWARD[p['a']]
        dx, dy = xf(vx, vy, r)
        dx, dy = int(round(dx)), int(round(dy))
        # pin body extent
        pts.append((px, py))
        pts.append((px - dx * p['length'], py - dy * p['length']))
        k = (round(px, 3), round(py, 3))
        if k in by_pos:
            if by_pos[k] != net:
                raise SystemExit('%s: stacked pins with different nets at %s' % (c['ref'], k))
            continue
        by_pos[k] = net
        conns.append((p['num'], net, px, py, dx, dy))
        if net == 'NC':
            pts += [(px - 1, py - 1), (px + 1, py + 1)]
            continue
        ex, ey = px + dx * STUB, py + dy * STUB
        if net in POWER_SYMS:
            ln, wd = 4.2, 1.8
        else:
            ln, wd = text_len(net), 1.0
        fx, fy = ex + dx * ln, ey + dy * ln
        pts += [(ex, ey), (fx, fy)]
        if dx:
            pts += [(fx, ey - wd - 0.6), (fx, ey + 0.6)] if net not in POWER_SYMS else [(fx, ey - wd), (fx, ey + wd)]
        else:
            pts += [(ex - wd, fy), (ex + wd, fy)]
    # properties
    for p in findall(sym, 'property'):
        if find(p, 'hide') or any(isinstance(e, list) and e[0] == 'effects' and find(e, 'hide') for e in p):
            continue
        name = str(p[1])
        val = {'Reference': c['ref'], 'Value': c['value']}.get(name, str(p[2]))
        if name not in ('Reference', 'Value') or val.startswith('#'):
            continue
        at = find(p, 'at')
        ox, oy = xf(float(at[1]), float(at[2]), r)
        ang = (int(float(at[3])) if len(at) > 3 else 0 + r) % 180
        L = text_len(val) / 2 + 0.5
        if (ang % 180) == 0 and r not in (90,):
            pts += [(ox - L, oy - 1), (ox + L, oy + 1)]
        else:
            pts += [(ox - 1, oy - L), (ox + 1, oy + L)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return conns, (min(xs), min(ys), max(xs), max(ys))


def junction(x, y, key):
    items.append(['junction', ['at', num(x), num(y)], ['diameter', 0], ['color', 0, 0, 0, 0], ['uuid', qs(uid(key))]])


def place_comp(c, ox, oy, r):
    conns, _ = footprint_of(c, r)
    # several pins of the same power net on the same side -> one bus wire + one power symbol
    groups = {}
    for num_, net, px, py, dx, dy in conns:
        if net in POWER_SYMS:
            groups.setdefault((net, dx, dy), []).append((px, py))
    merged = {}
    for (net, dx, dy), pts in groups.items():
        if len(pts) < 2:
            continue
        pts.sort(key=lambda p: (p[1], p[0]) if dx else (p[0], p[1]))
        ends = [(ox + px + dx * STUB, oy + py + dy * STUB) for px, py in pts]
        for i in range(len(ends) - 1):
            wire(ends[i][0], ends[i][1], ends[i + 1][0], ends[i + 1][1], (c['ref'], net, dx, dy, 'bus', i))
        for e in ends[1:-1]:
            junction(e[0], e[1], (c['ref'], net, dx, dy, 'j', e))
        power(net, ends[0][0], ends[0][1], power_rot(net, dx, dy), (c['ref'], net, dx, dy, 'buspwr'))
        for p in pts:
            merged[p] = True
    extra = {'MPN': c['mpn']} if c.get('mpn') else None
    override = None
    if c['lib_id'] in ('Device:R', 'Device:C') and r == 90:
        override = {'Reference': (0, -2.54, 90), 'Value': (0, 2.54, 90)}
    place_symbol(c['lib_id'], c['ref'], c['value'], c['footprint'], ox, oy, r, c['uuid'], extra, override)
    for num_, net, px, py, dx, dy in conns:
        x, y = ox + px, oy + py
        key = (c['ref'], num_)
        if net == 'NC':
            no_connect(x, y, key + ('nc',))
            continue
        ex, ey = x + dx * STUB, y + dy * STUB
        wire(x, y, ex, ey, key + ('stub',))
        if net in POWER_SYMS:
            if (px, py) not in merged:
                power(net, ex, ey, power_rot(net, dx, dy), key + ('pwr',))
        else:
            label(net, ex, ey, label_angle(dx, dy), key + ('lbl',))


# ---------------------------------------------------------------- layout
MCU_BLOCKS = {
    'atmega32u4': [
        ('ATmega32U4 microcontroller', 20, 30, 120, ['U1']),
        ('Power & USB-C (flashing / debug)', 155, 30, 125, ['J7', 'R16', 'R17', '|', 'R14', 'R15', 'D2', 'D1', 'C4', '|', '#FLG01', '#FLG02', '#FLG03', '#FLG04']),
        ('Clock, reset, ISP, decoupling', 155, 150, 125, ['Y1', 'C1', 'C2', 'R13', '|', 'R1', 'C3', 'SW1', 'J2', '|', 'C5', 'C6', 'C7', 'C8', 'C9', 'C10']),
    ],
    'atmega328p': [
        ('ATmega328P microcontroller', 20, 30, 120, ['U1']),
        ('Power', 155, 30, 125, ['D1', 'C4', '|', '#FLG01', '#FLG02', '#FLG03']),
        ('Clock, reset, ISP, decoupling', 155, 88, 125, ['Y1', 'C1', 'C2', '|', 'R1', 'C3', 'SW1', 'J2', '|', 'C5', 'C6', 'C7', 'C8']),
    ],
}
BLOCKS = MCU_BLOCKS[VARIANT] + [
    ('JetKVM link (RJ12) + 5V->3.3V divider', 283, 30, 122, ['J1', 'R2', 'R3', 'R4']),
    ('Optocouplers (PC817, SMD)', 283, 85, 124, ['R5', 'U2', 'R9', '|', 'R6', 'U3', 'R10', '|', 'R7', 'U4', 'R11', '|', 'R8', 'U5', 'R12']),
    ('Front-panel headers (pass-through)', 20, 160, 120, ['J3', 'J4', '|', 'H1', 'H2', 'H3', 'H4']),
    ('MCU link / external-MCU header, power header', 283, 180, 122, ['J5', 'J6']),
]
HGAP, VGAP = 3.81, 6.35
extents = {}
for title, bx, by, bw, refs in BLOCKS:
    text(title, bx, by - 4, ('hdr', title), size=2.0, bold=True)
    cx, cy, row_h = bx, by, 0
    maxx = bx
    for ref in refs:
        if ref == '|':
            cx, cy, row_h = bx, cy + row_h + VGAP, 0
            continue
        c = comps[ref]
        r = ROT.get(ref, 0)
        _, (x0, y0, x1, y1) = footprint_of(c, r)
        w, h = x1 - x0, y1 - y0
        if cx > bx and cx + w > bx + bw:
            cx, cy, row_h = bx, cy + row_h + VGAP, 0
        ox, oy = snap(cx - x0 + GRID / 2), snap(cy - y0 + GRID / 2)
        place_comp(c, ox, oy, r)
        cx = ox + x1 + HGAP
        row_h = max(row_h, oy + y1 - cy)
        maxx = max(maxx, ox + x1)
    extents[title] = (bx, by - 6, maxx, cy + row_h)

NOTE_J5 = ("J5 MCU_LINK (rows 1-2 RST, 3-4 PWR, 5-6 HDD LED, 7-8 PWR LED; odd pins = MCU side, even pins = opto side):\n"
           "fit 4 jumpers (1-2, 3-4, 5-6, 7-8) so the onboard " + MCU + " drives the optocouplers.\n"
           "Remove all 4 jumpers (or leave U1 unpopulated) and wire an external MCU, e.g. a Raspberry Pi (3.3 V GPIO),\n"
           "to the even pins, GND from J6 pin 2 or J2 pin 6:  RST/PWR = active-high opto LED inputs (220R series, ~9 mA @ 3.3 V);\n"
           "HDD/PLED = open-collector outputs, active-low -> enable the external MCU's pull-ups.\n"
           "Never connect a 3.3 V-only MCU while the J5 jumpers are fitted (MCU pull-ups go to 5 V).")
NOTE_PWR = {
    'atmega32u4': (
        "D1/D2 Schottky (B5819W) instead of 1N4007: VCC stays >= 4.5 V, the minimum for 16 MHz on the ATmega32U4.\n"
        "USB-C is for flashing/debug only (factory DFU or Caterina bootloader). JetKVM UART = Serial1 (PD2 RXD1 / PD3 TXD1).\n"
        "Firmware pins (Arduino Leonardo numbering): D5=PC6 RST btn out, D10=PB6 PWR btn out, D9=PB5 HDD LED in, D8=PB4 PWR LED in."),
    'atmega328p': (
        "D1 Schottky (B5819W) instead of 1N4007: more VCC headroom for 16 MHz on the ATmega328P.\n"
        "No USB on this variant: program through J2 (ISP). JetKVM UART = Serial (PD0 RXD / PD1 TXD).\n"
        "Firmware pins (MiniCore/Uno numbering): D17=PC3 RST btn out, D16=PC2 PWR btn out, D15=PC1 HDD LED in, D14=PC0 PWR LED in."),
}[VARIANT]
low = max(e[3] for k, e in extents.items() if e[0] < 290)
text(NOTE_J5, 20, low + 12, 'note-j5')
text(NOTE_PWR, 20, low + 26, 'note-pwr')
print('notes at y', low + 12, low + 26)

# ---------------------------------------------------------------- write
lib_symbols = ['lib_symbols'] + [libsym(l) for l in sorted(symbols_used)]
doc = ['kicad_sch', ['version', '20260306'], ['generator', qs('eeschema')], ['generator_version', qs('10.0')],
       ['uuid', qs(ROOT)], ['paper', qs('A3')],
       ['title_block', ['title', qs('JetKVM ATX Extension - ' + MCU)], ['date', qs('2026-12-15')],
        ['rev', qs(REV)], ['comment', 1, qs('Based on JetKVM_ATX by DrCyb3r (original ATmega328P circuit)')],
        ['comment', 2, qs('All parts SMD except J1 (RJ12)')]],
       lib_symbols] + items + [['sheet_instances', ['path', qs('/'), ['page', qs('1')]]], ['embedded_fonts', 'no']]
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, 'w') as f:
    f.write(ser(doc) + '\n')

# report block extents for overlap checking
ks = list(extents)
for i in range(len(ks)):
    for j in range(i + 1, len(ks)):
        a, b = extents[ks[i]], extents[ks[j]]
        if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
            print('OVERLAP:', ks[i], '<->', ks[j])
for k, e in extents.items():
    print('%-45s x %.0f..%.0f  y %.0f..%.0f' % (k, e[0], e[2], e[1], e[3]))
print('wrote', OUT, 'items', len(items))
