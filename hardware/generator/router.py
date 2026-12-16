#!/usr/bin/env python3
"""Small 2-layer grid router (A*) for the JetKVM ATX 32U4 board.

Freerouting is the usual choice; this keeps the project self-contained.
Clearances are checked against continuous geometry at every grid point,
so the result passes KiCad DRC with the project rules (0.2 mm clearance,
0.5 mm copper-to-edge, 0.6/0.3 mm vias).

  python3 router.py            # routes the board in place (removes old tracks)
"""
import heapq
import math
import os
import random
import sys

import numpy as np
import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_pcb as G  # noqa: E402

GRID = 0.1
CLR = 0.2
MARGIN = 0.012
EDGE = 0.5
HOLE_CLR = 0.25
HOLE_HOLE = 0.5
NX = int(round(G.W / GRID)) + 1
NY = int(round(G.H / GRID)) + 1
NXY = NX * NY
FREE, BLOCK = -1, -2

# net -> (track width, via diameter, via drill, map class)
POWER = {'+5V': 0.5, 'VKVM': 0.5, 'VBUS': 0.5, 'GND': 0.5}
USB = {'USB_DP', 'USB_DM', 'USB_DP_MCU', 'USB_DM_MCU'}


def net_rule(name):
    name = name.lstrip('/')
    if name in POWER:
        return 0.5, 0.8, 0.4, 'pwr'
    return 0.25, 0.6, 0.3, 'sig'   # USB full-speed: 0.25 mm is fine and fits the 0.5 mm USB-C pitch


HW = {'sig': 0.125, 'pwr': 0.25}
INFL = {'sig': CLR + 0.125 + MARGIN, 'pwr': CLR + 0.25 + MARGIN, 'via': CLR + 0.4 + MARGIN}


def to_mm(v):
    return pcbnew.ToMM(v)


class Maps:
    def __init__(self):
        self.m = {k: np.full((2, NY, NX), FREE, dtype=np.int32) for k in INFL}
        xs = np.arange(NX) * GRID
        ys = np.arange(NY) * GRID
        self.X, self.Y = np.meshgrid(xs, ys)

    def _window(self, x0, y0, x1, y1, r):
        i0 = max(0, int(math.floor((x0 - r) / GRID)))
        i1 = min(NX, int(math.ceil((x1 + r) / GRID)) + 1)
        j0 = max(0, int(math.floor((y0 - r) / GRID)))
        j1 = min(NY, int(math.ceil((y1 + r) / GRID)) + 1)
        return j0, j1, i0, i1

    def _apply(self, arr, layer, win, mask, net):
        j0, j1, i0, i1 = win
        sub = arr[layer, j0:j1, i0:i1]
        if net == BLOCK:
            sub[mask] = BLOCK
            return
        free = mask & (sub == FREE)
        other = mask & (sub != FREE) & (sub != net)
        sub[free] = net
        sub[other] = BLOCK

    def rect(self, layers, x0, y0, x1, y1, net, extra=0.0, kinds=None):
        for k, arr in self.m.items():
            if kinds and k not in kinds:
                continue
            r = INFL[k] + extra
            win = self._window(x0, y0, x1, y1, r)
            j0, j1, i0, i1 = win
            X, Y = self.X[j0:j1, i0:i1], self.Y[j0:j1, i0:i1]
            dx = np.maximum(np.maximum(x0 - X, 0), X - x1)
            dy = np.maximum(np.maximum(y0 - Y, 0), Y - y1)
            mask = dx * dx + dy * dy < r * r
            for layer in layers:
                self._apply(arr, layer, win, mask, net)

    def hole_keepout(self, cx, cy, hole_r):
        """No via within 0.5 mm hole-to-hole of a drilled hole, whatever its net."""
        r = hole_r + HOLE_HOLE + 0.2 + MARGIN    # 0.2 = largest via drill radius
        win = self._window(cx, cy, cx, cy, r)
        j0, j1, i0, i1 = win
        X, Y = self.X[j0:j1, i0:i1], self.Y[j0:j1, i0:i1]
        mask = (X - cx) ** 2 + (Y - cy) ** 2 < r * r
        for layer in (0, 1):
            self._apply(self.m['via'], layer, win, mask, BLOCK)

    def capsule(self, layers, ax, ay, bx, by, rad, net, extra=0.0):
        for k, arr in self.m.items():
            r = INFL[k] + rad + extra
            win = self._window(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by), r)
            j0, j1, i0, i1 = win
            X, Y = self.X[j0:j1, i0:i1], self.Y[j0:j1, i0:i1]
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy
            if L2 == 0:
                t = 0
            else:
                t = np.clip(((X - ax) * vx + (Y - ay) * vy) / L2, 0, 1)
            dx, dy = X - (ax + t * vx), Y - (ay + t * vy)
            mask = dx * dx + dy * dy < r * r
            for layer in layers:
                self._apply(arr, layer, win, mask, net)


