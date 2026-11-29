# How far the unit can range a drone

The DRONES page measures a drone's width in pixels and turns it into a distance for a drone of known size
(0.61 m, 2 ft, by default). The first simulation (`doc/fw/fpga_drones_sim.mp4`, 2026-11-28) used a perfect
pinhole camera. This study makes the camera realistic and asks how far a 2 ft drone is still sized correctly.

Made by `python fpga/full/drone_study.py` (about 15 minutes on 6 cores; `--chart` redraws the chart from the
stored results in `fpga/full/drone_study.json`; `--sobel` runs the finder as it was before, results in
`fpga/full/drone_study_sobel.json`). It renders the sky with one drone, passes it through the lens and the sensor
below, then through the same chain as the unit: the object finder `fcl_blob.v` (its Python model, identical pixel
for pixel) and the firmware's `fcl_calc.drone_ranges`. Each case is 12 pictures with the drone at a different place
within a pixel and new noise.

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

The finder (since 2026-11-29) counts a pixel that differs in colour from four pixels around it (64 columns left
and right, 16 rows up and down) and from their mean: `|dR| + |dG| + |dB|` above the contrast threshold. Before, it
counted the white pixels of the camera design's edge filter, which looks at brightness only.

**Sized to within 15 %** (every distance up to it, in at least 80 % of the pictures), dark grey drone, at the
threshold the page uses (8; 16 at dusk, where the page steps up because of noise). In brackets: the edge filter
before (threshold 8, 12 at dusk).

| Lens | Clear day | Hazy day | Overcast | Dusk |
|---|---|---|---|---|
| 2.5 mm | 250 ft (130) | 400 ft (160) | 400 ft (200) | 100 ft (60) |
| 3.5 mm (stock) | 320 ft (200) | 320 ft (200) | 250 ft (320) | 130 ft (100) |
| 6 mm | 500 ft (320) | 500 ft (400) | 640 ft (400) | 250 ft (160) |

**Light grey drone** (150, 150, 155), threshold 8:

| Lens | Clear day | Hazy day | Overcast |
|---|---|---|---|
| 2.5 mm | 100 ft (not seen) | 40 ft (not seen) | 80 ft (40) |
| 3.5 mm (stock) | 130 ft (not seen) | 60 ft (not seen) | 130 ft (80) |
| 6 mm | 200 ft (not seen) | 100 ft (not seen) | 200 ft (160) |

Beyond that the drone is still seen (as `>...FT`, or with a larger error) for about twice the distance.

1. **The lens matters most.** A longer lens makes the drone more pixels wide. The stock lens is narrower than
   the firmware assumed (`CAM_HFOV_DEG` = 40 is 2.5 mm), so the first job on a real unit is the lens step of the
   calibration: with the wrong angle every distance is wrong by the same factor.
2. **Colour finds the light grey drone.** Light grey is about as bright as a blue sky, so the edge filter missed
   it; it differs in colour (redder, less blue), which the contrast test adds up.
3. **One pixel against its surroundings, not a 3 x 3 filter.** The edge filter spread every edge over 2-3
   pixels and needed a correction of up to 2.3 px; the contrast test's box is within +1.6 px (near) to -0.5 px
   (250 ft) of the drone at threshold 8 with no correction. A higher threshold drops the edge pixels a drone only
   partly covers: `fcl_calc.drone_pad` takes 0.15 px a step off above 8, fitted at the far end (boxes of 4-8 px),
   where one pixel is 15 %.
4. **Noise.** Plain sky gave no false drones at 8 or above on a clear, hazy or overcast day; at dusk 4 per picture
   at 8, 8 (overflow) at 12, 0.2 at 16, none at 24. The page starts at 8, goes up a step (4) after a second of 3 or
   more specks, up to 20, and back down to 8 after clean sky (`fcl_app.Drones`).
5. **Lower than 8 does not help.** At 4 the drone is seen further but noise fills the finder on all but a clear
   day.
6. **What it ignores.** A pixel with a neighbour like itself is not counted: an edge of a cloud, a wire or a pole,
   the horizon. A smooth change of the sky (brighter on one side) is not counted either: the mean of the four is
   like the pixel. A small cloud (under 64 x 16 pixels) is, and is left out by its size and shape only if it is
   wider than 5 degrees or higher than a drone; a drone in front of one is still found where the cloud is plain.

## Tracking

The page follows each drone from picture to picture (`fcl_calc.DroneTracker`, tested by
`firmware/sim/test_track.py`). With the +-1 px a width varies from picture to picture, averaging over 2 s brings
the distance of a drone at 150 ft from +-10 % per picture to about +-4 %. A drone coming nearer at 10 m/s reads
9-11 m/s after 1.5 s. A box seen in fewer than 3 pictures in a row (noise, a bird crossing) is not shown; a false
box that stays put is still shown.

## Not modelled

The drone turned (a quadcopter seen corner-on is wider), motion blur and the rolling shutter, auto exposure,
a drone in front of clouds, trees or ground, the OV7670's own colour processing and the camera's real noise
(the figures above are estimates from its datasheet class, not measured). The first board should be checked
with a target of known size at measured distances, in sun and under cloud.
