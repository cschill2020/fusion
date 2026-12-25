"""Fusion-side work for PanelNester: find flat panels, nest copies on sheets,
create CAM setups. All public option values are in inches; Fusion's internal
length unit is centimetres."""
import json
import math
import re
import uuid

import adsk.core
import adsk.fusion
import adsk.cam

from . import nestcore

IN = 2.54
BODY_PREFIX = 'PN '
STOCK_PREFIX = 'PN STOCK '
SETUP_PREFIX = 'PN '
NEST_FEATURE = 'Panel Nest'
LEGACY_RE = re.compile(r'^S\d+ \| ')      # bodies from the earlier closet nest script


class Options:
    def __init__(self, **kw):
        # sheets / nesting (inches)
        self.sheet_x = 48.0
        self.sheet_y = 48.0
        self.margin = 0.375
        self.gap = 0.5
        self.rotation = 'needed'          # 'none' | 'needed' | 'all'
        # panel detection
        self.thick_tol = 0.005
        self.min_thick = 0.1
        self.max_thick = 2.0
        self.visible_only = True
        self.skip_prefixes = 'PN ;STOCK '
        # machining
        self.create_setups = True
        self.tool_library = 'systemlibraryroot://Samples/Milling Tools (Inch)'
        self.tool_search = 'compression'
        self.tool_description = '1/4 in spiral compression (PanelNester)'
        self.tool_number = 0               # 0 = keep the library tool's number
        self.tool_flute = 0.875
        self.rpm = 18000
        self.feed = 200.0                  # in/min
        self.plunge = 60.0                 # in/min
        self.passes = 2
        self.spoil = 0.02
        self.tabs = True
        self.tab_w = 0.375
        self.tab_h = 0.08
        self.tab_spacing = 12.0
        self.program_start = 2001
        for k, v in kw.items():
            setattr(self, k, v)


# ---------------------------------------------------------------- helpers
def _pt(x, y, z):
    return adsk.core.Point3D.create(x, y, z)


def _vec(x, y, z):
    return adsk.core.Vector3D.create(x, y, z)


def _sub(a, b):
    return _vec(a.x - b.x, a.y - b.y, a.z - b.z)


def _dot(v, w):
    return v.x * w.x + v.y * w.y + v.z * w.z


def _perp(n):
    a = _vec(1, 0, 0) if abs(n.x) < 0.9 else _vec(0, 1, 0)
    d = _dot(a, n)
    u = _vec(a.x - n.x * d, a.y - n.y * d, a.z - n.z * d)
    u.normalize()
    return u


def _comb(o, terms):
    x, y, z = o.x, o.y, o.z
    for v, s in terms:
        x += v.x * s
        y += v.y * s
        z += v.z * s
    return _pt(x, y, z)


def get_design(app):
    return adsk.fusion.Design.cast(app.activeDocument.products.itemByProductType('DesignProductType'))


def get_cam(app):
    return adsk.cam.CAM.cast(app.activeDocument.products.itemByProductType('CAMProductType'))


def body_label(b):
    occ = b.assemblyContext
    if not occ:
        return b.name
    cname = occ.component.name
    return cname if b.name == cname else '%s / %s' % (cname, b.name)


# ---------------------------------------------------------- body collection
def _skip_name(name, prefixes):
    if LEGACY_RE.match(name):
        return True
    return any(p and name.startswith(p) for p in prefixes)


def collect_bodies(design, opts, selected=None):
    prefixes = [p for p in (s.strip('\n') for s in opts.skip_prefixes.split(';')) if p.strip()]
    root = design.rootComponent
    out, seen = [], set()

    def add(b):
        if b is None or not b.isSolid:
            return
        key = b.entityToken
        if key in seen:
            return
        seen.add(key)
        if _skip_name(b.name, prefixes):
            return
        if opts.visible_only and not b.isVisible:
            return
        out.append(b)

    def add_occ(o):
        for i in range(o.bRepBodies.count):
            add(o.bRepBodies.item(i))
        for i in range(o.childOccurrences.count):
            add_occ(o.childOccurrences.item(i))

    if selected:
        for e in selected:
            if isinstance(e, adsk.fusion.BRepBody):
                add(e)
            elif isinstance(e, adsk.fusion.Occurrence):
                add_occ(e)
    else:
        for i in range(root.bRepBodies.count):
            add(root.bRepBodies.item(i))
        for i in range(root.allOccurrences.count):
            o = root.allOccurrences.item(i)
            if NEST_FEATURE in o.fullPathName:
                continue
            for j in range(o.bRepBodies.count):
                add(o.bRepBodies.item(j))
    return out