def pad_geom(pad):
    """-> ('rect', x0, y0, x1, y1) or ('cap', ax, ay, bx, by, rad) in board-relative mm."""
    bb = pad.GetBoundingBox()
    x0, x1 = to_mm(bb.GetLeft()) - G.OX, to_mm(bb.GetRight()) - G.OX
    y0, y1 = to_mm(bb.GetTop()) - G.OY, to_mm(bb.GetBottom()) - G.OY
    try:
        shape = pad.GetShape(pcbnew.F_Cu)
    except TypeError:
        shape = pad.GetShape()
    w, h = x1 - x0, y1 - y0
    if shape in (pcbnew.PAD_SHAPE_CIRCLE, pcbnew.PAD_SHAPE_OVAL):
        rad = min(w, h) / 2
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if w >= h:
            return ('cap', x0 + rad, cy, x1 - rad, cy, rad)
        return ('cap', cx, y0 + rad, cx, y1 - rad, rad)
    return ('rect', x0, y0, x1, y1)


def pad_layers(pad):
    return [i for i, l in enumerate((pcbnew.F_Cu, pcbnew.B_Cu)) if pad.IsOnLayer(l)]


def inside(geom, x, y, shrink=0.02):
    if geom[0] == 'rect':
        _, x0, y0, x1, y1 = geom
        return x0 + shrink <= x <= x1 - shrink and y0 + shrink <= y <= y1 - shrink
    _, ax, ay, bx, by, rad = geom
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy
    t = 0 if L2 == 0 else max(0, min(1, ((x - ax) * vx + (y - ay) * vy) / L2))
    return math.hypot(x - ax - t * vx, y - ay - t * vy) <= rad - shrink


def geom_cells(geom):
    if geom[0] == 'rect':
        _, x0, y0, x1, y1 = geom
    else:
        _, ax, ay, bx, by, rad = geom
        x0, y0, x1, y1 = min(ax, bx) - rad, min(ay, by) - rad, max(ax, bx) + rad, max(ay, by) + rad
    out = []
    for j in range(max(0, int(y0 / GRID) - 1), min(NY, int(y1 / GRID) + 2)):
        for i in range(max(0, int(x0 / GRID) - 1), min(NX, int(x1 / GRID) + 2)):
            if inside(geom, i * GRID, j * GRID):
                out.append((i, j))
    return out


DIRS = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
        (1, 1, 1.414), (1, -1, 1.414), (-1, 1, 1.414), (-1, -1, 1.414)]
VIA_COST = 14.0
TURN = 0.4


