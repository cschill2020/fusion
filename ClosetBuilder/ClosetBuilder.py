"""ClosetBuilder - Fusion add-in.

Adds a "Build Closet" button. Each click rebuilds the "Closet Build" component
tree from the CB_ user parameters (sizes, counts and section types). Missing
CB_ parameters are created with defaults on the first run.

Button: Utilities > Add-Ins panel in Design and Manufacture.
"""
import os
import traceback

import adsk.core
import adsk.fusion

from . import closet_build

CMD_ID = 'ClosetBuilder_BuildCloset'
CMD_NAME = 'Build Closet'
CMD_TIP = 'Rebuild the closet from the CB_ parameters (Modify > Change Parameters)'
HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACES = ('FusionSolidEnvironment', 'CAMEnvironment')

_app = None
_ui = None
_handlers = []


class CreatedHandler(adsk.core.CommandCreatedEventHandler):
    def notify(self, args):
        try:
            on_exec = ExecuteHandler()
            args.command.execute.add(on_exec)
            _handlers.append(on_exec)
        except Exception:
            _ui.messageBox('Build Closet failed to open:\n' + traceback.format_exc())


class ExecuteHandler(adsk.core.CommandEventHandler):
    def notify(self, args):
        try:
            text = closet_build.build(_app)
            _ui.messageBox(text, CMD_NAME)
        except Exception:
            _ui.messageBox('Build Closet failed:\n' + traceback.format_exc())


def _panels():
    out = []
    for ws_id in WORKSPACES:
        ws = _ui.workspaces.itemById(ws_id)
        if not ws:
            continue
        for i in range(ws.toolbarPanels.count):
            p = ws.toolbarPanels.item(i)
            if p.id.endswith('ScriptsAddinsPanel'):
                out.append(p)
                break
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
            _ui.messageBox('ClosetBuilder failed to start:\n' + traceback.format_exc())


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
            _ui.messageBox('ClosetBuilder failed to stop:\n' + traceback.format_exc())