# --------------------------------------------------------- panel analysis
def analyze_body(body, opts):
    """Return (panel_dict, None) for a flat sheet part, or (None, reason)."""
    tol = 0.001 * IN
    planar = []
    for f in body.faces:
        if f.geometry.surfaceType != adsk.core.SurfaceTypes.PlaneSurfaceType:
            continue
        ok, n = f.evaluator.getNormalAtPoint(f.pointOnFace)
        if not ok:
            continue
        n.normalize()
        planar.append((f.area, f, n))
    if not planar:
        return None, 'no flat faces'
    planar.sort(key=lambda t: -t[0])
    _, top, n = planar[0]
    p0 = top.pointOnFace

    pts = []
    for e in body.edges:
        ev = e.evaluator
        ok, s, t = ev.getParameterExtents()
        if not ok:
            continue
        ok, strokes = ev.getStrokes(s, t, 0.01)
        if ok:
            pts.extend(strokes)
    for v in body.vertices:
        pts.append(v.geometry)
    if not pts:
        return None, 'no edges'

    ds = [_dot(_sub(p, p0), n) for p in pts]
    zmax, zmin = max(ds), min(ds)
    if zmax > tol:
        return None, 'largest flat face is not an outer face'
    t_cm = zmax - zmin
    t_in = t_cm / IN
    if t_in < opts.min_thick or t_in > opts.max_thick:
        return None, 'thickness %.3f in outside %.2f-%.2f' % (t_in, opts.min_thick, opts.max_thick)
    has_bottom = False
    for _, f, fn in planar[1:]:
        if _dot(fn, n) < -0.9999 and abs(_dot(_sub(f.pointOnFace, p0), n) - zmin) < tol:
            has_bottom = True
            break
    if not has_bottom:
        return None, 'no flat opposite face'

    u = _perp(n)
    v = n.crossProduct(u)
    v.normalize()
    pts2 = [(_dot(_sub(p, p0), u), _dot(_sub(p, p0), v)) for p in pts]
    ang, mina, minb, L, W = nestcore.min_area_rect(pts2)
    c, s = math.cos(ang), math.sin(ang)
    X = _vec(u.x * c + v.x * s, u.y * c + v.y * s, u.z * c + v.z * s)
    X.normalize()
    Y = n.crossProduct(X)
    Y.normalize()
    origin = _comb(p0, [(X, mina), (Y, minb), (n, zmin)])
    return dict(body=body, label=body_label(body), t=t_in, l=L / IN, w=W / IN,
                origin=origin, X=X, Y=Y, Z=n), None


# ------------------------------------------------------------- cleanup
def cleanup(design, cam):
    removed = 0
    if cam:
        for i in range(cam.setups.count - 1, -1, -1):
            s = cam.setups.item(i)
            if s.name.startswith(SETUP_PREFIX):
                s.deleteMe()
                removed += 1
    root = design.rootComponent
    for i in range(root.occurrences.count - 1, -1, -1):
        if root.occurrences.item(i).component.name == NEST_FEATURE:
            root.occurrences.item(i).deleteMe()
    if design.designType == adsk.fusion.DesignTypes.ParametricDesignType:
        for i in range(root.features.baseFeatures.count - 1, -1, -1):
            bf = root.features.baseFeatures.item(i)
            if bf.name == NEST_FEATURE:
                bf.deleteMe()
    for i in range(root.bRepBodies.count - 1, -1, -1):
        b = root.bRepBodies.item(i)
        if b.name.startswith(BODY_PREFIX):
            try:
                b.deleteMe()
            except Exception:
                pass
    return removed


