# CLAUDE.md

Context for working on this repository. Read this before changing the add-ins.

## What this is

Two Autodesk Fusion add-ins (Python) for a plywood closet cut on a CNC router:

- **ClosetBuilder** (`Build Closet` button): rebuilds the `Closet Build` component tree from `CB_` user parameters.
- **PanelNester** (`Nest Panels` button): finds flat panels in any design, groups them by thickness, nests copies on sheets in a `Panel Nest` component tree, and creates one Manufacture setup per sheet.

See `README.md` for the user-facing workflow and the full `CB_` parameter table.

## Layout

```
ClosetBuilder/
  ClosetBuilder.py      add-in entry: run()/stop(), button, command handlers (UI only)
  closet_build.py       Fusion side: CB_ params, component tree, extrudes, shelf pin cuts
  closet_plan.py        pure Python: layout -> list of parts + hole sets (no adsk import)
PanelNester/
  PanelNester.py        add-in entry: button, dialog (FIELDS), settings.json persistence
  fusion_ops.py         Fusion side: panel detection, nest bodies, CAM setups, tool creation
  nestcore.py           pure Python: convex hull, min-area rectangle, thickness clustering, MaxRects
tests/                  run without Fusion: python3 tests/test_nestcore.py; python3 tests/test_closet_plan.py
```

Keep geometry and nesting logic in the pure modules so it stays testable without Fusion. Run both tests after any change to them.

## How Fusion loads these add-ins

- Fusion runs both add-ins **linked from this folder** (Scripts and Add-Ins, location "linked"), with Run on Startup on. There are no copies in Fusion's own AddIns folder.
- Each add-in folder is loaded as a package without an `__init__.py`, so modules use relative imports (`from . import nestcore`). Do not change these to absolute imports; they will break inside Fusion.
- After editing, stop and run the add-in in Scripts and Add-Ins (or restart Fusion). From a script: `adsk.core.Application.get().scripts.itemByPath(folder)` then `.stop()` / `.run()`; `run()` takes effect after the calling script returns.
- Fusion creates `.vscode/` inside each add-in folder (debug attach config) and `__pycache__/`; both are gitignored. PanelNester writes `settings.json` (dialog values), also gitignored.
- Fusion bundles its own Python (3.14 as of Fusion 2707). `adsk` is a namespace package (`adsk.__file__` is None; use `adsk.core.__file__`).

## Editor setup (imports)

`adsk` is not on PyPI; its stubs ship inside Fusion. A stable alias that follows Fusion updates:

```
~/Library/Application Support/Autodesk/webdeploy/production/Autodesk Fusion.app/Contents/Api/Python/packages
```

Add it to `python.analysis.extraPaths` in a local `.vscode/settings.json` at the repo root (gitignored, machine-specific), together with `${workspaceFolder}/ClosetBuilder` and `${workspaceFolder}/PanelNester` so the tests' top-level imports resolve.

## Conventions

- Pure modules work in **inches**. Fusion's internal length unit is **centimetres**: `IN = 2.54`; convert at the Fusion boundary (`_v`, `_p`, `/ IN`).
- Axes: X = width (left to right), Y = depth (front edge = 0, wall = Depth), Z = up. Designs are Z-up.
- One body per component, and the body has the same name as its component.
- Names the code relies on: root components `Closet Build` and `Panel Nest`; nest bodies and setups start with `PN `; stock bodies `PN STOCK <t> S<n>`; nest components `PN <t> in` > `PN <t> in - Sheet <n>`.
- `CB_` parameters: values are created only when missing and **never overwritten**; comments are rewritten on every build (`ensure_params`). Section parameters are `CB_S<n>_Width|Lower|LowerQty|Upper|UpperQty`; section tags are L, M1..Mk, R (`section_tags`).
- Section codes: Lower 0 drawers, 1 shelves on pins, 2 open, 3 pants slider; Upper 0 hat shelf + rod, 1 shelves on pins, 2 double rod.

