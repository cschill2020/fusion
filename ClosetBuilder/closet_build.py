"""Fusion side of ClosetBuilder: CB_ parameters, cleanup, component tree, shelf pin holes."""
import adsk.core
import adsk.fusion

from . import closet_plan

IN = 2.54
BUILD_NAME = 'Closet Build'
NEST_NAME = 'Panel Nest'

# name: (expression, unit, comment). Values are created only when missing and never
# overwritten; comments are refreshed on every build so each parameter is described.
GLOBAL_PARAMS = [
    ('Width', '96 in', 'in', 'overall outside width'),
    ('Height', '79 in', 'in', 'overall height'),
    ('Depth', '22 in', 'in', 'depth, front edge to wall'),
    ('DrawerZoneH', '32 in', 'in', 'top of the fixed shelf, from the floor'),
    ('ToeH', '3.5 in', 'in', 'toe kick height'),
    ('ToeSetback', '3 in', 'in', 'toe kick recess from the front'),
    ('CaseT', '0.703 in', 'in', 'carcass plywood thickness'),
    ('BackT', '0.25 in', 'in', 'back panel thickness, used when CB_BackStyle = 0'),
    ('FrontT', '0.703 in', 'in', 'drawer front thickness'),
    ('BoxT', '0.5 in', 'in', 'drawer box side thickness'),
    ('BottomT', '0.25 in', 'in', 'drawer bottom thickness'),
    ('NailerH', '3.5 in', 'in', 'nailer strip height, used when CB_BackStyle = 1'),
    ('SlideClr', '0.5 in', 'in', 'drawer slide clearance per side'),
    ('Reveal', '0.125 in', 'in', 'gap between drawer fronts'),
    ('HatShelfGap', '11 in', 'in', 'clear space above the hat shelf'),
    ('RodDrop', '2 in', 'in', 'rod centre below its shelf'),
    ('RodDia', '1.0625 in', 'in', 'closet rod diameter'),
    ('PinDia', '5 mm', 'mm', 'shelf pin hole diameter'),
    ('PinDepth', '0.3125 in', 'in', 'shelf pin hole depth (keep under half of CaseT)'),
    ('PinSpacing', '32 mm', 'mm', 'vertical pitch of shelf pin holes'),
    ('PinSetback', '37 mm', 'mm', 'hole row distance from front and back edges'),
    ('PinMargin', '2 in', 'in', 'no holes within this distance of fixed shelves'),
    ('PantsH', '3 in', 'in', 'height of the pants slider placeholder (section type 3)'),
    ('BackStyle', '1', '', '0=1/4 back, 1=nailers, 2=none'),
    ('FullHeight', '1', '', '1=full-height sides, 0=stacked lower/upper boxes'),
    ('SharedSides', '1', '', '1=shared partitions, 0=separate boxes'),
]
UNITLESS = {'BackStyle', 'FullHeight', 'SharedSides'}

SECTION_COMMENTS = {
    'Width': ('in', 'inside width, 0=share leftover'),
    'Lower': ('', '0=drawers 1=shelves on pins 2=open 3=pants slider'),
    'LowerQty': ('', 'number of drawers or shelves below the fixed shelf'),
    'Upper': ('', '0=hat shelf+rod 1=shelves on pins 2=double rod'),
    'UpperQty': ('', 'number of shelves above the fixed shelf'),
}
DEFAULT_SECTIONS = [
    ('0 in', '1', '2', '0', '1'),     # L: shelves on pins below, rod above
    ('18 in', '0', '4', '1', '4'),    # M1: drawers below, shelves above
    ('18 in', '3', '0', '1', '4'),    # M2: pants slider below, shelves above
    ('0 in', '1', '2', '0', '1'),     # R: shelves on pins below, rod above
]
SECTION_TEMPLATE = ('0 in', '1', '2', '1', '3')
NUM_SECTIONS_COMMENT = 'number of sections, left to right; Build creates CB_Sn_ parameters for new ones'

# CB_ parameters left by earlier scripts; ClosetBuilder ignores them
LEGACY_COMMENTS = {
    'CB_BedSize': 'not used (left from an earlier script); safe to delete',
    'CB_SheetX': 'not used: Nest Panels takes the sheet size from its dialog; safe to delete',
    'CB_SheetY': 'not used: Nest Panels takes the sheet size from its dialog; safe to delete',
    'CB_NestMargin': 'not used: Nest Panels takes the margin from its dialog; safe to delete',
    'CB_NestGap': 'not used: Nest Panels takes the part gap from its dialog; safe to delete',
}