def _param_names_for(design, t_in, tol_in):
    names = []
    for i in range(design.userParameters.count):
        p = design.userParameters.item(i)
        try:
            if p.unit and abs(p.value / IN - t_in) <= tol_in:
                names.append(p.name)
        except Exception:
            pass
    return names


# ------------------------------------------------------------- nesting
def _nest_bodies(design, sheet_name=None):
    """Bodies made by the nest, in root context. With sheet_name, only that sheet's."""
    root = design.rootComponent
    out = []
    for i in range(root.allOccurrences.count):
        o = root.allOccurrences.item(i)
        if NEST_FEATURE not in o.fullPathName:
            continue
        if sheet_name is not None and o.component.name != sheet_name:
            continue
        for j in range(o.bRepBodies.count):
            out.append(o.bRepBodies.item(j))
    if sheet_name is None:
        for i in range(root.bRepBodies.count):
            b = root.bRepBodies.item(i)
            if b.name.startswith(BODY_PREFIX):
                out.append(b)
    return out


def nest(app, opts, selected=None):
    design = get_design(app)
    cam = get_cam(app)
    root = design.rootComponent
    cleanup(design, cam)

    bodies = collect_bodies(design, opts, selected)
    panels, ignored = [], []
    for b in bodies:
        try:
            pnl, why = analyze_body(b, opts)
        except Exception as e:
            pnl, why = None, 'error: %s' % e
        if pnl:
            panels.append(pnl)
        else:
            ignored.append((body_label(b), why))
    if not panels:
        return dict(groups=[], ignored=ignored, too_big=[], panels=0)

    # placement region: below the model's footprint
    bb = None
    for b in bodies:
        if bb is None:
            bb = b.boundingBox.copy()
        else:
            bb.combine(b.boundingBox)
    base_x, base_y = bb.minPoint.x, bb.minPoint.y

    SW = opts.sheet_x - 2 * opts.margin
    SH = opts.sheet_y - 2 * opts.margin
    clusters = nestcore.cluster_values([p['t'] for p in panels], opts.thick_tol)
    groups, too_big = [], []
    for t_mean, idxs in clusters:
        items = []
        for i in idxs:
            p = panels[i]
            if opts.rotation == 'none':
                rot = False
            elif opts.rotation == 'all':
                rot = True
            else:
                rot = not nestcore.fits(p['l'], p['w'], SW, SH, False)
            if not nestcore.fits(p['l'], p['w'], SW, SH, rot):
                too_big.append((p['label'], p['l'], p['w'], p['t']))
                continue
            items.append(dict(name=p['label'], l=p['l'], w=p['w'], rot_ok=rot, panel=p))
        sheets = nestcore.pack_best(items, SW, SH, opts.gap) if items else []
        groups.append(dict(t=t_mean, sheets=sheets, params=_param_names_for(design, t_mean, opts.thick_tol)))

    # build the nested bodies: Panel Nest > <thickness> > <sheet> components when the
    # design allows components, otherwise bodies in the root (Part designs)
    tbm = adsk.fusion.TemporaryBRepManager.get()
    parametric = design.designType == adsk.fusion.DesignTypes.ParametricDesignType
    nest_comp = None
    try:
        nest_comp = root.occurrences.addNewComponent(adsk.core.Matrix3D.create()).component
        nest_comp.name = NEST_FEATURE
    except Exception:
        nest_comp = None

    sx, sy = opts.sheet_x * IN, opts.sheet_y * IN
    m_cm = opts.margin * IN
    row = 0
    root_bf = None
    if nest_comp is None and parametric:
        root_bf = root.features.baseFeatures.add()
        root_bf.startEdit()
    try:
        for g in groups:
            if not g['sheets']:
                continue
            t_cm = g['t'] * IN
            tlabel = '%.3f' % g['t']
            y0 = base_y - (row + 1) * (sy + 12 * IN) - 12 * IN
            row += 1
            g['sheet_bodies'] = []
            g_comp = None
            if nest_comp is not None:
                g_comp = nest_comp.occurrences.addNewComponent(adsk.core.Matrix3D.create()).component
                g_comp.name = '%s%s in' % (BODY_PREFIX, tlabel)
            for si, sheet in enumerate(g['sheets']):
                x0 = base_x + si * (sx + 12 * IN)
                sheet_name = '%s%s in - Sheet %d' % (BODY_PREFIX, tlabel, si + 1)
                if g_comp is not None:
                    target = g_comp.occurrences.addNewComponent(adsk.core.Matrix3D.create()).component
                    target.name = sheet_name
                    bf = None
                    if parametric:
                        bf = target.features.baseFeatures.add()
                        bf.startEdit()
                else:
                    target, bf = root, root_bf

                def add_body(temp, name):
                    b = target.bRepBodies.add(temp, bf) if bf is not None else target.bRepBodies.add(temp)
                    b.name = name
                    return name

                try:
                    stock = tbm.createBox(adsk.core.OrientedBoundingBox3D.create(
                        _pt(x0 + sx / 2, y0 + sy / 2, t_cm / 2), _vec(1, 0, 0), _vec(0, 1, 0), sx, sy, t_cm))
                    stock_name = add_body(stock, '%s%s S%d' % (STOCK_PREFIX, tlabel, si + 1))
                    part_names = []
                    for it, x, y, rot in sheet:
                        p = it['panel']
                        temp = tbm.copy(p['body'])
                        # proxies: make sure the copy is in assembly space
                        occ = p['body'].assemblyContext
                        if occ is not None:
                            cb, ob = temp.boundingBox, p['body'].boundingBox
                            if cb.minPoint.distanceTo(ob.minPoint) > 0.01:
                                tbm.transform(temp, occ.transform2)
                        px = x0 + m_cm + x * IN
                        py = y0 + m_cm + y * IN
                        if rot:
                            o2 = _pt(px + p['w'] * IN, py, 0)
                            X2, Y2 = _vec(0, 1, 0), _vec(-1, 0, 0)
                        else:
                            o2 = _pt(px, py, 0)
                            X2, Y2 = _vec(1, 0, 0), _vec(0, 1, 0)
                        m = adsk.core.Matrix3D.create()
                        m.setToAlignCoordinateSystems(p['origin'], p['X'], p['Y'], p['Z'], o2, X2, Y2, _vec(0, 0, 1))
                        tbm.transform(temp, m)
                        part_names.append(add_body(temp, '%s%s S%d | %s' % (BODY_PREFIX, tlabel, si + 1, p['label'])))
                finally:
                    if g_comp is not None and bf is not None:
                        bf.finishEdit()
                        bf.name = sheet_name
                if g_comp is not None:
                    # names set during a sub-component base-feature edit don't always stick
                    names = [stock_name] + part_names
                    if target.bRepBodies.count == len(names):
                        for idx, nm in enumerate(names):
                            if target.bRepBodies.item(idx).name != nm:
                                target.bRepBodies.item(idx).name = nm
                g['sheet_bodies'].append((sheet_name if g_comp is not None else None, stock_name, part_names))
    finally:
        if root_bf is not None:
            root_bf.finishEdit()
            root_bf.name = NEST_FEATURE
    for b in _nest_bodies(design):
        if b.name.startswith(STOCK_PREFIX):
            b.isLightBulbOn = False
    return dict(groups=groups, ignored=ignored, too_big=too_big, panels=len(panels))