## Fusion API behaviour learned the hard way

Design:
- **Part designs hold only one component.** `design.designIntent` can go Part -> Hybrid even with bodies (ClosetBuilder does this). Part designs fall back to root bodies in PanelNester.
- In the Manufacture workspace `app.activeProduct` is the CAM product. Always get the design with `doc.products.itemByProductType('DesignProductType')`.
- Parametric designs: bodies from `TemporaryBRepManager` must be added inside a `BaseFeature` `startEdit()` / `finishEdit()`.
- **Body names set during a sub-component base-feature edit often do not stick** (they come back as `Body2`, ...). PanelNester renames them by index after `finishEdit()`.
- Sketches on offset YZ planes: map points with `sketch.modelToSketchSpace()`. A one-side extrude/cut's direction is `ExtentDirections.Positive/NegativeExtentDirection` along the plane normal (+X for YZ).
- Proxy bodies inside occurrences: collect from `root.allOccurrences[i].bRepBodies`; `TemporaryBRepManager.copy` of a proxy may need `occurrence.transform2` applied (checked by bounding box).

CAM:
- **Do not set `stockMode = SolidStock` on the SetupInput**: `setups.add` fails with "Setup creation failed". Create the setup, then set `setup.stockMode` and `setup.stockSolids = ObjectCollection`. Setting `stockSolids` on the input also errors on read.
- `setups.add` can leave an **empty twin setup**; delete setups with the prefix that have 0 operations and 0 models.
- Overriding `tool_description` or `tool_fluteLength` on an operation does not stick (feeds and speeds do). To get a different tool, `json.loads(base.toJson())`, edit it, and `adsk.cam.Tool.createFromJson()`.
- Choice parameters: read `param.value.getChoices()` and set `param.expression` to the quoted value (helper `_choice`).
- `wcs_origin_boxPoint = 'top 1'` is the front-left (Xmin, Ymin) top corner of the stock.
- The default 2D contour adds a 0.2 mm finishing stepdown, i.e. a full extra pass: set `numberOfFinishingStepdowns = 0`.
- `cam.generateToolpath()` is asynchronous; toolpaths only appear after the calling script returns.
- `cam.getMachiningTime(op, feedScale, rapidFeed, toolChangeTime)`: `rapidFeed` is in cm/min (a value of 1.0 gives absurd times); `feedDistance` is in cm. `setup.workCoordinateSystem` translations read back in mm.

## Project state (Dec 2026)

- Closet: 96 x 79 x 22 in, four sections L | M1 | M2 | R. M1 has the drawers (18 in, inside the closet opening), M2 a pants slider (18 in), L and R 28.24 in with shelves on pins below and a hat shelf and rod above. Shelf pin holes: 5 mm, 5/16 in deep, 32 mm system, 37 mm setback.
- Material: 3/4 in UV-prefinished birch ply, measured 0.703 in (the spec sheet also says 0.709; measure). 1/2 in Baltic birch drawer boxes, 1/4 in bottoms.
- Machine: Avid CNC router, 48 x 48 in bed, tool changer. Tools come from the user's hub tool library; PanelNester's default tool library is Fusion's sample inch library and it builds a 1/4 in compression bit from a 1/4 in flat end mill.
- The 79 in uprights are skipped by the nester (longer than the bed); they are cut on the table saw, with pin holes drilled by jig or tiled CNC passes.

Open items:
- Partition 3 has back-to-back pin holes (M1 and M2 both have upper shelves) leaving about 0.08 in of web; consider offsetting one side or shallower holes.
- No Avid post processor chosen yet, so no NC files are posted.
- `CB_PantsH` is a placeholder until a pants slider is chosen.
- `CB_BedSize`, `CB_SheetX`, `CB_SheetY`, `CB_NestMargin`, `CB_NestGap` in the Closet design are leftovers marked "not used".
