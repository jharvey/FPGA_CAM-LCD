# Case: print, assemble, regenerate

Case draft 4 (2026-11-26). Modelled only: nothing has been printed or test-fitted yet.

**Two models (2026-11-26), both built from the current board:**

| | Removable cells | Fixed cells |
|---|---|---|
| Cell ends | aluminium blocks + bayonet caps | soldered spring contacts |
| FreeCAD | `freecad/FCL_case.FCStd` | `freecad/FCL_case_fixed.FCStd` |
| Print | `print/FCL_case_rear`, `FCL_case_front`, `FCL_cell_cradle` | the same three with `_fixed` |
| Video | `renders/FCL_assembly.mp4` | `renders/FCL_assembly_fixed.mp4` |
| Renders | `renders/case_*.png` | `renders/fixed_*.png` |
| Assembly STEP (not in git) | `build/FCL_case_assembly.step` | `build/FCL_case_assembly_fixed.step` |

Both videos open with an exploded view and then show the build on a desk: the lid (rear shell) lying face down like a cup,
the PCB lying camera-side down while the battery and display stack is built on it, and the front shell face down for the camera.

**Known mismatch (removable cells only):** the blocks are still drawn as the earlier design (variants A/B, bosses on the mounting
face, right block not screwed down). The board carries one common block at all three cells; the block model follows once its
mounting holes are final. On a board for removable cells the three springs are unsoldered first.

## Folders

| Folder | Contents |
|---|---|
| `print/` | Parts to print (STL + STEP). The `FCL_battery_block*` files there are the machined blocks, for reference |
| `renders/` | Exploded views, section views and `FCL_assembly.mp4` |
| `assembly/` | Scripts: `build_case.py` (geometry), `render_case.py`, `make_assembly_video.py`, `freecad_case.py` |
| `freecad/` | `FCL_case.FCStd` and `FCL_case_fixed.FCStd` for local edits and export |
| `models/` | Inputs: OV7670 module (Onshape export), MS3181 cap stack and blocks |

## Printed parts

| Part | File | Qty |
|---|---|---|
| Rear shell (eye side) | `print/FCL_case_rear.stl` | 1 |
| Front shell (camera side, with hood) | `print/FCL_case_front.stl` | 1 |
| Cell cradle, PCB side | `print/FCL_cell_cradle.stl` | 1 |
| Cell cradle, LCD side | `print/FCL_cell_cradle_top.stl` | 1 |
| Button plungers (two in one print) | `print/FCL_button_actuators.stl` | 1 print |

Material: **ASA** for every printed part (UV-stable, keeps its shape to about 90 C, e.g. in a parked car; PLA softens and PETG creeps there). Order from JLC3DP in ASA, or print it at home in an enclosure. The USB-C and microSD openings are open (prototype). The side wall around the USB opening is pocketed from outside to 1.5 mm so a USB-C plug reaches J17, and there is a finger scoop in front of the SD slot.

## Hardware

The full list with quantities, part numbers and notes is the **Mechanical** sheet of the schematic (`mechanical.kicad_sch`). Export it with:

```
kicad-cli sch export bom FCL.kicad_sch --fields "Reference,Value,Category,Qty,Manufacturer,MPN,Supplier_Link,Material,Source_File,Notes" -o mech_bom.csv
```

In short:
- 8 x M2.5 heat-set inserts (4 case corners in the rear shell, 4 camera posts in the front shell)
- 4 x M2.5 x 10 socket head screws (case corners)
- 4 x M2.5 x 6 socket head screws (camera module to the front shell)
- 1 x 1/4-20 heat-set insert (tripod, bottom face of the rear shell)
- Battery blocks: M2.5 x 6 screws, small M2.5 washers as 0.5 mm spacers, 2 mm dowel pins
- Per cell: MS3181-16 cap, O-ring 20 x 1, three bayonet pins, brass contact disc, Keystone 5220 spring, brass slug

## Assembly

`renders/FCL_assembly.mp4` shows these steps (in desk order: lid first, then the stack, then the front shell).

