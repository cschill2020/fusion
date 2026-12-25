"""Pure-Python helpers for PanelNester (no Fusion imports, unit-testable).

All lengths here are in whatever unit the caller uses (PanelNester passes inches).
"""
import math
import random


# ---------------------------------------------------------------- geometry 2D
def convex_hull(points):
    """Andrew's monotone chain. points: iterable of (x, y). Returns CCW hull."""
    pts = sorted(set((round(x, 9), round(y, 9)) for x, y in points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def min_area_rect(points):
    """Minimum-area enclosing rectangle of 2D points.

    Returns (angle, min_a, min_b, length, width) where the rectangle's long side
    is along direction (cos(angle), sin(angle)); (min_a, min_b) are the minimum
    coordinates of the points in that rotated frame (a along the long side,
    b along the perpendicular), so the rectangle is
    [min_a, min_a + length] x [min_b, min_b + width] in rotated coordinates.
    Ties prefer angles that are already axis-aligned.
    """
    hull = convex_hull(points)
    if len(hull) == 0:
        raise ValueError('no points')
    if len(hull) == 1:
        return 0.0, hull[0][0], hull[0][1], 0.0, 0.0
    cands = {0.0, math.pi / 2}
    n = len(hull)
    for i in range(n):
        x1, y1 = hull[i]
        x2, y2 = hull[(i + 1) % n]
        if (x2 - x1) ** 2 + (y2 - y1) ** 2 > 1e-18:
            cands.add(math.atan2(y2 - y1, x2 - x1) % math.pi)
    best = None
    for ang in sorted(cands):
        c, s = math.cos(ang), math.sin(ang)
        a = [x * c + y * s for x, y in hull]
        b = [-x * s + y * c for x, y in hull]
        da, db = max(a) - min(a), max(b) - min(b)
        area = da * db
        # prefer axis aligned when areas tie (within 1e-6 relative)
        axis_pen = 0 if min(abs(ang), abs(ang - math.pi / 2), abs(ang - math.pi)) < 1e-9 else 1
        key = (round(area, 6), axis_pen)
        if best is None or key < best[0]:
            best = (key, ang, min(a), min(b), da, db)
    _, ang, mina, minb, da, db = best
    if db > da:  # make 'length' the long side
        ang2 = ang + math.pi / 2
        c, s = math.cos(ang2), math.sin(ang2)
        a = [x * c + y * s for x, y in hull]
        b = [-x * s + y * c for x, y in hull]
        return ang2, min(a), min(b), max(a) - min(a), max(b) - min(b)
    return ang, mina, minb, da, db


# ------------------------------------------------------------ grouping
def cluster_values(values, tol):
    """Group sorted values whose neighbours are within tol. Returns list of
    (representative_mean, [indices])."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    groups = []
    for i in order:
        if groups and values[i] - values[groups[-1][-1]] <= tol:
            groups[-1].append(i)
        else:
            groups.append([i])
    return [(sum(values[i] for i in g) / len(g), g) for g in groups]


# ------------------------------------------------------------- nesting
def _pack_ordered(items, SW, SH, gap):
    """MaxRects best-short-side-fit. items: dicts with 'l' (along X), 'w',
    'rot_ok'. Returns list of sheets; each a list of (item, x, y, rotated),
    x/y measured inside the usable area (SW x SH)."""
    sheets, remaining = [], list(items)
    while remaining:
        free = [(0.0, 0.0, SW + gap, SH + gap)]
        placed, left = [], []
        for it in remaining:
            best = None
            opts = [(it['l'] + gap, it['w'] + gap, False)]
            if it.get('rot_ok'):
                opts.append((it['w'] + gap, it['l'] + gap, True))
            for fx, fy, fw, fh in free:
                for w, h, r in opts:
                    if w <= fw + 1e-9 and h <= fh + 1e-9:
                        key = (min(fw - w, fh - h), max(fw - w, fh - h), r, fy, fx)
                        if best is None or key < best[0]:
                            best = (key, fx, fy, w, h, r)
            if best is None:
                left.append(it)
                continue
            _, x, y, w, h, r = best
            placed.append((it, x, y, r))
            nf = []
            for fr in free:
                fx, fy, fw, fh = fr
                if x >= fx + fw or x + w <= fx or y >= fy + fh or y + h <= fy:
                    nf.append(fr)
                    continue
                if x > fx:
                    nf.append((fx, fy, x - fx, fh))
                if x + w < fx + fw:
                    nf.append((x + w, fy, fx + fw - x - w, fh))
                if y > fy:
                    nf.append((fx, fy, fw, y - fy))
                if y + h < fy + fh:
                    nf.append((fx, y + h, fw, fy + fh - y - h))
            free = []
            for i, a in enumerate(nf):
                dup = False
                for j, b in enumerate(nf):
                    if j == i:
                        continue
                    inside = (b[0] <= a[0] + 1e-9 and b[1] <= a[1] + 1e-9 and
                              b[0] + b[2] >= a[0] + a[2] - 1e-9 and b[1] + b[3] >= a[1] + a[3] - 1e-9)
                    if inside and (b != a or j < i):
                        dup = True
                        break
                if not dup:
                    free.append(a)
        if not placed:
            raise ValueError('Part does not fit on a sheet: %s' % left[0].get('name'))
        sheets.append(placed)
        remaining = left
    return sheets


def pack_best(items, SW, SH, gap, tries=300, seed=1):
    """Try several orderings; keep fewest sheets, then the emptiest last sheet."""
    if not items:
        return []
    rnd = random.Random(seed)
    orders = [
        sorted(items, key=lambda it: (-it['l'] * it['w'], -it['l'])),
        sorted(items, key=lambda it: (-it['w'], -it['l'])),
        sorted(items, key=lambda it: (-it['l'], -it['w'])),
        sorted(items, key=lambda it: (-max(it['l'], it['w']), -it['l'] * it['w'])),
    ]
    for _ in range(tries):
        o = list(items)
        rnd.shuffle(o)
        o.sort(key=lambda it: -(it['l'] * it['w']) * rnd.uniform(0.6, 1.4))
        orders.append(o)
    best, best_key = None, None
    for o in orders:
        s = _pack_ordered(o, SW, SH, gap)
        last = sum((it['l'] + gap) * (it['w'] + gap) for it, _, _, _ in s[-1])
        n_rot = sum(1 for sh in s for _, _, _, r in sh if r)
        key = (len(s), last, n_rot)
        if best_key is None or key < best_key:
            best, best_key = s, key
    return best


def fits(l, w, SW, SH, rot_ok):
    return (l <= SW + 1e-9 and w <= SH + 1e-9) or (rot_ok and w <= SW + 1e-9 and l <= SH + 1e-9)
