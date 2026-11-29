#!/usr/bin/env python3
"""Check fcl_blob.v (the small-object finder for drone ranging) against fpga/osd/blob_model.py with Icarus Verilog:
the boxes it keeps and the frames it draws, for camera pictures of drones in the sky and for made-up pictures that
exercise the contrast test (edges, lines, smooth skies, the picture's borders, the threshold), merging, the line,
the margin and the overflow.

    python fpga/osd/test_blob.py          exit code 0 = everything identical
"""
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "firmware", "esp32"))
import blob_model as bm          # noqa: E402
import fcl_calc                  # noqa: E402
from test_osd import tool, env   # noqa: E402

SKY = (25, 37, 56)               # blue sky, 6 bits a colour
DARK = (9, 9, 11)


def sky(col=SKY):
    p = np.zeros((480, 480, 3), dtype=np.int32)
    p[:] = col
    return p


def rect(p, x0, y0, x1, y1, col=DARK):
    p[y0:y1 + 1, x0:x1 + 1] = col


def drone_case():
    sys.path.insert(0, os.path.join(HERE, "..", "full"))
    import sim_video as sv
    h, pt, r = 41.0, 2.5, 8.0
    ft = 0.3048
    img = sv.render(h, pt, r, ss=4, drones=[(36, 5.0, 90 * ft), (44, 3.5, 200 * ft), (48, 6.0, 330 * ft)])
    pic = bm.panel(sv.rgb565(img))[:, 80:560]
    ok, a, b, c, tape = fcl_calc.hud_values(h, pt, r)
    return pic, (3, a, b, c + 4 * 8, 12)


def cases():
    out = [("drones in the sky, the simulation's camera picture", ) + drone_case()]
    p = sky()
    rect(p, 200, 200, 230, 206)                            # a drone
    rect(p, 236, 203, 238, 205)                            # close by: merged into it
    rect(p, 10, 100, 30, 104)                              # left border: L outside, R used twice
    rect(p, 450, 120, 470, 123)                            # right border
    rect(p, 2, 300, 12, 302)                               # partly inside the margin
    rect(p, 150, 5, 170, 9)                                # top rows: U outside, D used twice
    rect(p, 300, 470, 320, 476)                            # the last rows: not looked at
    rect(p, 300, 300, 460, 380, (50, 52, 56))              # a cloud: only its corners' insides differ from all four
    p[400, 0:480] = DARK                                   # a wire: L and R like it
    p[150:470, 100] = DARK                                 # a pole
    out.append(("objects, borders, a cloud, a wire and a pole", p, (3, 0, 0, -1, 12)))
    p = sky()
    for i in range(12):                                    # more objects than places
        rect(p, 20 + 35 * i, 100 + 10 * i, 24 + 35 * i, 102 + 10 * i)
    out.append(("12 objects: 8 kept, overflow", p, (1, 0, 0, -1, 12)))
    p = sky()
    for y in range(0, 480, 9):
        for x in range(0, 480, 13):
            rect(p, x, y, x + 1, y)
    ok, a, b, c, tape = fcl_calc.hud_values(30, -4, 25)
    out.append(("a grid of dots below and above a tilted line", p, (3, a, b, c, 12)))
    yy, xx = np.mgrid[0:480, 0:480]
    p = sky()
    p[..., 2] = 30 + (yy * 33) // 480                      # a smooth sky, lighter towards the bottom and right
    p[..., 1] = 20 + (xx * 30) // 480
    rect(p, 100, 60, 110, 64, (60, 60, 63))                # a bright object
    rect(p, 330, 200, 345, 205, (40, 40, 40))              # a faint one
    out.append(("a smooth sky, a bright and a faint object", p, (3, 0, 0, -1, 10)))
    rng = np.random.default_rng(5)
    noisy = np.clip(sky() + rng.normal(0, 3, (480, 480, 3)).round().astype(np.int32), 0, 63)
    for thr, name in ((6, "a noisy sky at a low threshold: specks, overflow"), (20, "a noisy sky at threshold 20"),
                      (63, "the highest threshold")):
        q = noisy.copy()
        rect(q, 240, 150, 260, 154)
        out.append((name, q, (3, 37, -500, 100, thr)))
    out.append(("detection off", noisy, (0, 0, 0, -1, 12)))
    rnd = np.random.default_rng(9)
    out.append(("random colours everywhere", rnd.integers(0, 64, (480, 480, 3)).astype(np.int32), (3, 0, 0, -1, 30)))
    return out


def model(pic, cfg):
    flags, a, b, c, thr = cfg
    return bm.gather(bm.contrast(pic, thr).tolist(), (flags, a, b, c))


def run(build, pic, cfg):
    words = (pic[..., 0] << 12) | (pic[..., 1] << 6) | pic[..., 2]
    with open(os.path.join(build, "tb_pic.txt"), "w") as fh:
        fh.write("\n".join("%05x" % v for v in words.reshape(-1).tolist()) + "\n")
    flags, a, b, c, thr = cfg
    out = subprocess.check_output([tool("vvp"), "-n", "tb_blob.vvp", "+on=%d" % (flags & 1), "+draw=%d" % (flags >> 1 & 1),
                                   "+a=%d" % (a & 0x7FF), "+b=%d" % (b & 0x7FF), "+c=%d" % (c & 0x7FF), "+thr=%d" % thr],
                                  cwd=build, env=env()).decode(errors="replace")
    v = int(out.split("RESULT")[1].split()[0], 16)
    slots = [(v >> (36 * i) & 511, v >> (36 * i + 9) & 511, v >> (36 * i + 18) & 511, v >> (36 * i + 27) & 511)
             if v >> (288 + i) & 1 else None for i in range(8)]
    boxes = set(tuple(int(t) for t in line.split()) for line in open(os.path.join(build, "tb_box.txt")) if line.strip())
    return slots, bool(v >> 296 & 1), boxes


def main():
    build = os.path.join(HERE, "build", "blob")
    os.makedirs(build, exist_ok=True)
    subprocess.check_call([tool("iverilog"), "-g2005", "-o", os.path.join(build, "tb_blob.vvp"),
                           os.path.join(HERE, "fcl_blob_tb.v"), os.path.join(HERE, "fcl_blob.v"),
                           os.path.join(HERE, "fcl_delay.v")], env=env())
    fail = 0
    for name, pic, cfg in cases():
        slots, over, boxes = run(build, pic, cfg)
        want, want_over = model(pic, cfg)
        want_boxes = set((x, y) for y in range(480) for x in range(480) if bm.box_pixel(x, y, want)) if cfg[0] & 2 else set()
        ok = slots == want and over == want_over and boxes == want_boxes
        fail += not ok
        print("%s  %s: %d boxes%s, %d frame pixels" % ("PASS" if ok else "FAIL", name, len(bm.found(slots)),
                                                       " + overflow" if over else "", len(boxes)))
        if not ok:
            print("   FPGA ", slots, over)
            print("   model", want, want_over)
            print("   frame pixels only in the FPGA's %d, only in the model's %d" % (len(boxes - want_boxes), len(want_boxes - boxes)))
        else:
            for bx in bm.found(slots):
                print("      box x %d..%d  y %d..%d  (%d x %d)" % (bx[0], bx[2], bx[1], bx[3], bx[2] - bx[0] + 1, bx[3] - bx[1] + 1))
    print("ALL PASS" if not fail else "%d FAILED" % fail)
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