1. **Blocks onto the PCB.** Screw the three aluminium end blocks on with M2.5 screws from the camera side, one small washer between block and PCB at each screw. Cells 1 and 3 have their block on the left edge, cell 2 on the right edge.
2. **PCB-side cell cradle** onto the back of the PCB.
3. **LCD-side cell cradle** on top of it. It also carries the LCD.
4. **LCD.** Push the ribbon into J7 and close the latch, then lay the TFT on the cradle. The LCD goes on before the case.
5. **Rear shell.** Press in the four M2.5 inserts and the 1/4-20 insert. Snap the two button plungers in from the inside, barbed end first, until they click into the counterbore on the eye face.
6. **Drop the PCB and LCD stack into the rear shell.**
7. **Camera into the front shell.** Four M2.5 x 6 screws into the inserts in the posts.
8. **Front shell on.** The camera header plugs into J1 as the shell closes.
9. **Four M2.5 x 10 case screws** in the corners.
10. **Cells.** Slide them in through the blocks: cells 1 and 3 from the left, cell 2 from the right.
11. **Caps.** Brass slug and spring go in after the cell, then the MS3181 cap: push on and turn a quarter.

The video shows the right-hand block only being seated at step 1; it is now screwed like the others.

Preparing a cap (once per cap): dot of RTV on the cap's gasket, press the brass disc onto it, solder the spring lug to the disc.

## Fixed-cell variant (2026-11-26)

For boards with the spring contacts fitted (BT13 / BT23 / BT33) and no battery blocks or caps. The two shells differ (side walls closed
where the caps would come out) and so does the PCB-side cradle. LCD-side cradle, button actuators and hardware are the same parts.

- Print `print/FCL_case_rear_fixed` and `print/FCL_case_front_fixed` instead of `FCL_case_rear` / `FCL_case_front`.
- Leave out: the three blocks, cap stacks, slugs and the block screws.
- Cell 2 sits 4.4 mm further left than in the block version (against its + contact).
- Renders: `renders/fixed_*.png`. Build: `FCL_BATTERY=fixed python case/assembly/build_case.py`, then
  `FCL_BATTERY=fixed python case/assembly/render_case.py`. Assembly STEP: `build/FCL_case_assembly_fixed.step` (not in git).
- The PCB-side cradle is a different part here: `print/FCL_cell_cradle_fixed`. It runs the full width and has an end wall
  0.28 mm behind each of the six contact plates (three springs, three + contacts), with pockets for the plates and
  solder feet and a slot so it drops over the springs. The push of each spring is carried through the cradle from one
  end wall to the other, not by the solder joints or the shell.
- Order: cradle onto the PCB over the contacts, cells in, LCD-side cradle on, then the whole stack into the rear shell.
- The springs are drawn squeezed to 49 % of their free length (11.1 mm free, 5.4 mm fitted), ending on the cell.
- The interference check is clean except 0.17 mm3 front shell x camera and 1.2 mm3 where the + contact bumps touch
  the cells. The squeezed springs clear the small parts under them. Not printed or test-fitted. To change a cell you
  open the case.

## Regenerating

The case follows the PCB, so it is generated by script (CadQuery) from a STEP export of the board.

```
kicad-cli pcb export step FCL.kicad_pcb -o board.step
FCL_BOARD_STEP=board.step python case/assembly/build_case.py        # 5 to 10 minutes
python case/assembly/render_case.py
python case/assembly/make_assembly_video.py                # and again with FCL_BATTERY=fixed in front
flatpak run --command=freecadcmd org.freecad.FreeCAD case/assembly/freecad_case.py case case/freecad/FCL_case.FCStd
flatpak run --command=freecadcmd org.freecad.FreeCAD case/assembly/freecad_case.py case case/freecad/FCL_case_fixed.FCStd fixed
```

Needs Python with CadQuery and VTK, plus ffmpeg for the video. `build_case.py` prints an interference check at the end; the only overlaps expected are the O-ring squeeze and the bayonet-pin press fit in the cap stacks.

## Open

- B0 (power button) sits under cell 3 and cannot be reached from outside. It has to move on the PCB.
- Rebuild with the common battery block (see the mismatch note above).
- One camera post touches a small part on the camera board by 0.17 mm3 in the model. Relieve it after measuring a real module.
- Tripod boss is a plain 1/4-20 insert. A Picatinny adapter is planned later.
