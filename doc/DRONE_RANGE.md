# How far the unit can range a drone

The DRONES page measures a drone's width in pixels and turns it into a distance for a drone of known size
(0.61 m, 2 ft, by default). The first simulation (`doc/fw/fpga_drones_sim.mp4`, 2026-11-28) used a perfect
pinhole camera. This study makes the camera realistic and asks how far a 2 ft drone is still sized correctly.

Made by `python fpga/full/drone_study.py` (about 15 minutes on 6 cores; `--chart` redraws the chart from the
stored results in `fpga/full/drone_study.json`). It renders the sky with one drone, passes it through
the lens and the sensor below, then through the same chain as the unit: the camera design's edge filter, the
object finder `fcl_blob.v` (its Python model, identical pixel for pixel) and the firmware's
`fcl_calc.drone_ranges`. Each case is 12 pictures with the drone at a different place within a pixel and new noise.

![range against threshold](manual/drone_range.png)

## The camera modelled

| | |
|---|---|
| Lens | 2.5 mm (what `CAM_HFOV_DEG` = 40 degrees over the panel's 480 columns means), 3.5 mm (Arducam's stock OV7670 lens, 45 degrees diagonal), 6 mm (about 27 degrees diagonal; sold for the same modules) |
| Blur | lens: Gaussian, sigma 0.7 px (0.9 at dusk); colour filter and its interpolation: 0.5 px |
| Noise | per pixel and colour, sigma 0.6 % of full scale on a clear or hazy day, 1.5 % overcast, 4 % at dusk |
| Haze | contrast falls as exp(-3.9 d / visibility): 20 km clear, 4 km hazy, 8 km overcast and dusk |
| Sky | blue (clear), paler (hazy), bright grey (overcast), dim (dusk) |
| Drone | level, seen from the side, dark grey (38, 38, 44) or light grey (150, 150, 155) |

## What it found

**Sized to within 15 %** (every distance up to it, in at least 80 % of the pictures), dark grey drone, at the
threshold the page uses (8; 12 at dusk, where the page steps up because of noise):

| Lens | Clear day | Hazy day | Overcast | Dusk |
|---|---|---|---|---|
| 2.5 mm | 130 ft | 160 ft | 200 ft | 60 ft |
| 3.5 mm (stock) | 200 ft | 200 ft | 320 ft | 100 ft |
| 6 mm | 320 ft | 400 ft | 400 ft | 160 ft |

Beyond that the drone is still seen (as `>...FT`, or with a larger error) for about twice the distance.

1. **The lens matters most.** A longer lens makes the drone more pixels wide. The stock lens is narrower than
   the firmware assumed (`CAM_HFOV_DEG` = 40 is 2.5 mm), so the first job on a real unit is the lens step of the
   calibration: with the wrong angle every distance is wrong by the same factor.
2. **A light grey drone against a blue sky is invisible.** The edge filter works on brightness only, and light
   grey is about as bright as blue sky. It shows against an overcast sky (sized to 80-160 ft) and not at all at
   dusk. Seeing it needs a colour difference in the edge filter (a change to the camera design).
3. **Blur makes a box wider or narrower than the drone, depending on the threshold.** A low threshold takes in the
   blurred edge (+2.3 px at 4), a high one loses the thin rotor tips (-0.9 px at 20); a clear blue sky gives about
   1 px less than that, a bright overcast sky 1 px more. `fcl_calc.drone_pad(threshold)` takes the hazy-day value
   off; what is left is about +-1 px, +-10 % at 10 px.
4. **Noise.** Plain sky gave no false drones at any threshold on a clear or hazy day, 3 per picture at threshold 4
   overcast, and at dusk 8 or more (the finder overflows) below 12. The page therefore starts at 8, goes up a step
   after a second of 3 or more specks, and back down to 8 after clean sky (`fcl_app.Drones`).
5. **Lower than 8 does not help.** At 4 the drone is seen further but sized worse, so 8 is the page's lowest.

## Tracking

The page follows each drone from picture to picture (`fcl_calc.DroneTracker`, tested by
`firmware/sim/test_track.py`). With the +-1 px a width varies from picture to picture, averaging over 2 s brings
the distance of a drone at 150 ft from +-10 % per picture to about +-4 %. A drone coming nearer at 10 m/s reads
9-11 m/s after 1.5 s. A box seen in fewer than 3 pictures in a row (noise, a bird crossing) is not shown; a false
box that stays put, such as the end of the runway's edge in the whole-FPGA video, is still shown.

## Not modelled

The drone turned (a quadcopter seen corner-on is wider), motion blur and the rolling shutter, auto exposure,
a drone in front of clouds, trees or ground, the OV7670's own colour processing and the camera's real noise
(the figures above are estimates from its datasheet class, not measured). The first board should be checked
with a target of known size at measured distances, in sun and under cloud.
