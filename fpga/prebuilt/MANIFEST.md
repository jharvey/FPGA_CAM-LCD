# Stored build outputs

Written by `python fpga/make_prebuilt.py` on 2026-11-28. Check your own build against these with `python fpga/make_prebuilt.py --check`.

Built from commit `fab704090d7c9f658717e934212a4d01bae83772` plus uncommitted changes in fpga/ or firmware/.

| Design | Bitstream | What it is |
|---|---|---|
| full | `full/fcl_full.bit` | camera to TFT with the LCD overlay and the sensor bridge (`fpga/full/fcl_top.v`): the bitstream the unit runs. Timing and size: `full/build_summary.txt`. |
| full87 | `full87/fcl_full_87.bit` | the same with the memory clock at 87.5 MHz instead of 100 (`build_full.py --mem-mhz 87.5`): the fallback if the first board shows wrong pixels. |
| bridge | `bridge/fcl_bridge.bit` | the sensor bridge alone (`fpga/bridge/fcl_bridge_top.v`): sensors, ADC, buttons, servos from the ESP32. No camera or LCD. For first bring-up. |
| camera | `camera/main.bit` | camera to TFT with the Sobel view alone (`fpga/CameraToTFTSobel_FCL.ice`): no bridge, no overlay. |

None has been loaded into a real board. nextpnr runs with a fixed seed, so the same tool versions should give the same files.

## Timing

From nextpnr, after routing. A FAIL is the tool's estimate for the slowest path, not a measurement.

| Design | Clock | Result |
|---|---|---|
| full | `$glbnet$cam.m.w25` | 104.80 MHz possible, PASS at 100.00 MHz (SDRAM clock of the camera design) |
| full | `$glbnet$cmos_xclk$TRELLIS_IO_OUT` | 57.87 MHz possible, PASS at 25.00 MHz (25 MHz board clock: bridge, overlay text memory, camera set-up) |
| full | `$glbnet$pix_clk_out$TRELLIS_IO_OUT` | 32.23 MHz possible, PASS at 17.86 MHz (LCD pixel clock, 25 MHz x 5 / 7) |
| full87 | `$glbnet$cam.m.w25` | 109.84 MHz possible, PASS at 87.50 MHz (SDRAM clock of the camera design) |
| full87 | `$glbnet$cmos_xclk$TRELLIS_IO_OUT` | 57.09 MHz possible, PASS at 25.00 MHz (25 MHz board clock: bridge, overlay text memory, camera set-up) |
| full87 | `$glbnet$pix_clk_out$TRELLIS_IO_OUT` | 31.56 MHz possible, PASS at 17.86 MHz (LCD pixel clock, 25 MHz x 5 / 7) |
| camera | `$glbnet$v40f83b$TRELLIS_IO_IN` | 58.22 MHz possible, PASS at 25.00 MHz |
| camera | `$glbnet$v79e9a8$TRELLIS_IO_OUT` | 82.19 MHz possible, PASS at 17.86 MHz |
| camera | `$glbnet$w25` | 101.41 MHz possible, PASS at 100.00 MHz |

All clocks pass by this estimate; the memory clock (100 MHz) has the smallest margin. Builds before 2026-11-27 did not tell nextpnr the clock frequencies, so it checked every clock against 12 MHz; with the frequencies given, the camera design's memory clock failed at 142.9 MHz, and the project was changed (`fpga/IO_REMAP.md`, section Clocks).

## Whole-design simulation

`python fpga/full/test_full.py` takes about an hour and is run by hand, not by this script. Its last stored output is `test_full.txt`: first line `python fpga/full/test_full.py, run 2026-11-28 on the FPGA sources of commit 33813603 (the stored bitstreams were built from those sources)`, last line `clocks: pixel 17.86 MHz, SDRAM 100.00 MHz, camera 25.00 MHz`. Check that the commit named there is the one these bitstreams were built from, or that no FPGA source changed in between.

## Tools

| Tool | Version |
|---|---|
| yosys | Yosys 0.33+6 (git sha1 31ee566ec, x86_64-w64-mingw32-g++ 9.2.1 -Os) |
| nextpnr-ecp5 | nextpnr-ecp5" -- Next Generation Place and Route (Version nextpnr-0.6-118-g0eb9a9ad) |
| ecppack | Project Trellis ecppack Version 1.4-64-g36c615d |
| iverilog | Icarus Verilog version 13.0 (devel) (s20221226-321-gd22bb3d25) |
| python | 3.11.7 |

## Files

`intermediates.zip` holds the Yosys netlist (.json), the nextpnr result (.config) and the Yosys log; their checksums below are of the files inside the zip.

