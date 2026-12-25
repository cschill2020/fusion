"""PanelNester - Fusion add-in.

Finds the flat panels in the active design, groups them by thickness, nests
copies on CNC sheets (one row of sheets per thickness) and creates a Manufacture
setup with a 2D contour per sheet.

Button: Utilities > Add-Ins panel in Design and Manufacture ("Nest Panels").
"""
import json
import os
import traceback

import adsk.core
import adsk.fusion

from . import fusion_ops

CMD_ID = 'PanelNester_NestPanels'
CMD_NAME = 'Nest Panels'
CMD_TIP = 'Nest flat panels by thickness onto CNC sheets and create machining setups'
HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(HERE, 'settings.json')
WORKSPACES = ('FusionSolidEnvironment', 'CAMEnvironment')

_app = None
_ui = None
_handlers = []

ROTATIONS = [('Keep long side along X (rotate only if needed)', 'needed'),
             ('Allow 90 degree rotation for every part', 'all'),
             ('Never rotate', 'none')]

# (id, label, kind, default) - lengths in inches
FIELDS = [
    ('sheet', 'Sheets', 'group', None),
    ('sheet_x', 'Sheet X (grain)', 'len', 48.0),
    ('sheet_y', 'Sheet Y', 'len', 48.0),
    ('margin', 'Sheet margin', 'len', 0.375),
    ('gap', 'Space between parts', 'len', 0.5),
    ('rotation', 'Rotation', 'rot', 'needed'),
    ('detect', 'Panel detection', 'group', None),
    ('thick_tol', 'Thickness tolerance', 'len', 0.005),
    ('min_thick', 'Thinnest panel', 'len', 0.1),
    ('max_thick', 'Thickest panel', 'len', 2.0),
    ('visible_only', 'Visible bodies only', 'bool', True),
    ('skip_prefixes', 'Skip names starting with (;)', 'str', 'PN ;STOCK '),
    ('mach', 'Machining', 'group', None),
    ('create_setups', 'Create setups', 'bool', True),
    ('tool_library', 'Tool library URL', 'str', 'systemlibraryroot://Samples/Milling Tools (Inch)'),
    ('tool_search', 'Prefer tool containing', 'str', 'compression'),
    ('tool_description', 'Tool description', 'str', '1/4 in spiral compression (PanelNester)'),
    ('tool_number', 'Tool number (0 = keep)', 'int', 0),
    ('tool_flute', 'Flute length', 'len', 0.875),
    ('rpm', 'Spindle speed (rpm)', 'int', 18000),
    ('feed', 'Cutting feed (in/min)', 'num', 200.0),
    ('plunge', 'Plunge feed (in/min)', 'num', 60.0),
    ('passes', 'Depth passes', 'int', 2),
    ('spoil', 'Cut into spoilboard', 'len', 0.02),
    ('tabs', 'Tabs', 'bool', True),
    ('tab_w', 'Tab width', 'len', 0.375),
    ('tab_h', 'Tab height', 'len', 0.08),
    ('tab_spacing', 'Tab spacing', 'len', 12.0),
    ('program_start', 'First program number', 'int', 2001),
]


def _load():
    vals = {f[0]: f[3] for f in FIELDS if f[2] != 'group'}
    try:
        with open(SETTINGS) as fh:
            vals.update(json.load(fh))
    except Exception:
        pass
    return vals


def _save(vals):
    try:
        with open(SETTINGS, 'w') as fh:
            json.dump(vals, fh, indent=1)
    except Exception:
        pass