def astar(maps, cls, net, sources, targets, anchors, use_via=True):
    grid = maps.m[cls].reshape(2, NXY)
    g0, g1 = grid[0].tolist(), grid[1].tolist()
    lay = (g0, g1)
    vg = maps.m['via'].reshape(2, NXY)
    v0, v1 = vg[0].tolist(), vg[1].tolist()
    tset = set(targets)
    # coarse lower-bound heuristic: distance (in cells) from each BxB block to the nearest target block
    B = 10
    ncx, ncy = NX // B + 1, NY // B + 1
    tb = np.array(sorted({(i // B, j // B) for (_, i, j) in targets}), dtype=float)
    cx, cy = np.meshgrid(np.arange(ncx), np.arange(ncy))
    d = np.full(cx.shape, 1e9)
    for k in range(0, len(tb), 512):
        chunk = tb[k:k + 512]
        dd = np.sqrt((cx[..., None] - chunk[:, 0]) ** 2 + (cy[..., None] - chunk[:, 1]) ** 2).min(axis=2)
        d = np.minimum(d, dd)
    hmap = (np.maximum(d - 1.5, 0) * B).ravel().tolist()

    def h(i, j):
        return hmap[(j // B) * ncx + (i // B)]

    openh = []
    gbest = {}
    parent = {}
    for (l, i, j) in sources:
        idx = j * NX + i
        if lay[l][idx] not in (FREE, net):
            continue
        key = (l, idx)
        gbest[key] = 0.0
        parent[key] = None
        heapq.heappush(openh, (h(i, j), 0.0, l, i, j, -1))
    expanded = 0
    while openh:
        f, g, l, i, j, d = heapq.heappop(openh)
        idx = j * NX + i
        key = (l, idx)
        if g > gbest.get(key, 1e18):
            continue
        if (l, i, j) in tset:
            path = []
            while key is not None:
                ll, ii = key
                path.append((ll, ii % NX, ii // NX))
                key = parent[key]
            return path[::-1]
        expanded += 1
        if expanded > 2500000:
            return None
        pref_h = (l == 0)
        for di, (dx, dy, c) in enumerate(DIRS):
            ni, nj = i + dx, j + dy
            if ni < 0 or nj < 0 or ni >= NX or nj >= NY:
                continue
            nidx = nj * NX + ni
            v = lay[l][nidx]
            if v != FREE and v != net:
                continue
            cost = c
            if dx and not dy and not pref_h:
                cost *= 1.6
            elif dy and not dx and pref_h:
                cost *= 1.6
            if d >= 0 and d != di:
                cost += TURN
            ng = g + cost
            nkey = (l, nidx)
            if ng < gbest.get(nkey, 1e18):
                gbest[nkey] = ng
                parent[nkey] = key
                heapq.heappush(openh, (ng + h(ni, nj), ng, l, ni, nj, di))
        if use_via:
            ol = 1 - l
            if lay[ol][idx] in (FREE, net) and v0[idx] in (FREE, net) and v1[idx] in (FREE, net):
                ng = g + VIA_COST
                nkey = (ol, idx)
                if ng < gbest.get(nkey, 1e18):
                    gbest[nkey] = ng
                    parent[nkey] = key
                    heapq.heappush(openh, (ng + h(i, j), ng, ol, i, j, -1))
    return None


def simplify(path):
    """path [(l,i,j)] -> list of runs [(layer, [(i,j) corner points])] and via cells."""
    runs, vias = [], []
    cur = [path[0]]
    for p in path[1:]:
        if p[0] != cur[-1][0]:
            vias.append((p[1], p[2]))
            runs.append(cur)
            cur = [p]
        else:
            cur.append(p)
    runs.append(cur)
    out = []
    for run in runs:
        pts = [(run[0][1], run[0][2])]
        for k in range(1, len(run) - 1):
            a, b, c = run[k - 1], run[k], run[k + 1]
            if (b[1] - a[1], b[2] - a[2]) != (c[1] - b[1], c[2] - b[2]):
                pts.append((b[1], b[2]))
        if len(run) > 1:
            pts.append((run[-1][1], run[-1][2]))
        out.append((run[0][0], pts))
    return out, vias


def route(board, order, seed=0):
    rnd = random.Random(seed)
    maps = Maps()
    # board edge keep-out
    for k, arr in maps.m.items():
        r = EDGE + (HW.get(k, 0.4)) + MARGIN
        mask = (maps.X < r) | (maps.Y < r) | (maps.X > G.W - r) | (maps.Y > G.H - r)
        arr[:, mask] = BLOCK
    pads_by_net = {}
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            geom = pad_geom(pad)
            layers = pad_layers(pad)
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH or not pad.GetNetname():
                hole = to_mm(pad.GetDrillSize().x) / 2 if pad.HasHole() else 0
                if hole:
                    c = pad.GetPosition()
                    cx, cy = to_mm(c.x) - G.OX, to_mm(c.y) - G.OY
                    maps.capsule([0, 1], cx, cy, cx, cy, hole, BLOCK, extra=HOLE_CLR - CLR + 0.05)
                if layers and pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                    if geom[0] == 'rect':
                        maps.rect(layers, *geom[1:], BLOCK)
                    else:
                        maps.capsule(layers, *geom[1:], BLOCK)
                continue
            net = pad.GetNetCode()
            if geom[0] == 'rect':
                maps.rect(layers, *geom[1:], net)
            else:
                maps.capsule(layers, *geom[1:], net)
            if pad.HasHole():
                c = pad.GetPosition()
                cx, cy = to_mm(c.x) - G.OX, to_mm(c.y) - G.OY
                maps.capsule([0, 1], cx, cy, cx, cy, to_mm(pad.GetDrillSize().x) / 2 + 0.1, net,
                             extra=0.0)
                maps.hole_keepout(cx, cy, to_mm(pad.GetDrillSize().x) / 2)
            cells = [(l, i, j) for (i, j) in geom_cells(geom) for l in layers]
            c = pad.GetPosition()
            pads_by_net.setdefault(pad.GetNetname(), []).append(
                dict(cells=cells, cx=(to_mm(c.x) - G.OX) / GRID, cy=(to_mm(c.y) - G.OY) / GRID,
                     ref=fp.GetReference(), num=pad.GetNumber()))
    results, failed = [], []
    for name in order:
        pads = pads_by_net.get(name, [])
        if len(pads) < 2:
            continue
        net = board.FindNet(name).GetNetCode()
        width, vdia, vdrill, cls = net_rule(name)
        # Prim order: start from the pad nearest the centroid
        mx = sum(p['cx'] for p in pads) / len(pads)
        my = sum(p['cy'] for p in pads) / len(pads)
        pads = sorted(pads, key=lambda p: (p['cx'] - mx) ** 2 + (p['cy'] - my) ** 2)
        tree = list(pads[0]['cells'])
        anchors = [(pads[0]['cx'], pads[0]['cy'])]
        todo = pads[1:]
        while todo:
            todo.sort(key=lambda p: min((p['cx'] - a[0]) ** 2 + (p['cy'] - a[1]) ** 2 for a in anchors))
            p = todo.pop(0)
            attempt = [(cls, width, vdia, vdrill)]
            if cls == 'pwr':
                attempt.append(('sig', 0.25, 0.6, 0.3))
            path = None
            for acls, aw, avd, avdr in attempt:
                path = astar(maps, acls, net, p['cells'], tree, anchors)
                if path:
                    width, vdia, vdrill = aw, avd, avdr
                    break
            if not path:
                failed.append((name, p['ref'], p['num']))
                continue
            runs, vias = simplify(path)
            for layer, pts in runs:
                for a, b in zip(pts, pts[1:]):
                    maps.capsule([layer], a[0] * GRID, a[1] * GRID, b[0] * GRID, b[1] * GRID, width / 2, net)
                    results.append(('track', name, layer, a, b, width))
            for (i, j) in vias:
                maps.capsule([0, 1], i * GRID, j * GRID, i * GRID, j * GRID, vdia / 2, net)
                maps.hole_keepout(i * GRID, j * GRID, vdrill / 2)
                results.append(('via', name, (i, j), vdia, vdrill))
            tree += path + p['cells']
            anchors += [(i, j) for (_, i, j) in path[::4]] + [(p['cx'], p['cy'])]
            width, vdia, vdrill, cls = net_rule(name)
    return results, failed


def apply(board, results):
    for t in list(board.GetTracks()):
        board.Remove(t)
    for r in results:
        net = board.FindNet(r[1])
        if r[0] == 'track':
            _, _, layer, a, b, width = r
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(G.pt(a[0] * GRID, a[1] * GRID))
            t.SetEnd(G.pt(b[0] * GRID, b[1] * GRID))
            t.SetWidth(G.mm(width))
            t.SetLayer(pcbnew.F_Cu if layer == 0 else pcbnew.B_Cu)
            t.SetNet(net)
            board.Add(t)
        else:
            _, _, (i, j), dia, drill = r
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(G.pt(i * GRID, j * GRID))
            v.SetViaType(pcbnew.VIATYPE_THROUGH)
            v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
            try:
                v.SetWidth(G.mm(dia))
            except TypeError:
                v.SetWidth(pcbnew.F_Cu, G.mm(dia))
            v.SetDrill(G.mm(drill))
            v.SetNet(net)
            board.Add(v)


def net_order(board):
    first = ['USB_DP', 'USB_DM', 'USB_DP_MCU', 'USB_DM_MCU', 'XTAL1', 'XTAL2', 'UCAP', 'AREF']
    last = ['VBUS', 'VKVM', '+5V', 'GND']
    spans = {}
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            n = pad.GetNetname()
            if n:
                c = pad.GetPosition()
                spans.setdefault(n, []).append((to_mm(c.x), to_mm(c.y)))
    first = [G.kname(n) for n in first]
    last = [G.kname(n) for n in last]
    mid = [n for n in spans if n not in first and n not in last]
    mid.sort(key=lambda n: (max(p[0] for p in spans[n]) - min(p[0] for p in spans[n]))
             + (max(p[1] for p in spans[n]) - min(p[1] for p in spans[n])))
    return [n for n in first if n in spans] + mid + [n for n in last if n in spans]


ATTEMPTS = 12


def main():
    board = pcbnew.LoadBoard(G.PCB)
    base = net_order(board)
    order = base
    # every connection that fails raises its net's score; nets are routed by falling score,
    # so all nets that ever failed go first, not only the last attempt's failures.
    # From the 5th attempt on, ties among failed nets are broken at random.
    score = dict.fromkeys(base, 0.0)
    rnd = random.Random(1)
    best = None
    for attempt in range(ATTEMPTS):
        results, failed = route(board, order, seed=attempt)
        print('attempt %d: %d items, %d failed %s' % (attempt, len(results), len(failed), failed[:6]))
        if best is None or len(failed) < len(best[1]):
            best = (results, failed)
        if not failed:
            break
        for f in failed:
            score[f[0]] += 1
        jitter = {n: (rnd.random() * 0.9 if attempt >= 4 and score[n] else 0.0) for n in base}
        order = sorted(base, key=lambda n: (-(score[n] + jitter[n]), base.index(n)))
    apply(board, best[0])
    pcbnew.SaveBoard(G.PCB, board)
    G.write_project()
    vias = sum(1 for r in best[0] if r[0] == 'via')
    print('saved: %d track segments, %d vias, failed=%s' % (len(best[0]) - vias, vias, best[1]))


if __name__ == '__main__':
    main()