def _v(x):
    return adsk.core.ValueInput.createByReal(x * IN)


def _p(x, y, z):
    return adsk.core.Point3D.create(x * IN, y * IN, z * IN)


def get_design(app):
    return adsk.fusion.Design.cast(app.activeDocument.products.itemByProductType('DesignProductType'))


# ---------------------------------------------------------------- parameters
def ensure_params(design):
    """Create any missing CB_ parameters and (re)write the description of every CB_
    parameter. Returns the names created."""
    P = design.userParameters
    made = []

    def add(name, expr, unit, comment):
        p = P.itemByName(name)
        if p is None:
            P.add(name, adsk.core.ValueInput.createByString(expr), unit, comment)
            made.append(name)
        elif p.comment != comment:
            p.comment = comment

    for k, expr, unit, comment in GLOBAL_PARAMS:
        add('CB_' + k, expr, unit, comment)
    add('CB_NumSections', str(len(DEFAULT_SECTIONS)), '', NUM_SECTIONS_COMMENT)
    ns = int(round(P.itemByName('CB_NumSections').value))
    tags = section_tags(ns)
    keys = ('Width', 'Lower', 'LowerQty', 'Upper', 'UpperQty')
    for i in range(1, ns + 1):
        vals = DEFAULT_SECTIONS[i - 1] if i <= len(DEFAULT_SECTIONS) else SECTION_TEMPLATE
        for k, expr in zip(keys, vals):
            unit, comment = SECTION_COMMENTS[k]
            add('CB_S%d_%s' % (i, k), expr, unit, 'section %d (%s): %s' % (i, tags[i - 1], comment))
    # describe parameters that the current layout does not use
    for j in range(P.count):
        p = P.item(j)
        name = p.name
        if name in LEGACY_COMMENTS:
            comment = LEGACY_COMMENTS[name]
        elif name.startswith('CB_S') and '_' in name[4:]:
            num = name[4:].split('_', 1)[0]
            if not num.isdigit() or int(num) <= ns:
                continue
            comment = 'not used while CB_NumSections is below %s' % num
        else:
            continue
        if p.comment != comment:
            p.comment = comment
    return made


def read_params(design):
    P = design.userParameters
    g = {}
    for k, _, _, _ in GLOBAL_PARAMS:
        v = P.itemByName('CB_' + k).value
        g[k] = v if k in UNITLESS else v / IN
    ns = int(round(P.itemByName('CB_NumSections').value))
    sections = []
    for i in range(1, ns + 1):
        def val(k, length=False):
            v = P.itemByName('CB_S%d_%s' % (i, k)).value
            return v / IN if length else v
        sections.append(dict(Width=val('Width', True), Lower=val('Lower'), LowerQty=val('LowerQty'),
                             Upper=val('Upper'), UpperQty=val('UpperQty')))
    return g, sections


def section_tags(n):
    if n == 1:
        return ['C']
    if n == 2:
        return ['L', 'R']
    if n == 3:
        return ['L', 'M', 'R']
    return ['L'] + ['M%d' % i for i in range(1, n - 1)] + ['R']


# ---------------------------------------------------------------- geometry
def _new_comp(parent, name):
    occ = parent.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    occ.component.name = name
    return occ.component


def _offset_plane(comp, base, off):
    if abs(off) < 1e-9:
        return base
    pi = comp.constructionPlanes.createInput()
    pi.setByOffset(base, _v(off))
    pl = comp.constructionPlanes.add(pi)
    pl.isLightBulbOn = False
    return pl


def _make_part(parent, name, p):
    comp = _new_comp(parent, name)
    new_body = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
    if p['kind'] == 'rod':
        sk = comp.sketches.add(_offset_plane(comp, comp.yZConstructionPlane, p['x']))
        r = p['dy'] / 2
        c = sk.modelToSketchSpace(_p(p['x'], p['y'] + r, p['z'] + r))
        sk.sketchCurves.sketchCircles.addByCenterRadius(c, r * IN)
        dist = p['dx']
    else:
        sk = comp.sketches.add(_offset_plane(comp, comp.xYConstructionPlane, p['z']))
        a = sk.modelToSketchSpace(_p(p['x'], p['y'], p['z']))
        b = sk.modelToSketchSpace(_p(p['x'] + p['dx'], p['y'] + p['dy'], p['z']))
        sk.sketchCurves.sketchLines.addTwoPointRectangle(a, b)
        dist = p['dz']
    ext = comp.features.extrudeFeatures.addSimple(sk.profiles.item(0), _v(dist), new_body)
    ext.bodies.item(0).name = name
    sk.isLightBulbOn = False
    return comp