| File | Bytes | SHA-256 |
|---|---|---|
| `full87/fcl_full_87.bit` | 473506 | `9cba577d0ea389716c65925bc07350e452b149a061a4c02472a4dab1da12d86a` |
| `full87/nextpnr.log` | 84405 | `4384af3a78653a3ff667a78ac9e638be9d510484547bfddd5e9a936380b424f5` |
| `full87/build_summary.txt` | 600 | `9270c9c57171867efba5cf36f9c90659dd5ff70bdcb3ea6a01afc1e096c8ad34` |
| `full87/fcl_full.json` | 15137434 | `51a58852019275069676ce4cb55e94acb80dbec61ae6c86eaa6fde8f67c9b674` |
| `full87/fcl_full.config` | 4539604 | `092eb04ecf9974c2c486b96b0eb53afc47a37f68e2536b7f0047cce9942ed457` |
| `full/fcl_full.bit` | 471821 | `6d303632791ec394d5e366d34293726eb091d77a21570415c934dc05863fada3` |
| `full/fcl_top.lpf` | 11802 | `10992c4cc77cf57c9c054e6190b81e532e92ba2bd0e683c41a5422dfc3602094` |
| `full/main.v` | 125030 | `2463a1a933aa4f55d4225ba18411eb135e655ad6d678b360299a45f2ee98dfd3` |
| `full/fcl_cam.v` | 3080 | `4851a4d02128caad0086373edf6325697fc74d635439b5090018696dea04a8fe` |
| `full/nextpnr.log` | 92710 | `db84765932ca195167702d8b161d4aa8202dc81be031ebf17526e02bf20bdbcd` |
| `full/build_summary.txt` | 599 | `76bc873ec0aa0f40d3ede1154b4545a037af895929ca3f447c1c7d2cc583d32f` |
| `full/fcl_full.json` | 15108662 | `214d3a54df2b4a626615cf2ed3eae0995208d4b4758cb3ce6c0f1d8488e09021` |
| `full/fcl_full.config` | 4517665 | `92d5bd5325b6629ad595edba85302051ceb0783be9e182ec61c259fecc082b01` |
| `full/yosys.log` | 1527322 | `06dc181ece367fcba4fda6f751c0d16fb622dc3252de7aa54afd2caf347fa6d0` |
| `bridge/fcl_bridge.bit` | 324510 | `489945b1fe11aaeebf542e20a5f1d4051395693981aa1f4d2785828683fdf75f` |
| `bridge/fcl_bridge_top.lpf` | 2745 | `583b6d25d4d0bb5cfabe8622aab4d0f0aaa113bb0e6557727431a5b55d83af64` |
| `bridge/nextpnr.log` | 26918 | `4e46ca210524da1a5a187219af792096201c1049e3bab3f8cab0feea9a060808` |
| `bridge/fcl_bridge.json` | 5176506 | `46fee2435cd610c092a02e329a6c0ad7a0d242e8a9bd544be4bf4c952fd8ffd4` |
| `bridge/fcl_bridge.config` | 1241380 | `42842203ae53f41b353c3d26ffe916206c9b7fcd114102ba18b94eeee55768d2` |
| `bridge/yosys.log` | 773615 | `f07b5cc61e1ae1ba881945e8e64249400dfe4494093936ac4abb2ef3d81a82e4` |
| `camera/main.bit` | 367922 | `670c02538b94f276755e1250a462e43830f50f0109c07a5dfe5c123ec3d4a7f7` |
| `camera/main.lpf` | 9806 | `5f13dfae7fc105284d2d3e25cb5d9586c5827c8dea76dd732956789483e166da` |
| `camera/main.v` | 125030 | `2463a1a933aa4f55d4225ba18411eb135e655ad6d678b360299a45f2ee98dfd3` |
| `camera/nextpnr.log` | 61839 | `3f26ba2f63630c971f58a0ed357c47d98be65e31307f9cf9972d7b1746fdcf01` |
| `camera/build_summary.txt` | 406 | `41c7485f4b333acae072125e2cd7549d95d8f0b1ce663d21a1370ffcfebb9935` |
| `camera/main.json` | 6235205 | `fde39e91d73e1752b79b34d00db89ca7a1146c849a8948616235596042ad3b40` |
| `camera/main.config` | 1628540 | `00b615d3b64ae1e71f15e03f225d78997f8ad718df74482a6272c3de8452be80` |
| `camera/yosys.log` | 530813 | `49030273f761c28e772a6d67b9f68343b8d6024806501c54febb1e4de4bbf522` |

## Tests at build time

Full output in `test_results.txt`.

| Test | Exit code | Last line |
|---|---|---|
| `firmware/sim/test_usb.py` | 0 | ALL CHECKS PASSED |
| `firmware/sim/test_filter.py` | 0 | ALL CHECKS PASSED |
| `firmware/sim/test_magcal.py` | 0 | ALL CHECKS PASSED |
| `firmware/sim/test_app.py` | 0 | ALL CHECKS PASSED |
| `firmware/sim/test_web.py` | 0 | ALL CHECKS PASSED |
| `firmware/sim/test_calibrate.py` | 0 | ALL CHECKS PASSED |
| `firmware/sim/test_tools.py` | 0 | ALL CHECKS PASSED |
| `firmware/sim/test_lessons.py` | 0 | ALL CHECKS PASSED |
| `firmware/sim/test_mpy.py` | 0 | SKIPPED: no micropython program (set MICROPYTHON=/path/to/micropython); nothing was tested |
| `fpga/bridge/test_bridge.py` | 0 | ALL CHECKS PASSED |
| `fpga/osd/test_osd.py` | 0 | ALL FRAMES IDENTICAL |
| `fpga/check_pins.py` | 0 | ALL PINS ON THEIR NETS |
