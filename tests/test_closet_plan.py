"""Layout checks for ClosetBuilder's planner: no overlapping parts, holes inside their panels."""
import itertools
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ClosetBuilder'))
from closet_plan import plan  # noqa: E402

G = dict(Width=96, Height=79, Depth=22, DrawerZoneH=32, ToeH=3.5, ToeSetback=3, CaseT=0.703, BackT=0.25, FrontT=0.703,
         BoxT=0.5, BottomT=0.25, NailerH=3.5, SlideClr=0.5, Reveal=0.125, HatShelfGap=11, RodDrop=2, RodDia=1.0625,
         BackStyle=1, FullHeight=1, SharedSides=1, PinDia=5 / 25.4, PinDepth=0.3125, PinSpacing=32 / 25.4,
         PinSetback=37 / 25.4, PinMargin=2.0, PantsH=3.0)
SECTIONS = [dict(Width=0, Lower=1, LowerQty=2, Upper=0, UpperQty=1),
            dict(Width=18, Lower=0, LowerQty=4, Upper=1, UpperQty=4),
            dict(Width=18, Lower=3, LowerQty=0, Upper=1, UpperQty=4),
            dict(Width=0, Lower=1, LowerQty=2, Upper=0, UpperQty=1)]


def box(p):
    return (p['x'], p['x'] + p['dx'], p['y'], p['y'] + p['dy'], p['z'], p['z'] + p['dz'])


def main():
    for full, shared, back in itertools.product((1, 0), (1, 0), (0, 1, 2)):
        g = dict(G, FullHeight=full, SharedSides=shared, BackStyle=back)
        parts, holes, warn, widths = plan(g, SECTIONS)
        assert not warn, warn
        assert abs(max(p['x'] + p['dx'] for p in parts) - g['Width']) < 1e-9
        for p, q in itertools.combinations(parts, 2):
            a, b = box(p), box(q)
            assert not all(min(a[2 * i + 1], b[2 * i + 1]) - max(a[2 * i], b[2 * i]) > 1e-6 for i in range(3)), \
                (p['group'], p['name'], q['group'], q['name'])
        uprights = {p['name']: p for p in parts if p['group'] == 'Uprights'}
        for h in holes:
            u = uprights[h['part']]
            face = u['x'] if h['dir'] > 0 else u['x'] + u['dx']
            assert abs(h['x'] - face) < 1e-9
            assert all(u['z'] < z < u['z'] + u['dz'] for z in h['zs'])
            assert 2 * h['depth'] < g['CaseT']
    print('closet plan tests pass')


if __name__ == '__main__':
    main()