# ------------------------------------------------------------- machining
def _choice(param, want):
    ok, names, vals = param.value.getChoices()
    for n, v in zip(names, vals):
        if want.lower() in n.lower() or want.lower() in v.lower():
            param.expression = v
            return v
    raise ValueError('No choice "%s" for %s' % (want, param.name))


def _set(obj, name, expr):
    p = obj.parameters.itemByName(name)
    if p is None:
        raise ValueError('Missing parameter ' + name)
    p.expression = expr


def find_base_tool(opts, min_flute_in):
    lm = adsk.cam.CAMManager.get().libraryManager.toolLibraries
    lib = lm.toolLibraryAtURL(adsk.core.URL.create(opts.tool_library))
    if lib is None:
        raise ValueError('Tool library not found: %s' % opts.tool_library)
    best, best_key = None, None
    for i in range(lib.count):
        t = lib.item(i)
        p = t.parameters

        def val(n):
            q = p.itemByName(n)
            return q.value.value if q else None
        if val('tool_type') != 'flat end mill':
            continue
        dia = val('tool_diameter') or 0
        if abs(dia - 0.25 * IN) > 0.003:
            continue
        desc = val('tool_description') or ''
        flute = (val('tool_fluteLength') or 0) / IN
        key = (0 if opts.tool_search and opts.tool_search.lower() in desc.lower() else 1,
               0 if flute >= min_flute_in else 1, -flute)
        if best_key is None or key < best_key:
            best, best_key = t, key
    if best is None:
        raise ValueError('No 1/4" flat end mill in %s' % opts.tool_library)
    return best


