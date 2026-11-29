# FCL monocular: developer guide

How the software is layered, how to add a page of your own, and where each thing is tested.
The user's view is in [USER_MANUAL.md](USER_MANUAL.md); the USB protocol in [FIRMWARE_GUIDE.md](FIRMWARE_GUIDE.md).

**Status.** All of this runs in the simulator and passes its tests. Nothing has run on a real board. The ESP32
files run under ordinary Python and under real MicroPython 1.24 on a PC (the Unix port, `test_mpy.py`), with the same
output line for line; they have not run on an ESP32, whose pins, I2S, Wi-Fi and memory limits the PC does not have.

## Layers

```mermaid
flowchart LR
  subgraph FPGA["FPGA (ECP5), no CPU"]
    cam["camera to TFT<br/>(Icestudio project)"] --> osd["overlay<br/>fcl_osd_stream.v"] --> lcd(["round TFT"])
    br["bridge<br/>fcl_bridge.v"] --> osd
    br --> cam
  end
  sens(["IMU, compass, barometer,<br/>ranger, battery ADC,<br/>buttons, servos"]) <--> br
  subgraph ESP["ESP32-S3 (MicroPython)"]
    drv["fcl_bridge.py<br/>driver"] --> hub["fcl_hubpy.py<br/>hub"]
    hub --> app["fcl_app.py<br/>pages, menu"]
    hub --> usb["fcl_usb.py<br/>USB text protocol"]
    hub --> web["fcl_web.py<br/>phone page"]
  end
  br <-- "UART 921600" --> drv
  usb <--> pc(["PC: fcl_dash.py,<br/>fcl_calibrate.py, fcl_log.py"])
  web <--> phone(["phone browser"])
```

