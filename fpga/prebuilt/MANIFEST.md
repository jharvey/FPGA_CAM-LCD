# Stored build outputs

Written by `python fpga/make_prebuilt.py` on 2026-11-29. Check your own build against these with `python fpga/make_prebuilt.py --check`.

Built from commit `ca1b1e7301921f5c14d8c795a4d17459a0121a86`.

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
| full | `$glbnet$cam.m.w25` | 102.12 MHz possible, PASS at 100.00 MHz (SDRAM clock of the camera design) |
| full | `$glbnet$cmos_xclk$TRELLIS_IO_OUT` | 56.53 MHz possible, PASS at 25.00 MHz (25 MHz board clock: bridge, overlay text memory, camera set-up) |
| full | `$glbnet$pix_clk_out$TRELLIS_IO_OUT` | 32.45 MHz possible, PASS at 17.86 MHz (LCD pixel clock, 25 MHz x 5 / 7) |
| full87 | `$glbnet$cam.m.w25` | 91.28 MHz possible, PASS at 87.50 MHz (SDRAM clock of the camera design) |
| full87 | `$glbnet$cmos_xclk$TRELLIS_IO_OUT` | 56.45 MHz possible, PASS at 25.00 MHz (25 MHz board clock: bridge, overlay text memory, camera set-up) |
| full87 | `$glbnet$pix_clk_out$TRELLIS_IO_OUT` | 30.09 MHz possible, PASS at 17.86 MHz (LCD pixel clock, 25 MHz x 5 / 7) |
| camera | `$glbnet$v40f83b$TRELLIS_IO_IN` | 56.52 MHz possible, PASS at 25.00 MHz |
| camera | `$glbnet$v79e9a8$TRELLIS_IO_OUT` | 80.75 MHz possible, PASS at 17.86 MHz |
| camera | `$glbnet$w25` | 115.87 MHz possible, PASS at 100.00 MHz |

All clocks pass by this estimate; the memory clock (100 MHz) has the smallest margin. Builds before 2026-11-27 did not tell nextpnr the clock frequencies, so it checked every clock against 12 MHz; with the frequencies given, the camera design's memory clock failed at 142.9 MHz, and the project was changed (`fpga/IO_REMAP.md`, section Clocks).

## Whole-design simulation

`python fpga/full/test_full.py` takes about an hour and is run by hand, not by this script. Its last stored output is `test_full.txt`: first line `python fpga/full/test_full.py, run 2026-11-29 on VM 105 on the FPGA sources of commit ca1b1e73 (the stored bitstreams were built from those sources)`, last line `ALL CHECKS PASSED`. Check that the commit named there is the one these bitstreams were built from, or that no FPGA source changed in between.

## Tools

| Tool | Version |
|---|---|
| yosys | Yosys 0.33+103 (git sha1 11ffd7df4, clang 10.0.0-4ubuntu1 -fPIC -Os) |
| nextpnr-ecp5 | nextpnr-ecp5 -- Next Generation Place and Route (Version nextpnr-0.6-118-g0eb9a9ad) |
| ecppack | Project Trellis ecppack Version 1.4-64-g36c615d |
| iverilog | Icarus Verilog version 12.0 (stable) () |
| python | 3.13.5 |

## Files

`intermediates.zip` holds the Yosys netlist (.json), the nextpnr result (.config) and the Yosys log; their checksums below are of the files inside the zip.