def make_tool(base, opts):
    """Return the library tool as-is if it already matches the search text
    (e.g. a real compression bit); otherwise a copy of it renamed and given the
    compression bit's flute length, flute count, number and start feeds."""
    desc = base.parameters.itemByName('tool_description').value.value or ''
    if opts.tool_search and opts.tool_search.lower() in desc.lower():
        return base
    try:
        j = json.loads(base.toJson())
        k = 25.4 if str(j.get('unit', 'inches')).lower().startswith('milli') else 1.0
        j['description'] = opts.tool_description.replace('"', ' in')
        j['guid'] = str(uuid.uuid4())
        j['product-id'] = 'compression'
        j['vendor'] = ''
        g = j.setdefault('geometry', {})
        g['LCF'] = opts.tool_flute * k
        g['shoulder-length'] = max(g.get('shoulder-length', 0), opts.tool_flute * k)
        g['LB'] = max(g.get('LB', 0), opts.tool_flute * k + 0.1 * k)
        g['NOF'] = 2
        if opts.tool_number > 0:
            j.setdefault('post-process', {})['number'] = int(opts.tool_number)
        for pr in j.get('start-values', {}).get('presets', []):
            pr['n'] = opts.rpm
            pr['v_f'] = opts.feed * k
            pr['v_f_plunge'] = opts.plunge * k
        return adsk.cam.Tool.createFromJson(json.dumps(j))
    except Exception:
        return base