def _cut_holes(comp, h):
    body = comp.bRepBodies.item(0)
    v0 = body.volume
    sk = comp.sketches.add(_offset_plane(comp, comp.yZConstructionPlane, h['x']))
    sk.name = 'Shelf pin holes'
    r = h['dia'] / 2 * IN
    for z in h['zs']:
        for y in h['ys']:
            sk.sketchCurves.sketchCircles.addByCenterRadius(sk.modelToSketchSpace(_p(h['x'], y, z)), r)
    profs = adsk.core.ObjectCollection.create()
    for i in range(sk.profiles.count):
        profs.add(sk.profiles.item(i))
    ext = comp.features.extrudeFeatures
    ei = ext.createInput(profs, adsk.fusion.FeatureOperations.CutFeatureOperation)
    direction = (adsk.fusion.ExtentDirections.PositiveExtentDirection if h['dir'] > 0
                 else adsk.fusion.ExtentDirections.NegativeExtentDirection)
    ei.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(_v(h['depth'])), direction)
    ei.participantBodies = [body]
    f = ext.add(ei)
    f.name = 'Shelf pin holes'
    sk.isLightBulbOn = False
    return body.volume < v0 - 1e-9, len(h['zs']) * len(h['ys'])


def _remove_old_build(design):
    root = design.rootComponent
    for i in range(root.occurrences.count - 1, -1, -1):
        if root.occurrences.item(i).component.name == BUILD_NAME:
            root.occurrences.item(i).deleteMe()
    tl = design.timeline
    for i in range(tl.timelineGroups.count - 1, -1, -1):
        if tl.timelineGroups.item(i).name == BUILD_NAME:
            tl.timelineGroups.item(i).deleteMe(True)


# ---------------------------------------------------------------- entry point
def build(app):
    design = get_design(app)
    if design is None:
        raise ValueError('Open a design first.')
    if design.designIntent == adsk.fusion.DesignIntentTypes.PartDesignIntentType:
        design.designIntent = adsk.fusion.DesignIntentTypes.HybridDesignIntentType
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    created = ensure_params(design)
    g, sections = read_params(design)
    parts, holes, warn, widths = closet_plan.plan(g, sections)

    _remove_old_build(design)
    root = design.rootComponent
    build_comp = _new_comp(root, BUILD_NAME)
    tags = section_tags(len(sections))
    holders = {}

    def holder(path):
        key = tuple(path)
        if key not in holders:
            parent = build_comp if len(path) == 1 else holder(path[:-1])
            holders[key] = _new_comp(parent, path[-1])
        return holders[key]

    uprights = {}
    for p in parts:
        if p['group'] == 'Uprights':
            uprights[p['name']] = _make_part(holder(['Uprights']), p['name'], p)
            continue
        tag = tags[p['group']]
        carcass = 'Carcass ' + tag
        if '|' in p['name']:
            dn, piece = p['name'].split('|')
            _make_part(holder([carcass, '%s %s' % (tag, dn)]), '%s %s %s' % (tag, dn, piece), p)
        else:
            _make_part(holder([carcass]), '%s %s' % (tag, p['name']), p)

    n_holes, failed = 0, []
    for h in holes:
        ok, cnt = _cut_holes(uprights[h['part']], h)
        n_holes += cnt
        if not ok:
            failed.append(h['part'])

    nest_exists = any(root.occurrences.item(i).component.name == NEST_NAME for i in range(root.occurrences.count))
    lines = ['Built %d sections, %d parts, %d shelf pin holes.' % (len(sections), len(parts), n_holes),
             'Inside widths: ' + ', '.join('%s %.3f in' % (t, w) for t, w in zip(tags, widths))]
    if created:
        lines.append('Created %d missing parameters (Modify > Change Parameters, CB_...).' % len(created))
    if warn:
        lines.append('Warnings: ' + '; '.join(warn))
    if failed:
        lines.append('Shelf pin cuts that removed nothing: ' + ', '.join(failed))
    if nest_exists:
        lines.append('The Panel Nest is now out of date: run Nest Panels to refresh sheets and setups.')
    return '\n'.join(lines)
