# Stored build outputs

Written by `python fpga/make_prebuilt.py` on 2026-11-29. Check your own build against these with `python fpga/make_prebuilt.py --check`.

Built from commit `220e4f2100309e2cf9b17fa7b10bdc87f7532b9e`.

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
| full | `$glbnet$cam.m.w25` | 107.78 MHz possible, PASS at 100.00 MHz (SDRAM clock of the camera design) |
| full | `$glbnet$cmos_xclk$TRELLIS_IO_OUT` | 58.54 MHz possible, PASS at 25.00 MHz (25 MHz board clock: bridge, overlay text memory, camera set-up) |
| full | `$glbnet$pix_clk_out$TRELLIS_IO_OUT` | 30.37 MHz possible, PASS at 17.86 MHz (LCD pixel clock, 25 MHz x 5 / 7) |
| full87 | `$glbnet$cam.m.w25` | 106.51 MHz possible, PASS at 87.50 MHz (SDRAM clock of the camera design) |
| full87 | `$glbnet$cmos_xclk$TRELLIS_IO_OUT` | 58.07 MHz possible, PASS at 25.00 MHz (25 MHz board clock: bridge, overlay text memory, camera set-up) |
| full87 | `$glbnet$pix_clk_out$TRELLIS_IO_OUT` | 30.93 MHz possible, PASS at 17.86 MHz (LCD pixel clock, 25 MHz x 5 / 7) |
| camera | `$glbnet$v40f83b$TRELLIS_IO_IN` | 56.52 MHz possible, PASS at 25.00 MHz |
| camera | `$glbnet$v79e9a8$TRELLIS_IO_OUT` | 80.75 MHz possible, PASS at 17.86 MHz |
| camera | `$glbnet$w25` | 115.87 MHz possible, PASS at 100.00 MHz |

All clocks pass by this estimate; the memory clock (100 MHz) has the smallest margin. Builds before 2026-11-27 did not tell nextpnr the clock frequencies, so it checked every clock against 12 MHz; with the frequencies given, the camera design's memory clock failed at 142.9 MHz, and the project was changed (`fpga/IO_REMAP.md`, section Clocks).

## Whole-design simulation

`python fpga/full/test_full.py` takes about an hour and is run by hand, not by this script. Its last stored output is `test_full.txt`: first line `python fpga/full/test_full.py, run 2026-11-29 on VM 105 on the FPGA sources of commit 220e4f21 (the stored bitstreams were built from those sources)`, last line `ALL CHECKS PASSED`. Check that the commit named there is the one these bitstreams were built from, or that no FPGA source changed in between.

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
| `full87/fcl_full_87.bit` | 491831 | `ccf819d4efe23bbb9248f22bb10404a365839c7d139137fa93c6ddbf85ce78a2` |
| `full87/nextpnr.log` | 100571 | `81417a2013e6513f00945a809c584c871bff86775efd83024cb443de548b5b09` |
| `full87/build_summary.txt` | 600 | `6712301274bd4000534f3351df738a8f2df43c3ec2238a2edf137e1a90e41761` |
| `full87/fcl_full.json` | 16684546 | `00cef868b29195a71319d8d6aff67cfdc84bf58dcb493ff94a6397b6418f9a53` |
| `full87/fcl_full.config` | 4919995 | `db9879fb37d4134ab3f16a3fa13d36a9c502f0a3e6260d87750384f6eea5914f` |
| `full/fcl_full.bit` | 492788 | `a74a540f2eb0e8a3ba8f2047eec267b4cf73e10e3e859ce33eb2f071e8b501d4` |
| `full/fcl_top.lpf` | 11802 | `10992c4cc77cf57c9c054e6190b81e532e92ba2bd0e683c41a5422dfc3602094` |
| `full/main.v` | 125286 | `c28e3b7a2b433f8e5f0770fc7b3abc28b4550ec6b8d85a5d0013e2988828b6dd` |
| `full/fcl_cam.v` | 3080 | `4851a4d02128caad0086373edf6325697fc74d635439b5090018696dea04a8fe` |
| `full/nextpnr.log` | 96971 | `14157b8058dd13f8a090d55734b148a7d6b308b4f530f38d41a74903fb55cc41` |
| `full/build_summary.txt` | 599 | `696dbaf4214202a35d9c1f86eb4d429101da23b59832bd4937cf19a97d0804b5` |
| `full/fcl_full.json` | 16709733 | `e4910942719ad8399f1f44b97a9a13af1965c1e301230616fbee172d753a20cc` |
| `full/fcl_full.config` | 4956094 | `d6de48f44a9992a819f73d62340e50d1379981d4a7b3b2fd838102aded0cbe92` |
| `full/yosys.log` | 1641024 | `e3b8651840b6a419073885f2622b17bef88129625f6c4d751fe92793779cbdf2` |
| `bridge/fcl_bridge.bit` | 328766 | `39e0c361481fb6b5e4d05b4be2717d16ef17ee3b722eb868b2c09b111fda1f35` |
| `bridge/fcl_bridge_top.lpf` | 2687 | `08e6c0cb6a374575ff7e6e83db2e730c6c566edf8ca3e8ed5f82cc183a15501c` |
| `bridge/nextpnr.log` | 23381 | `8f35243c66a6e603cbd6ba51a14362783cd7b27bfc848491f6241765f900a4a4` |
| `bridge/fcl_bridge.json` | 5331602 | `ee536335be9e630b4985ed36bb4155324576e4c8ffda9d0894a58add5570aedc` |
| `bridge/fcl_bridge.config` | 1281848 | `ffeb7ce311df7557a15f742098710de21cd98f933c085b8bf7315e80b595df1d` |
| `bridge/yosys.log` | 819169 | `c1f1e750663b213bb7c2e6cc9013fcf7bab412454df504d1c2b5e7dedee455f4` |
| `camera/main.bit` | 364061 | `af62ae2706e10665c80c473db782aacc8baf800a12137644d61e14889d2c0155` |
| `camera/main.lpf` | 9806 | `5f13dfae7fc105284d2d3e25cb5d9586c5827c8dea76dd732956789483e166da` |
| `camera/main.v` | 125286 | `c28e3b7a2b433f8e5f0770fc7b3abc28b4550ec6b8d85a5d0013e2988828b6dd` |
| `camera/nextpnr.log` | 49184 | `86bcb5e6d012fe7eb253f7d4c39cae907148b0f01ac1774871c70553b11e4da3` |
| `camera/build_summary.txt` | 406 | `5e50a0a606766b38fb75814d5a2900c1e0841d583d838c6d21babc3666f160a6` |
| `camera/main.json` | 5415459 | `bbf4d5e97225aa2954ea375ecf41bc5c85e3f21be51a6ed32f527d97aef460d7` |
| `camera/main.config` | 1488431 | `93bb15eb3e55199ba6afcd2d2d22012a78f4bc6165e087661d365772f1cff17c` |
| `camera/yosys.log` | 499430 | `07a8986dccc2676d4ba09ebcb3e1ae8bbb594c7330b1625e0d2cb0030db7f2b9` |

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