| File | Bytes | SHA-256 |
|---|---|---|
| `full87/fcl_full_87.bit` | 552776 | `3b97fabf2846c48ec9e57f77d13f27f7a49ae39f77ccdb4f429254145752d529` |
| `full87/nextpnr.log` | 93840 | `b963ef421f706c026dd3f158e29693ab3c4b5d4c5d4c09a04c31f79be7899084` |
| `full87/build_summary.txt` | 601 | `0b8fe3e3110f95f13296c534d0070f4461486497eb81e59a016681030243d8da` |
| `full87/fcl_full.json` | 18485375 | `67047b7bcba963c95a6c7fbc405368f5398223fc9d86923a752463174a94219b` |
| `full87/fcl_full.config` | 5657787 | `c09de68e313977612e8ad99ace6d9184bdf52433ea2763ad68abe78e34a507bc` |
| `full/fcl_full.bit` | 551407 | `72d50ff5381dbd474378fe71788b69106ac29ef28000aa7d2ab0ab48822ad7ed` |
| `full/fcl_top.lpf` | 11802 | `10992c4cc77cf57c9c054e6190b81e532e92ba2bd0e683c41a5422dfc3602094` |
| `full/main.v` | 125286 | `c28e3b7a2b433f8e5f0770fc7b3abc28b4550ec6b8d85a5d0013e2988828b6dd` |
| `full/fcl_cam.v` | 3080 | `4851a4d02128caad0086373edf6325697fc74d635439b5090018696dea04a8fe` |
| `full/nextpnr.log` | 86999 | `f8c3e8e100a6e98855db955f3334066b7025b217e66c88da792aa7e29e854f70` |
| `full/build_summary.txt` | 600 | `fd2815cc829c4742f6e27b80c3ddfd057327519fdbd58bbfbb5caef6ea43680e` |
| `full/fcl_full.json` | 18113512 | `e75c900ced202eb22d9ab9579d49460be6e76af894dfd59ee454cd519cb81b1e` |
| `full/fcl_full.config` | 5597777 | `284577ddc2c98c408f56bade20df2b3a96771641d424f8b82fd211632a26af72` |
| `full/yosys.log` | 1771129 | `176b257d92d1f215b19380db4ac1d9de15339726866783e872bea54cbe3836d2` |
| `bridge/fcl_bridge.bit` | 328766 | `39e0c361481fb6b5e4d05b4be2717d16ef17ee3b722eb868b2c09b111fda1f35` |
| `bridge/fcl_bridge_top.lpf` | 2687 | `08e6c0cb6a374575ff7e6e83db2e730c6c566edf8ca3e8ed5f82cc183a15501c` |
| `bridge/nextpnr.log` | 23405 | `2dd0c21c1d86f510e6591b9c53e4f2260f4ce8d73aae387b2173bced9c058084` |
| `bridge/fcl_bridge.json` | 5334146 | `d793bbda0754da5e08c5bd792115f7b51b18ddaa2f44bb7d7bbc02290902e17b` |
| `bridge/fcl_bridge.config` | 1281848 | `ffeb7ce311df7557a15f742098710de21cd98f933c085b8bf7315e80b595df1d` |
| `bridge/yosys.log` | 821518 | `5f024ccb8eecfda324a7a7919b26930073553dde7eb20c5138fe39318c0f9462` |
| `camera/main.bit` | 364061 | `af62ae2706e10665c80c473db782aacc8baf800a12137644d61e14889d2c0155` |
| `camera/main.lpf` | 9806 | `5f13dfae7fc105284d2d3e25cb5d9586c5827c8dea76dd732956789483e166da` |
| `camera/main.v` | 125286 | `c28e3b7a2b433f8e5f0770fc7b3abc28b4550ec6b8d85a5d0013e2988828b6dd` |
| `camera/nextpnr.log` | 49184 | `5c60f17685e94309f98230f3133f12c9c3d6894704478eb1c8a64d9e53087dbb` |
| `camera/build_summary.txt` | 406 | `5e50a0a606766b38fb75814d5a2900c1e0841d583d838c6d21babc3666f160a6` |
| `camera/main.json` | 5415459 | `bbf4d5e97225aa2954ea375ecf41bc5c85e3f21be51a6ed32f527d97aef460d7` |
| `camera/main.config` | 1488431 | `93bb15eb3e55199ba6afcd2d2d22012a78f4bc6165e087661d365772f1cff17c` |
| `camera/yosys.log` | 499431 | `a12a2f2fd960cd9286a2109d3ead7de8b683f412356acfa3da55ca60829ceb1a` |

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
| `firmware/sim/test_mpy.py` | 0 | ALL CHECKS PASSED |
| `fpga/bridge/test_bridge.py` | 0 | ALL CHECKS PASSED |
| `fpga/osd/test_osd.py` | 0 | ALL FRAMES IDENTICAL |
| `fpga/check_pins.py` | 0 | ALL PINS ON THEIR NETS |
