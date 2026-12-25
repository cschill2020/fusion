"""Closet layout planner (pure Python, inches). Shared by the Fusion build script."""

PIN_STEP_DEFAULT = 32 / 25.4


def plan(g, sections):
    T, D, H, W = g['CaseT'], g['Depth'], g['Height'], g['Width']
    TOE, DZ, RV = g['ToeH'], g['DrawerZoneH'], g['Reveal']
    back = int(round(g['BackStyle']))
    full = int(round(g['FullHeight'])) == 1
    shared = int(round(g['SharedSides'])) == 1
    pin_d, pin_depth = g['PinDia'], g['PinDepth']
    pin_step, pin_set, pin_margin = g['PinSpacing'], g['PinSetback'], g['PinMargin']
    n = len(sections)
    warn, parts, holes = [], [], []

    def add(group, name, x, y, z, dx, dy, dz, mat, kind='box'):
        if min(dx, dy, dz) <= 0:
            warn.append('%s %s has zero/negative size' % (group, name))
            return
        parts.append(dict(group=group, name=name, x=x, y=y, z=z, dx=dx, dy=dy, dz=dz, mat=mat, kind=kind))

    n_pan = n + 1 if shared else 2 * n
    interior_total = W - n_pan * T
    fixed = sum(s['Width'] for s in sections if s['Width'] > 0)
    n_auto = sum(1 for s in sections if s['Width'] <= 0)
    auto_w = (interior_total - fixed) / n_auto if n_auto else 0
    if n_auto == 0 and abs(interior_total - fixed) > 0.01:
        warn.append('Section widths add to %.3f but %.3f available' % (fixed, interior_total))
    widths = [s['Width'] if s['Width'] > 0 else auto_w for s in sections]

    # panels: list of x of each vertical panel; for each section the (left, right) panel index
    secs, panels, sec_pan = [], [], []
    x = 0.0
    for i, iw in enumerate(widths):
        if not shared or i == 0:
            panels.append(x)
            x += T
        lp = len(panels) - 1
        left = x
        x += iw
        secs.append((left, iw))
        panels.append(x)
        sec_pan.append((lp, len(panels) - 1))
        x += T

    def front_span(i):
        left, iw = secs[i]
        if shared:
            l = left - (T if i == 0 else T / 2)
            r = left + iw + (T if i == n - 1 else T / 2)
        else:
            l, r = left - T, left + iw + T
        return l + RV / 2, r - RV / 2

    back_d = {0: g['BackT'], 1: T, 2: 0.0}[back]
    horiz_d = D - g['BackT'] if back == 0 else D
    shelf_y, shelf_d = 0.25, D - back_d - 0.5
    slide = max([s for s in (10, 12, 14, 16, 18, 20, 22, 24) if s <= D - back_d - 1.0] or [10])

    zones = [('Carcass', 0.0, H)] if full else [('Lower', 0.0, DZ), ('Upper', DZ, H)]
    upright_name = {}
    for zname, z0, z1 in zones:
        for k, px in enumerate(panels):
            label = 'End panel' if k in (0, len(panels) - 1) else ('Partition' if shared else 'Side')
            nm = '%s %d' % (label, k + 1) if full else '%s %s %d' % (zname, label, k + 1)
            upright_name[(k, zname)] = nm
            add('Uprights', nm, px, 0, z0, T, D, z1 - z0, '3/4 ply')

    def zone_of(z):
        for zname, z0, z1 in zones:
            if z0 <= z <= z1:
                return zname
        return zones[-1][0]

    def pin_grid(z_lo, z_hi):
        """Hole centre heights between two clear faces, on the pin pitch."""
        zs = []
        z = z_lo + pin_margin
        while z <= z_hi - pin_margin + 1e-9:
            zs.append(z)
            z += pin_step
        return zs

    def add_pin_holes(i, z_lo, z_hi):
        zs = pin_grid(z_lo, z_hi)
        if not zs:
            return []
        ys = [pin_set, D - back_d - pin_set]
        lp, rp = sec_pan[i]
        zname = zone_of((z_lo + z_hi) / 2)
        # left panel: its right face, cut toward -X; right panel: its left face, cut toward +X
        holes.append(dict(part=upright_name[(lp, zname)], x=panels[lp] + T, dir=-1, ys=ys, zs=zs, dia=pin_d, depth=pin_depth))
        holes.append(dict(part=upright_name[(rp, zname)], x=panels[rp], dir=+1, ys=ys, zs=zs, dia=pin_d, depth=pin_depth))
        return zs

    def shelves_on_pins(zs, count, z_lo, z_hi):
        """Pick shelf bottoms resting on pins, spread evenly between z_lo and z_hi."""
        out = []
        if not zs or count <= 0:
            return out
        sp = (z_hi - z_lo) / (count + 1)
        used = set()
        for k in range(1, count + 1):
            want = z_lo + k * sp - T / 2
            cand = sorted(range(len(zs)), key=lambda j: abs(zs[j] + pin_d / 2 - want))
            for j in cand:
                if j not in used:
                    used.add(j)
                    out.append(zs[j] + pin_d / 2)
                    break
        return sorted(out)

    for i, (left, iw) in enumerate(secs):
        s = sections[i]
        grp = i
        if full:
            fixed_h = [('Bottom', TOE), ('Top', H - T), ('Fixed shelf', DZ - T)]
            boxes = [(TOE, H)]
        else:
            fixed_h = [('Lower bottom', TOE), ('Lower top', DZ - T), ('Upper bottom', DZ), ('Upper top', H - T)]
            boxes = [(TOE, DZ), (DZ, H)]
        for nm, z in fixed_h:
            add(grp, nm, left, 0, z, iw, horiz_d, T, '3/4 ply')
        add(grp, 'Toe kick', left, g['ToeSetback'], 0, iw, T, TOE, '3/4 ply')
        for bi, (bz0, bz1) in enumerate(boxes):
            sfx = '' if len(boxes) == 1 else ' %d' % (bi + 1)
            if back == 0:
                add(grp, 'Back' + sfx, left, D - g['BackT'], bz0, iw, g['BackT'], bz1 - bz0, '1/4 ply')
            elif back == 1:
                add(grp, 'Nailer low' + sfx, left, D - T, bz0 + T, iw, T, g['NailerH'], '3/4 ply')
                add(grp, 'Nailer high' + sfx, left, D - T, bz1 - T - g['NailerH'], iw, T, g['NailerH'], '3/4 ply')

        lo_bot, lo_top = TOE + T, DZ - T
        lt, lq = int(round(s['Lower'])), int(round(s['LowerQty']))
        if lt == 0 and lq > 0:                       # drawers
            fl, fr = front_span(i)
            avail = (DZ - RV / 2) - TOE
            fh = (avail - (lq - 1) * RV) / lq
            bh = fh - 1.75
            if bh < 2.5:
                warn.append('Section %d: drawers too short' % (i + 1))
            bwb = iw - 2 * g['SlideClr']
            bx = left + g['SlideClr']
            BT = g['BoxT']
            for d in range(lq):
                fz = TOE + d * (fh + RV)
                dn = 'Drawer %d' % (d + 1)
                add(grp, dn + '|Front', fl, -g['FrontT'], fz, fr - fl, g['FrontT'], fh, '3/4 ply')
                zb = fz + (fh - bh) / 2
                add(grp, dn + '|Side L', bx, 0, zb, BT, slide, bh, '1/2 BB')
                add(grp, dn + '|Side R', bx + bwb - BT, 0, zb, BT, slide, bh, '1/2 BB')
                add(grp, dn + '|Box front', bx + BT, 0, zb, bwb - 2 * BT, BT, bh, '1/2 BB')
                add(grp, dn + '|Box back', bx + BT, slide - BT, zb, bwb - 2 * BT, BT, bh, '1/2 BB')
                add(grp, dn + '|Bottom', bx + BT, BT, zb + 0.25, bwb - 2 * BT, slide - 2 * BT, g['BottomT'], '1/4 ply')
        elif lt == 1:                                 # adjustable shelves on pins
            zs = add_pin_holes(i, lo_bot, lo_top)
            for k, zb in enumerate(shelves_on_pins(zs, lq, lo_bot, lo_top)):
                add(grp, 'Lower shelf %d' % (k + 1), left + 0.03125, shelf_y, zb, iw - 0.0625, shelf_d, T, '3/4 ply')
        elif lt == 3:                                 # pull-out pants rack (bought hardware)
            ph = g['PantsH']
            add(grp, 'Pants slider (buy)', left + 0.0625, 0.5, lo_top - 0.25 - ph, iw - 0.125, D - back_d - 1.0, ph,
                'hardware (buy)', kind='hardware')

        up_bot = DZ if full else DZ + T
        up_top = H - T
        ut, uq = int(round(s['Upper'])), int(round(s['UpperQty']))
        rod_len = iw - 0.125
        rod_y = (D - back_d) / 2

        def rod(nm, zc):
            add(grp, nm, left + 0.0625, rod_y - g['RodDia'] / 2, zc - g['RodDia'] / 2, rod_len, g['RodDia'],
                g['RodDia'], 'rod (buy)', kind='rod')
        if ut in (0, 2):
            hz = up_top - g['HatShelfGap'] - T
            add(grp, 'Hat shelf', left + 0.03125, shelf_y, hz, iw - 0.0625, shelf_d, T, '3/4 ply')
            rod('Closet rod', hz - g['RodDrop'])
            if ut == 2:
                mid = up_bot + (hz - up_bot) / 2
                add(grp, 'Mid shelf', left + 0.03125, shelf_y, mid, iw - 0.0625, shelf_d, T, '3/4 ply')
                rod('Lower rod', mid - g['RodDrop'])
        elif ut == 1:
            zs = add_pin_holes(i, up_bot, up_top)
            for k, zb in enumerate(shelves_on_pins(zs, uq, up_bot, up_top)):
                add(grp, 'Shelf %d' % (k + 1), left + 0.03125, shelf_y, zb, iw - 0.0625, shelf_d, T, '3/4 ply')
    return parts, holes, warn, widths
