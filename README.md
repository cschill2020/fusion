# Fusion closet add-ins

Two Autodesk Fusion add-ins for designing a plywood closet system and cutting it on a CNC router.

| Add-in | Button | What it does |
|---|---|---|
| **ClosetBuilder** | Build Closet | Builds the closet from `CB_` user parameters as a component tree: uprights, one carcass per section, a component per part, drawer and shelf, plus shelf pin holes. |
| **PanelNester** | Nest Panels | Finds every flat panel in the design, groups them by thickness, nests copies on CNC sheets and creates a Manufacture setup with a 2D contour per sheet. Works on any design, not only the closet. |

Both buttons appear in **Utilities > Add-Ins** in the Design and Manufacture workspaces.

![Closet built by Build Closet](docs/images/closet-3d.png)

*The current closet, 96 x 79 x 22 in: sections L, M1 (drawers), M2 (pants slider) and R, with shelf pin holes wherever there are adjustable shelves.*

| Front view | Nested sheets |
|---|---|
| ![Front view](docs/images/closet-front.png) | ![Panels nested by Nest Panels](docs/images/panel-nest.png) |
| Hat shelves and rods in L and R, shelves on pins below; drawers in M1, pants slider placeholder in M2. | One row of 48 x 48 in sheets per thickness: 1/4 in drawer bottoms, 1/2 in drawer boxes, 3/4 in panels. The 79 in uprights are longer than the bed and are left out. |

## Install

1. Download or clone this repository.
2. In Fusion, open **Utilities > Add-Ins > Scripts and Add-Ins** and go to the **Add-Ins** tab.
3. Click **+**, choose *Script or add-in from device*, and pick the `ClosetBuilder` folder. Repeat for `PanelNester`.
4. Select each add-in, click **Run**, and check **Run on Startup**.

## Workflow

1. **Build Closet.** In a new design, the first click creates every `CB_` parameter with defaults. Part designs are switched to Hybrid so they can hold components.
2. Change sizes, counts or section types in **Modify > Change Parameters**, then click **Build Closet** again. The `Closet Build` component is replaced; nothing else is touched.
3. **Nest Panels.** Rebuilds the `Panel Nest` component (one sub-component per thickness, one per sheet with a hidden stock body) and the `PN ...` setups. Rerun it after every Build.

## Closet parameters (`CB_`)

Lengths are in the design's units; codes are plain numbers.

| Parameter | Meaning |
|---|---|
| `CB_Width`, `CB_Height`, `CB_Depth` | Overall outside size |
| `CB_CaseT`, `CB_FrontT`, `CB_BoxT`, `CB_BottomT`, `CB_BackT` | Material thicknesses |
| `CB_DrawerZoneH` | Height of the fixed shelf that splits each section |
| `CB_NumSections` | Sections, left to right (missing `CB_Sn_` parameters are created on Build) |
| `CB_Sn_Width` | Inside width of section *n*; 0 shares the leftover equally |
| `CB_Sn_Lower` | Below the fixed shelf: 0 drawers, 1 shelves on pins, 2 open, 3 pants slider |
| `CB_Sn_LowerQty` | Number of drawers or shelves below the fixed shelf |
| `CB_Sn_Upper` | Above the fixed shelf: 0 hat shelf and rod, 1 shelves on pins, 2 double rod |
| `CB_Sn_UpperQty` | Number of shelves above the fixed shelf |
| `CB_BackStyle` | 0 quarter-inch back, 1 nailer strips, 2 none |
| `CB_FullHeight` | 1 full-height uprights, 0 stacked lower and upper boxes (every part fits a 48 in bed) |
| `CB_SharedSides` | 1 shared partitions, 0 a separate box per section |
| `CB_PinDia`, `CB_PinDepth`, `CB_PinSpacing`, `CB_PinSetback`, `CB_PinMargin` | Shelf pin holes (defaults: 5 mm, 5/16 in, 32 mm pitch, 37 mm from the edges, none within 2 in of fixed shelves) |
| `CB_SlideClr`, `CB_Reveal` | Drawer slide clearance per side, gap between drawer fronts |
| `CB_PantsH` | Height of the pants slider placeholder |

## Nest Panels settings

The dialog remembers its values in `PanelNester/settings.json` (not tracked).

- **Sheets:** size (default 48 x 48 in, X is the grain direction), margin, gap between parts, rotation rule.
- **Panel detection:** thickness tolerance and range, visible bodies only, name prefixes to skip.
- **Machining:** tool library URL and search text, tool number, flute length, speeds and feeds, depth passes, spoilboard cut, tabs, first program number.

A body counts as a panel when its largest face is flat with a parallel flat face opposite it. Parts are nested by their minimum bounding rectangle, long side along X, and cut to their real outline.

If the tool library has no tool whose description contains the search text (default `compression`), PanelNester copies a 1/4 in flat end mill from the library and turns it into a 1/4 in spiral compression bit: 7/8 in flutes, 2 flutes, the dialog's tool number and speeds.

## Tests

The layout and nesting logic is plain Python and runs without Fusion:

```
python3 tests/test_nestcore.py
python3 tests/test_closet_plan.py
```