def make_setups(app, opts, result):
    cam = get_cam(app)
    if cam is None:
        raise ValueError('This document has no Manufacture data. Open the Manufacture workspace once, then run again.')
    groups = [g for g in result['groups'] if g.get('sheet_bodies')]
    if not groups:
        return []
    max_t = max(g['t'] for g in groups)
    tool = make_tool(find_base_tool(opts, max_t + opts.spoil), opts)
    made = []
    prog = opts.program_start
    for g in groups:
        for si, (sheet_name, stock_name, part_names) in enumerate(g['sheet_bodies']):
            name = '%s%.3f in - Sheet %d' % (SETUP_PREFIX, g['t'], si + 1)
            # look bodies up again in root context (proxies when inside the nest tree)
            design = get_design(app)
            if sheet_name is not None:
                pool = {b.name: b for b in _nest_bodies(design, sheet_name)}
            else:
                root = design.rootComponent
                pool = {root.bRepBodies.item(i).name: root.bRepBodies.item(i) for i in range(root.bRepBodies.count)}
            stock = pool.get(stock_name)
            parts = [pool[n] for n in part_names if n in pool]
            if stock is None or len(parts) != len(part_names):
                raise ValueError('Could not find the bodies for %s' % name)
            si_in = cam.setups.createInput(adsk.cam.OperationTypes.MillingOperation)
            si_in.models = parts
            si_in.name = name
            setup = cam.setups.add(si_in)
            setup.stockMode = adsk.cam.SetupStockModes.SolidStock
            oc = adsk.core.ObjectCollection.create()
            oc.add(stock)
            setup.stockSolids = oc
            if setup.models.count == 0:
                mc = adsk.core.ObjectCollection.create()
                for b in parts:
                    mc.add(b)
                setup.models = mc
            _choice(setup.parameters.itemByName('wcs_origin_mode'), 'stockPoint')
            _set(setup, 'wcs_origin_boxPoint', "'top 1'")
            _set(setup, 'job_programName', "'%d'" % prog)
            _set(setup, 'job_programComment', "'%s'" % name.replace("'", ''))
            prog += 1

            oi = setup.operations.createInput('contour2d')
            oi.tool = tool
            oi.displayName = 'Cut out panels'
            op = setup.operations.add(oi)
            _set(op, 'tool_spindleSpeed', '%g' % opts.rpm)
            _set(op, 'tool_feedCutting', '%g in/min' % opts.feed)
            _set(op, 'tool_feedPlunge', '%g in/min' % opts.plunge)
            _choice(op.parameters.itemByName('tool_coolant'), 'disabled')

            cv = op.parameters.itemByName('contours').value
            sels = cv.getCurveSelections()
            sil = sels.createNewSilhouetteSelection()
            sil.isSetupModelSelected = True
            sil.loopType = adsk.cam.LoopTypes.AllLoops
            sil.sideType = adsk.cam.SideTypes.StartOutsideSideType
            cv.applyCurveSelections(sels)

            depth = g['t'] + opts.spoil
            passes = max(1, int(opts.passes))
            _choice(op.parameters.itemByName('bottomHeight_mode'), 'stock bottom')
            _set(op, 'bottomHeight_offset', '%g in' % (-opts.spoil))
            _set(op, 'doMultipleDepths', 'true' if passes > 1 else 'false')
            _set(op, 'maximumStepdown', '%g in' % (depth / passes + 0.001))
            _set(op, 'useEvenStepdowns', 'true')
            _set(op, 'numberOfFinishingStepdowns', '0')
            _set(op, 'doRamp', 'false')
            _set(op, 'group_tabs', 'true' if opts.tabs else 'false')
            if opts.tabs:
                _choice(op.parameters.itemByName('tabShape'), 'rect')
                _set(op, 'tabWidth', '%g in' % opts.tab_w)
                _set(op, 'tabHeight', '%g in' % opts.tab_h)
                _choice(op.parameters.itemByName('tabPositioning'), 'distance')
                _set(op, 'tabDistance', '%g in' % opts.tab_spacing)
            made.append(setup)
    # Fusion sometimes leaves an empty twin setup; remove those
    for i in range(cam.setups.count - 1, -1, -1):
        s = cam.setups.item(i)
        if s.name.startswith(SETUP_PREFIX) and s.operations.count == 0 and s.models.count == 0:
            s.deleteMe()
    oc = adsk.core.ObjectCollection.create()
    for i in range(cam.setups.count):
        s = cam.setups.item(i)
        if s.name.startswith(SETUP_PREFIX):
            oc.add(s)
    if oc.count:
        cam.generateToolpath(oc)
    return made


# --------------------------------------------------------------- report
def report(result, opts, n_setups=None, tool_name=None):
    lines = []
    for g in result['groups']:
        n = len(g['sheets'])
        np = sum(len(s) for s in g['sheets'])
        pn = (' (%s)' % ', '.join(g['params'])) if g['params'] else ''
        lines.append('%.3f in%s: %d parts on %d sheet%s' % (g['t'], pn, np, n, '' if n == 1 else 's'))
    if not lines:
        lines.append('No flat panels found.')
    if result['too_big']:
        lines.append('')
        lines.append('Skipped, larger than %g x %g in sheet:' % (opts.sheet_x, opts.sheet_y))
        for lab, l, w, t in result['too_big']:
            lines.append('  %s  (%.2f x %.2f x %.3f)' % (lab, l, w, t))
    if result['ignored']:
        lines.append('')
        lines.append('Not panels (%d): ' % len(result['ignored']) +
                     ', '.join('%s [%s]' % (a, b) for a, b in result['ignored'][:12]) +
                     (' ...' if len(result['ignored']) > 12 else ''))
    if n_setups is not None:
        lines.append('')
        lines.append('%d setups created; toolpaths are generating.' % n_setups)
    return '\n'.join(lines)


def run_all(app, opts, selected=None):
    result = nest(app, opts, selected)
    n = None
    if opts.create_setups:
        n = len(make_setups(app, opts, result))
    return result, report(result, opts, n)