class CreatedHandler(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            cmd = args.command
            cmd.setDialogInitialSize(420, 640)
            inputs = cmd.commandInputs
            vals = _load()
            sel = inputs.addSelectionInput('selection', 'Only these', 'Optional: pick bodies or components. Leave empty for the whole design.')
            sel.addSelectionFilter('SolidBodies')
            sel.addSelectionFilter('Occurrences')
            sel.setSelectionLimits(0, 0)
            parent = inputs
            for fid, label, kind, _ in FIELDS:
                v = vals.get(fid)
                if kind == 'group':
                    grp = inputs.addGroupCommandInput(fid, label)
                    grp.isExpanded = fid != 'detect'
                    parent = grp.children
                elif kind == 'len':
                    parent.addValueInput(fid, label, 'in', adsk.core.ValueInput.createByReal(float(v) * 2.54))
                elif kind == 'num':
                    parent.addValueInput(fid, label, '', adsk.core.ValueInput.createByReal(float(v)))
                elif kind == 'int':
                    parent.addIntegerSpinnerCommandInput(fid, label, 0, 999999, 1, int(v))
                elif kind == 'bool':
                    parent.addBoolValueInput(fid, label, True, '', bool(v))
                elif kind == 'str':
                    parent.addStringValueInput(fid, label, str(v))
                elif kind == 'rot':
                    dd = parent.addDropDownCommandInput(fid, label, adsk.core.DropDownStyles.TextListDropDownStyle)
                    for text, key in ROTATIONS:
                        dd.listItems.add(text, key == v, '')
            on_exec = ExecuteHandler()
            cmd.execute.add(on_exec)
            _handlers.append(on_exec)
        except Exception:
            _ui.messageBox('PanelNester failed to open:\n' + traceback.format_exc())


class ExecuteHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            inputs = args.command.commandInputs
            vals = {}
            for fid, label, kind, _ in FIELDS:
                if kind == 'group':
                    continue
                ci = inputs.itemById(fid)
                if kind == 'len':
                    vals[fid] = ci.value / 2.54
                elif kind == 'num':
                    vals[fid] = ci.value
                elif kind == 'int':
                    vals[fid] = ci.value
                elif kind == 'bool':
                    vals[fid] = ci.value
                elif kind == 'str':
                    vals[fid] = ci.value
                elif kind == 'rot':
                    txt = ci.selectedItem.name if ci.selectedItem else ROTATIONS[0][0]
                    vals[fid] = dict(ROTATIONS).get(txt, 'needed')
            _save(vals)
            sel = inputs.itemById('selection')
            picked = [sel.selection(i).entity for i in range(sel.selectionCount)]
            opts = fusion_ops.Options(**vals)
            result, text = fusion_ops.run_all(_app, opts, picked or None)
            _ui.messageBox(text, 'Nest Panels')
        except Exception:
            _ui.messageBox('Nest Panels failed:\n' + traceback.format_exc())


def _panels():
    out = []
    for ws_id in WORKSPACES:
        ws = _ui.workspaces.itemById(ws_id)
        if not ws:
            continue
        panel = None
        for i in range(ws.toolbarPanels.count):
            p = ws.toolbarPanels.item(i)
            if p.id.endswith('ScriptsAddinsPanel'):
                panel = p
                break
        if panel:
            out.append(panel)
    return out


def run(context):
    global _app, _ui
    try:
        _app = adsk.core.Application.get()
        _ui = _app.userInterface
        cmd_def = _ui.commandDefinitions.itemById(CMD_ID)
        if cmd_def:
            cmd_def.deleteMe()
        cmd_def = _ui.commandDefinitions.addButtonDefinition(CMD_ID, CMD_NAME, CMD_TIP, os.path.join(HERE, 'resources'))
        on_created = CreatedHandler()
        cmd_def.commandCreated.add(on_created)
        _handlers.append(on_created)
        for panel in _panels():
            ctrl = panel.controls.itemById(CMD_ID)
            if ctrl:
                ctrl.deleteMe()
            ctrl = panel.controls.addCommand(cmd_def)
            ctrl.isPromoted = True
    except Exception:
        if _ui:
            _ui.messageBox('PanelNester failed to start:\n' + traceback.format_exc())


def stop(context):
    try:
        for panel in _panels():
            ctrl = panel.controls.itemById(CMD_ID)
            if ctrl:
                ctrl.deleteMe()
        cmd_def = _ui.commandDefinitions.itemById(CMD_ID)
        if cmd_def:
            cmd_def.deleteMe()
        _handlers.clear()
    except Exception:
        if _ui:
            _ui.messageBox('PanelNester failed to stop:\n' + traceback.format_exc())