| Layer | File | Job |
|---|---|---|
| FPGA bridge | `fpga/bridge/fcl_bridge.v` | reads the sensors on its own clock and time-stamps them, drives servos and outputs, writes the overlay memory; one command frame in, one answer out |
| FPGA overlay | `fpga/osd/fcl_osd.v`, `fcl_osd_stream.v` | 30 x 15 characters, the graphics (reticle, horizon, compass tape) and the down dot over the video on its way to the panel |
| FPGA top | `fpga/full/fcl_top.v` | the camera design + overlay + bridge in one bitstream |
| Driver | `firmware/esp32/fcl_bridge.py` | the bridge's commands as Python calls |
| Hub | `fcl_hubpy.py` with `fcl_fix.py` (attitude filter, viper), `fcl_magcal.py` (compass), `fcl_cfg.py` (calibration values), `fcl_calc.py` (charge, dot, overview text) | turns samples into heading, pitch, roll, height, distance, charge; owns the keys, servos and the screen text |
| **Apps** | **`fcl_app.py`** | **the pages (Level, Height, Bearing, yours), the menu, and the `Unit` calls they use** |
| Outside world | `fcl_usb.py` (USB lines), `fcl_web.py` (phone page, files), `fcl_usbdev.py` (the ESP32's main loop, Wi-Fi, audio, log file) | |
| On a PC | `firmware/tools/fcl.py` (the unit in a script), `fcl_dash.py`, `fcl_survey.py`, `fcl_log.py`, `fcl_calibrate.py`, `fcl_update.py` | everything goes through the USB lines or the phone page's addresses |

A page never talks to a sensor or to the FPGA. It asks the `Unit` for readings and gives back lines of text.

## A page of your own

A page is a class with four optional methods. This is the whole of `firmware/esp32/fcl_user_example.py`, a climb
meter:

```python
import fcl_app

class Climb(fcl_app.App):
    name = "CLIMB"

    def __init__(self):
        self.t0 = None           # start time in ms while running
        self.h0 = 0.0
        self.done = None         # (metres, seconds) of the last climb

    def start(self, unit):       # the page has just been selected
        self.t0 = self.done = None

    def button(self, unit):      # B2
        if self.t0 is None:
            self.t0, self.h0, self.done = unit.time_ms(), unit.height(), None
            unit.beep()
        else:
            self.done = (unit.height() - self.h0, (unit.time_ms() - self.t0) / 1000.0)
            self.t0 = None
            unit.say("climb %+.1f m in %.0f s" % self.done)
            unit.beep(1320)

    def draw(self, unit, put):   # 20 times a second
        put(fcl_app.T_ROW, self.name)
        ...                      # put(row, text) writes a centred line

def setup(apps):
    apps.add(Climb())
```

Try it on a PC:

```
python firmware/sim/fcl_sim.py --user fcl_user_example --web 8080
python firmware/sim/fcl_sim.py --user path/to/my_page.py --web 8080
```

Open `http://127.0.0.1:8080`, press **B1 page** until CLIMB shows, then **B2 action**. On the unit: copy your file
to the ESP32 as `fcl_user.py` (over Wi-Fi: `python firmware/tools/fcl_update.py <address> --pin <pin> --user my_page.py`);
`fcl_usbdev.py` calls its `setup(apps)` at start. A mistake in it is reported on the
USB port (`$I,fcl_user.py stopped: ...`) and the unit carries on without it.

### What a page gets

| Method | Called | Use it for |
|---|---|---|
| `start(unit)` | the page is selected (B1, `mode n`) | reset your state |
| `stop(unit)` | another page is selected | release what you held (a servo, a pan) |
| `button(unit)` | B2 is pressed on your page | your action |
| `draw(unit, put)` | every telemetry frame, 20 per second | `put(row, text)`: a centred line, 30 characters at most |
| `hud` (an attribute) | read every frame | graphics while your page shows: `fcl_app.RETICLE | fcl_app.HORIZON | fcl_app.TAPE`, 0 for none |

A second example, with a test at its end, is the parking sensor of [lesson 6](lessons/README.md)
(`doc/lessons/examples/lesson6_page.py`). A page file must import nothing the ESP32 lacks: `math` and `fcl_app` are
safe; `os.path`, `random.Random` and `str.ljust` are not there. `python firmware/sim/test_mpy.py` shows what real
MicroPython accepts.

Rows for a page: `T_ROW` 4 (title), `V_ROW` 5, `V2_ROW` 8, `H_ROW` 9 (hint). The other rows belong to the Overview
text, which stays on screen under your page. The screen is round: rows 4 to 10 show 24 or more characters, row 1
about 18, row 0 about 10.

### The `Unit` calls

| Call | Gives / does |
|---|---|
| `unit.heading()`, `unit.pitch()`, `unit.roll()` | degrees; heading 0 = north, clockwise; pitch + = lens up; roll + = right side down |
| `unit.height()` | metres above the last zero (barometer) |
| `unit.pressure()` | hPa |
| `unit.distance()` | metres from the ranger, or `None` when nothing is in reach (about 4 m) |
| `unit.cells()` | `[(millivolts, percent or None, degrees C)]` for the three cells |
| `unit.time_ms()` | the unit's clock, milliseconds |
| `unit.servo(n, us)` | servo 1..6, pulse 500..2500, 0 = off |
| `unit.follow(on)`, `unit.pan(heading or None)` | level servo; servo 2 holds a heading |
| `unit.zero()`, `unit.view(edges)`, `unit.overlay(mask)` | zero the height; camera or edge picture; Overview items |
| `unit.graphics(mask)` | graphics on every page (the user's setting; your page's own are its `hud` attribute) |
| `unit.beep(hz, ms)` | a tone on the speaker |
| `unit.say(text)` | one `$I,text` line on the USB stream and in the log |
| `unit.line(text)` | a line of your own kind, as it is (`$X,...`): for results a PC tool should read, as the Survey page's `$P` |

### Rules that keep the unit responsive

- `draw` runs 20 times a second between sensor frames. Keep it to arithmetic and a few `put` calls: no loops over
  history, no file access, no waiting.
- Do not call the bridge driver from a page. `Unit` calls are safe: the hub sends commands to the FPGA only from
  its `tick_ms`, never while frames are being read (a command sent then would be answered out of order).
- Readings can be `None` before the first frame; `button` and `draw` are only called once there is telemetry.
- Text is ASCII 32..126: that is what the FPGA's font has.

## Keys and the menu

`fcl_hubpy.Hub._inputs` only notes key changes; `tick_ms` turns them into `"B1"`, `"B2"` or `"B1L"` (B1 held 0.7 s;
B1 acts on release so that holding it can mean something else) and hands them to `Apps.key`. The menu is a tuple of
`(label function, action function)` in `Apps.__init__`: add a pair to add an item.

In the full FPGA design B1 and B2 are also wired to the camera design's own keys (view, threshold). At start the hub
sets OUT bit 7, which hands the two buttons to the ESP32; from then on the hub presses the video keys itself
(OUT bits 4, 5, 6, held 100 ms each). If the ESP32 never starts, B1 and B2 work the picture directly, as in the
camera-only design. The video logic only has a toggle for the view, so the hub keeps count of which view is on.

## Graphics

The FPGA draws three things under the text from 8 bytes the hub sends when they change (bridge command 0x29,
`fcl_bridge.osd_hud`): which of them are on, the horizon as a line `a*dx + b*dy + 128*c = 0` in pixels from the screen
centre, and how far the compass ticks are moved. `fcl_calc.hud_values(heading, pitch, roll, hfov)` makes the numbers;
`fcl_osd.v` tests every pixel against them (two multipliers and a few comparators). The same pixel rules are in
`firmware/sim/fcl_osd.py` (`hud_pixel`), and `fpga/osd/test_osd.py` compares the two for whole frames. What is drawn
on a page is `hub.hud_mask | page.hud`, nothing while the menu is open. The USB stream reports it as
`$H,flags,a,b,c,tape`; the phone page draws its preview from the same five numbers.

To add a shape: a flag bit and the pixel test in `fcl_osd.v` and in `hud_pixel`, a frame in `test_osd.py`, the
bit's name in `fcl_calc.py` / `fcl_app.py` and in the `hud` command.

## Drone ranging

`fpga/osd/fcl_blob.v` watches the camera picture that goes to the overlay and finds the pixels that stand out
from the sky around them: each pixel P is compared with four others, 64 columns left and right and 16 rows up and
down, and counts when |dR| + |dG| + |dB| to every one of them, and to their mean, is above the threshold. An edge or
a wire has a neighbour like itself, a smooth change of the sky has a mean like P, so only objects smaller than
64 x 16 pixels pass, whole. The test runs 16 rows behind the picture: five delay lines (`fcl_delay.v`, 16 block
RAMs and some LUT RAM) hold the pixels between. It keeps up to 8 boxes of such pixels above a line
`a*x + b*y + 128*c > 0` (the horizon, moved up a few pixels by `fcl_calc.blob_line`). A pixel joins a box within 6
pixels of it; boxes it touches merge (6, not 3: a drone's thin arms leave gaps, and a cloud's pieces would otherwise
fill the 8 places). At the end of each picture the boxes are latched; bridge command 0x2B reads them (42 bytes),
0x2A sets the line, the threshold (flags bits 7..2) and turns the finder and the yellow frames on. The finder used
the edge view's white pixels before 2026-11-29; `fpga/full/drone_study.py --sobel` still compares with that.
`fpga/osd/blob_model.py` is the same in Python and `fpga/osd/test_blob.py` compares the two.

The ESP32 (`fcl_hubpy._telemetry`, only on a page with `ranging = True`) reads the boxes every telemetry frame;
`fcl_calc.drone_ranges` turns a box's width (corrected for roll) into metres with the focal length from the
calibrated lens angle (480 / 40 degrees = 687.5 px by default): `d = width_m * f / (px - drone_pad(threshold))`,
where `drone_pad` corrects for the edge pixels the threshold lets in or leaves out. Under 3 pixels it is reported as a lower bound; boxes
wider than 5 degrees are left out. The DRONES page (5) writes the distances under the boxes and sets the
contrast threshold from the noise it sees (`fcl_calc.drone_noise`).

`fcl_calc.DroneTracker` follows the boxes from picture to picture. Each box centre becomes a direction in the world
(`box_direction`, the inverse of the camera with the unit's heading, pitch and roll), so turning the unit does not
break a track; a box is paired with the nearest track within 2 degrees (plus its size) of where that track is
expected. Only tracks seen in 3 pictures are shown; one unseen for 0.6 s ends. The distance is a line fitted
through the last 2 s of distances, its slope the closing speed, given when at least 1 m/s and 3 times its standard
error. The `$D` line carries the track number and speed. `firmware/sim/test_track.py` tests it.

The overlay (`fpga/osd/fcl_osd.v`) has two rings, set by bridge command 0x2C (ring, on, red, x, y, radius): green
3 px or red 2 px wide with a black edge, drawn over the graphics and under the text; `fcl_osd.py` has the same
pixels and `fpga/osd/test_osd.py` compares them. `fcl_calc.drone_rings` puts the green one on the nearest tracked
drone and the red one on the next; the hub switches the fastest approaching drone's ring on and off every 250 ms.

`python fpga/full/drone_study.py` simulates a realistic camera (lens, blur, noise, haze, drone colour) through the
same models and gives the reach in `doc/DRONE_RANGE.md`.

`python fpga/full/sim_drones.py --run P R` / `--assemble` runs it through the whole FPGA design (two passes of 4
parts, about 2.5 hours each with the 4 parts at once): four drones at 80, 160, 320 and 640 ft; pass 2 writes the
distances the ESP32 computes from pass 1's answers, and its answers must equal pass 1's. `fpga/full/sim_video.py`
does the same without drones for the horizon line (`doc/fw/fpga_horizon_sim.mp4`).

## From a PC: fcl.py

```python
import sys; sys.path.insert(0, "firmware/tools")
import fcl
with fcl.connect("sim", realtime=False) as u:      # or "COM7", "tcp:127.0.0.1:7007", "replay:trip.log"
    u.command("sim set heading 90")                # simulator only: turn the unit
    u.wait(3)
    print(u.heading, u.pitch, u.height, u.distance)
    u.page("survey"); u.key("B2")
    print(u.points(), u.rows)                      # the Survey points; the LCD rows the page wrote
    for t in u.telemetry(count=10):
        print(t["t_ms"], t["alt_m"])
```

`realtime=False` gives a simulator whose time only moves in `wait()` and `command()`: 4 s of the unit take about
half a second, and a script gives the same result every run. That is how the lessons and `test_tools.py` use it.
A refused command raises `fcl.Error` with the unit's text.

## Compass: hard and soft iron

`fcl_magcal.py` fits a sphere to compass readings (hard iron: a constant offset), automatically while the unit is
used and on request (`magcal start`). In a manual calibration that has seen all six directions it also fits an
ellipsoid (soft iron: steel near the sensor bends the field), and keeps it if it fits clearly better and is no more
squashed than 1.5 : 1. The result is a 3 x 3 matrix, stored in `magcal.json` and applied by `fcl_fix.mag_step` to
every reading after the offset, in Q14 integers. The `$M` line ends with the ellipsoid's axis ratio (1.00: none).
`sim softiron xx yy zz xy xz yz` bends the field in the simulator; `test_magcal.py` checks that a 1.18 : 0.86 bend
with skew is taken out (heading within 0.5 deg on a level turn, 13.5 deg wrong without the matrix) and that a unit
without one keeps the sphere.

## Calibration values

`fcl_cfg.py` holds the names, defaults and limits (the table at its top). The hub applies them where a reading is
made. To add one: a row in `DEFAULTS`, a use in `fcl_hubpy.py`, and if a person has to measure something, a step
in `firmware/tools/fcl_calibrate.py` (a function that returns `[(name, ok, text)]`, plus an entry in `RUN` and
`STEPS`, plus what the simulated user does for it in `DemoUser`).

## The phone page

`fcl_web.py` is one file: a non-blocking HTTP server polled from the main loop and the page as a string.

| Address | Does | Who |
|---|---|---|
| `GET /` | the page | anyone |
| `GET /s` | the state as JSON: telemetry, LCD rows, graphics, level trim, whether a PIN is set | anyone |
| `POST /c` | one command line: those in `ALLOWED` | anyone |
| | those in `PIN_ALLOWED` (`cal`, `reboot`, `fpga`) | header `X-Pin` |
| `GET /files` | names, sizes and CRC-32 of the `.py`, `.bit` and `.log` files | anyone |
| `GET /f/<name>` | one of those files, sent a piece per call of `poll()` | anyone |
| `PUT /f/<name>` | store a `.py` or `.bit`; header `X-Crc`; written as `<name>.new`, renamed when whole and correct | header `X-Pin` |

The PIN is set on the USB port only (`webpin`), kept in `webpin.txt` (never served), and with none set the PIN
actions are refused. Five wrong PINs lock them for a minute. It is sent in clear text over HTTP: enough against a
neighbour on the same Wi-Fi, not against someone recording the network. The page polls `/s` three times a second;
there is no websocket. A connection is a small state machine (reading a request, receiving a file, sending a
file), so a 440 kB bitstream moves between sensor frames without stopping them.

## FPGA builds

| Bitstream | Build | What |
|---|---|---|
| full | `python fpga/full/build_full.py` | camera to TFT + overlay + bridge: the unit's bitstream |
| bridge | `python fpga/bridge/build_bridge.py` | the bridge alone: first bring-up of sensors, buttons, servos |
| camera | `python fpga/build.py` | the Icestudio camera project alone |

`python fpga/make_prebuilt.py` builds all three, runs the tests and stores the results with checksums in
`fpga/prebuilt/`; `--check` rebuilds and compares.

Clocks of the full design, as built on 2026-11-27 (nextpnr's estimates; `fpga/prebuilt/MANIFEST.md` has the
figures of the stored build):

| Clock | Runs at | From | Drives |
|---|---|---|---|
| board | 25 MHz | oscillator Y1 | bridge, overlay text memory, camera clock output |
| memory | 100 MHz | PLL, 25 x 4 | camera capture, the FIFOs, SDRAM controller, edge filter |
| pixel | 17.857 MHz | PLL, 25 x 5 / 7 | LCD timing, panel set-up, overlay |

`python fpga/full/test_full.py` simulates the whole of it for 113 ms (about an hour): a camera model sends a known
picture, an SDRAM model stores it, a script plays the ESP32, and every pixel that leaves for the panel is compared
with what it should be. Run it after any change to the camera project or to `fpga/full`.

The full design takes the generated `main.v` unchanged. `build_full.py` writes `fcl_cam.v`, the same module with the
port names of the `.ice` file, and the pin file from the `.ice` pins plus `firmware/hub/fcl_hub_pins.lpf`. The
overlay sits between the camera design's LCD outputs and the pins; it recovers the pixel position from DE and VS
and delays the sync signals by its own three clocks. The pixel clock is the camera design's `debug-OUT` output.

The camera project (`fpga/CameraToTFTSobel_FCL.ice`) is an Icestudio file: open it in Icestudio to see the blocks.
`fpga/build.py` generates the same Verilog Icestudio would, so changes made in either place build the same way. A
change to a code block shows in `git diff` as one long line of JSON; `python fpga/build.py --gen-only --out x` and
a diff of `x/main.v` against `fpga/prebuilt/camera/main.v` shows it as Verilog.

## Tests

| Test | Covers | Run |
|---|---|---|
| `test_track.py` | drone tracking: false boxes left out, track numbers kept while turning, distance averaged, closing speed | `python firmware/sim/test_track.py` |
| `test_blob.py` | `fcl_blob.v`, the drone finder, against `blob_model.py` in Icarus Verilog: boxes and frame pixels for 10 pictures (drones, borders, a cloud, a wire, noise, thresholds). About 30 minutes | `python fpga/osd/test_blob.py` |
| `test_app.py` | pages, the tools incl. Survey, the menu, graphics, `$L` / `$H` / `$P` lines, logging, calibration values, pan hold, the example page | `python firmware/sim/test_app.py` |
| `test_web.py` | the phone page over real sockets: page, state, commands, refusals, the PIN and its lock, files up (CRC, broken, refused names, 300 kB) and down, a silent client | `python firmware/sim/test_web.py` |
| `test_tools.py` | `fcl.py`, `fcl_survey.py`, `fcl_update.py` against the simulator | `python firmware/sim/test_tools.py` |
| `test_lessons.py` | the six lesson scripts | `python firmware/sim/test_lessons.py` |
| `test_mpy.py` | the ESP32 files under real MicroPython (Unix port, 64- and 32-bit): imports, a 40 s session compared line for line with ordinary Python, and the real main loop `fcl_usbdev.run()` with stand-ins for pins, I2S, UART and Wi-Fi, a 440 kB upload while it runs, and the heap it needed. `FCL_HEAP=192K` caps the heap. Says SKIPPED when there is no `micropython` | `MICROPYTHON=/path/to/micropython python firmware/sim/test_mpy.py` |
| `test_esp32_qemu.py` | on an emulated ESP32 (Espressif's QEMU, the official MicroPython 1.24.1 firmware with PSRAM): the viper code as Xtensa machine code on integer test data, exactly as ordinary Python (`viper_check.py`), and the 40 s session within a 32-bit-float tolerance. About 40 minutes. `--analyse esp32_session.txt` compares a kept run again | on the Linux VM: `python3 firmware/sim/test_esp32_qemu.py --qemu ~/fpga-cases/esp32qemu` |
| `check_pins.py` | every pin of the full FPGA design against the routed board: through J1 and J7 to the camera and panel pins, named nets for the rest, the JTAG pins; every GPIO the firmware uses against the ESP32 module's pads | `python fpga/check_pins.py` |
| `test_calibrate.py` | the guided calibration against simulated hardware with errors built in | `python firmware/sim/test_calibrate.py` |
| `test_usb.py` | the USB stream: every older command, buttons, Wi-Fi, audio, overlay | `python firmware/sim/test_usb.py` |
| `test_filter.py`, `test_magcal.py` | attitude filter; compass calibration | `python firmware/sim/test_filter.py`, `test_magcal.py` |
| `test_bridge.py` | `fcl_bridge.v` in Icarus Verilog against the Python model | `python fpga/bridge/test_bridge.py` |
| `test_osd.py` | the overlay pixel for pixel (text, dot, graphics), alone and behind `fcl_osd_stream.v` with video timing and a second clock | `python fpga/osd/test_osd.py` |
| `test_full.py` | the whole FPGA design: clocks, camera set-up, panel set-up, a camera picture through the SDRAM to the panel pins pixel for pixel, the view key and the edge view, the bridge alongside (75 minutes or more). `--photo`: a real photo instead of the coloured blocks, exact too; it writes `doc/manual/fpga_photo_*.png` | `python fpga/full/test_full.py` |

**The heap.** The running unit (main loop, pages, phone page, a 440 kB upload, and in the test also the simulated
sensors and FPGA bridge) runs in a 192 KB heap and not in 160 KB; about 116 KB is in use at 32-bit. The ESP32-S3
with 2 MB of PSRAM has about ten times that.

**The emulated ESP32.** Set up on the Linux VM in `~/fpga-cases/esp32qemu`: Espressif's QEMU release
(`qemu-xtensa-softmmu-esp_develop_9.2.2_20261109`), its one missing library (`libslirp0`, unpacked from Debian's
package into `lib/`), and `flash32.bin`, a 4 MB image with `ESP32_GENERIC-SPIRAM-20241129-v1.24.1.bin` at 0x1000.
It emulates the ESP32, not the S3: the emulator's S3 machine stops at the S3 firmware's USB set-up. Both chips are
Xtensa and MicroPython uses the same viper code generator for them. `esp_raw.py` copies files over the emulated
UART in the raw REPL's raw-paste mode (flow controlled; plain writes lose bytes). The copy takes 5 to 13 minutes.

Result (2026-11-28): the filter and the CRC give exactly ordinary Python's numbers as Xtensa machine code. The whole
session runs on the emulated board, web server included. MicroPython on the ESP32 calculates with 32-bit floats,
the PC with 64-bit ones: 598 of 710 lines are identical, the rest within heading 0.05 deg, pitch and roll 0.01 deg,
height 1 cm, a rounded number one off, or a slewing value one frame (20 ms) late. That is what the unit will do.

**The installer on the emulated ESP32** (`fcl_install.py --port 5556` against a fresh emulated board): MicroPython
answered, 22 files copied and checked, `wifiman.conf` and `webpin.txt` written, restart. After the restart it found a
real fault: `boot.py` (from esp32ecp5) started WebREPL, which raises an error on a board where WebREPL was never set
up, and an error in `boot.py` keeps MicroPython from running `main.py`, so the unit's software never started. Fixed
(WebREPL is now optional). Past that, `main.py` starts Wi-Fi, which the emulator does not have (the chip stops at
the radio's registers), so the emulator cannot run the unit's start-up further. The real ESP32 has the radio.

**Precompiled files, measured and not used (2026-11-28).** `firmware/sim/measure_mpy.py` compares the unit's modules as `.py` and as `.mpy` (mpy-cross 1.24.1, `-march=xtensawin`) on the emulated ESP32: the `.mpy` files take 76 kB of heap instead of 99 kB and import a third faster, and are 63 kB instead of 133 kB on the flash. With about 2 MB of heap that is not needed, and a `.mpy` file only loads on the MicroPython version it was made for. Worth doing if memory ever runs short: build with mpy-cross for that firmware version, and remove the `.py` files of the same name.

What the simulator is: the ESP32 files run as they are, on a Python model of the bridge that is checked frame by
frame against the Verilog, on register-level models of the sensors. What it cannot show: timing and memory on the
real ESP32, real sensor behaviour, and the FPGA on a board.

Running the files under real MicroPython found three faults that ordinary Python had hidden (2026-11-27): the
bridge driver deleted slices of a bytearray, which MicroPython cannot do (the driver would have stopped at the
first frame); the attitude filter had a number above 2^30 in viper code, which a 32-bit MicroPython does not take
as a native integer; and a log file that could not be opened stopped the main loop. `test_mpy.py` passes with a
64-bit and a 32-bit build of MicroPython; `fcl_fix.py` gives the same results with both word sizes. What remains is
the ESP32 itself: Xtensa machine code instead of x86, its memory, and its real pins and radio.

## Not done

- Nothing has been loaded into a board. The whole FPGA design is simulated with models of the camera, the SDRAM
  and the panel's pins; those models have no delays.
- **Timing margin of the memory clock.** It runs at 100 MHz and nextpnr estimates 103 MHz possible: a pass by 3 %.
  The SDRAM's own timing against the FPGA's pins (clock out, data back) is not checked by any tool here. A picture
  with wrong pixels on the first board would point at this; the lever is the phase of the SDRAM clock, which is
  the inverted memory clock today.
- **Memory clock and the drone finder.** Adding `fcl_blob.v` first cost the 100 MHz memory clock its margin
  (87 to 99 MHz over 5 seeds); the slow paths were the camera design's own, spread out by the extra logic. Since
  2026-11-28 the finder is smaller (equality tests for the frames, a merge tree) and `build_full.py` runs nextpnr
  with `--placer-heap-timingweight 30 --tmg-ripup`: 4 of 4 seeds pass, 104 to 109 MHz. The drone rings
  (2026-11-29) and a newer Yosys took it under again (87 to 99 MHz over 5 seeds): the slowest path was the camera
  design's FIFO, its synchronised grey read pointer turned to binary (a 6-level XOR chain) and subtracted in one
  cycle. That conversion is now registered (`r_ptr_sync[i] <= ...` in the .ice; one more cycle on a pointer
  already 2 cycles old, so the count can only read fuller): full 107.8 MHz, full87 106.5, camera 115.9 (`build.py`
  now uses the same nextpnr options). The colour contrast finder (2026-11-29, 16 more block RAMs, about 2,500
  LUTs) leaves full at 102.1 MHz and full87 at 91.3 (at 87.5): passing, with 2-4 % to spare. If a later change
  takes it under, try seeds before anything else. The SDRAM's pin timing is still not checked by any tool here.
- **Tearing.** The camera design keeps one picture in the SDRAM, so the panel can read it while the camera writes
  the next: in the horizon simulation 2 of 22 pictures show the top of one camera frame and the bottom of the next.
  It shows when the view moves. A second picture buffer (the SDRAM has room) would remove it.
- The camera capture, the SDRAM clock and the pixel clock of the camera project were changed on 2026-11-27
  (`fpga/IO_REMAP.md`, Clocks). The project's author should look at those three blocks in Icestudio.
- The phone page's PIN is not encryption. HTTPS on the ESP32 would need certificates and more memory.
- Audio and the phone page at the same time have not been tried on the ESP32.
- A file upload larger than the free flash is refused only when the write fails; the update tool does not ask for
  the free space first.
