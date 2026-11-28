#!/usr/bin/env python3
"""Check fcl_blob.v (the small-object finder for drone ranging) against fpga/osd/blob_model.py with Icarus Verilog:
the boxes it keeps and the frames it draws, for edge pictures of drones in the sky and for made-up pictures that
exercise merging, the line, the margin and the overflow.

    python fpga/osd/test_blob.py          exit code 0 = everything identical
"""
import math
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "firmware", "esp32"))
import blob_model as bm          # noqa: E402
import fcl_calc                  # noqa: E402
from test_osd import tool, env   # noqa: E402


def blank():
    return [[False] * 480 for _ in range(480)]


def ring(w, cx, cy, rx, ry):
    for k in range(720):
        t = k * math.pi / 360
        x, y = int(round(cx + rx * math.cos(t))), int(round(cy + ry * math.sin(t)))
        if 0 <= x < 480 and 0 <= y < 480:
            w[y][x] = True


def rect(w, x0, y0, x1, y1):
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            w[y][x] = True


def drone_case():
    sys.path.insert(0, os.path.join(HERE, "..", "full"))
    import sim_video as sv
    h, p, r = 41.0, 2.5, 8.0
    ft = 0.3048
    img = sv.render(h, p, r, ss=4, drones=[(36, 5.0, 90 * ft), (44, 3.5, 200 * ft), (48, 6.0, 330 * ft)])
    e = bm.edges(sv.rgb565(img), 12)[:, 80:560]
    ok, a, b, c, tape = fcl_calc.hud_values(h, p, r)
    return e.tolist(), (3, a, b, c + 4 * 8)


def cases():
    out = [("drones in the sky, edge picture from the edge filter's model", ) + drone_case()]
    w = blank()
    ring(w, 120, 100, 60, 25)                              # a cloud outline: its top starts in two places
    ring(w, 330, 300, 40, 40)
    rect(w, 200, 200, 210, 203)
    rect(w, 2, 50, 20, 52)                                 # partly inside the margin
    rect(w, 400, 470, 420, 479)
    out.append(("outlines that start apart and merge, the margin", w, (3, 0, 0, -1)))
    w = blank()
    for i in range(12):                                    # more objects than places
        rect(w, 20 + 35 * i, 100 + 10 * i, 24 + 35 * i, 102 + 10 * i)
    out.append(("12 objects: 8 kept, overflow", w, (1, 0, 0, -1)))
    w = blank()
    for y in range(0, 480, 9):
        for x in range(0, 480, 13):
            rect(w, x, y, x + 1, y)
    ok, a, b, c, tape = fcl_calc.hud_values(30, -4, 25)
    out.append(("a grid of dots below and above a tilted line", w, (3, a, b, c)))
    rnd = random.Random(5)
    w = blank()
    for _ in range(400):
        x, y = rnd.randrange(480), rnd.randrange(480)
        w[y][x] = True
    out.append(("scattered pixels", w, (3, 37, -500, 100)))
    out.append(("detection off", w, (0, 0, 0, -1)))
    return out


def run(build, white, cfg):
    with open(os.path.join(build, "tb_white.txt"), "w") as fh:
        fh.write("\n".join("1" if v else "0" for row in white for v in row) + "\n")
    flags, a, b, c = cfg
    out = subprocess.check_output([tool("vvp"), "-n", "tb_blob.vvp", "+on=%d" % (flags & 1), "+draw=%d" % (flags >> 1 & 1),
                                   "+a=%d" % (a & 0x7FF), "+b=%d" % (b & 0x7FF), "+c=%d" % (c & 0x7FF)],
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
                           os.path.join(HERE, "fcl_blob_tb.v"), os.path.join(HERE, "fcl_blob.v")], env=env())
    fail = 0
    for name, white, cfg in cases():
        slots, over, boxes = run(build, white, cfg)
        want, want_over = bm.gather(white, cfg)
        want_boxes = set((x, y) for y in range(480) for x in range(480) if bm.box_pixel(x, y, want)) if cfg[0] & 2 else set()
        ok = slots == want and over == want_over and boxes == want_boxes
        fail += not ok
        print("%s  %s: %d boxes%s, %d frame pixels" % ("PASS" if ok else "FAIL", name, len(bm.found(slots)),
                                                       " + overflow" if over else "", len(boxes)))
        if not ok:
            print("   FPGA ", slots, over)
            print("   model", want, want_over)
            print("   frame pixels only in the FPGA's %d, only in the model's %d" % (len(boxes - want_boxes), len(want_boxes - boxes)))
        elif name.startswith("drones"):
            for bx in bm.found(slots):
                print("      box x %d..%d  y %d..%d  (%d x %d)" % (bx[0], bx[2], bx[1], bx[3], bx[2] - bx[0] + 1, bx[3] - bx[1] + 1))
    print("ALL PASS" if not fail else "%d FAILED" % fail)
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
