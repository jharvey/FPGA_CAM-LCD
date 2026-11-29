#!/usr/bin/env python3
"""Drone ranging in the whole FPGA design, simulated: four 2 ft drones in the sky at 80, 160, 320 and 640 ft go in at
the camera's pins; the design's edge filter finds their outlines, fcl_blob.v boxes them, and the ESP32 (played by the
script, with the firmware's own fcl_calc.drone_ranges / drone_marks) reads the boxes over the bridge and writes the
distance under each one, as the DRONES page does.

    python fpga/full/sim_drones.py --run P 0..3     pass P (1 or 2) of one part (about 3 hours; run the four at once)
    python fpga/full/sim_drones.py --assemble       -> doc/fw/fpga_drones_sim.mp4 and doc/manual/fpga_drones.png

Pass 1 asks for the boxes after every picture (bridge command 0x2B) and keeps the answers.  Pass 2 is the same run
with the distances the ESP32 computes from those answers written into the overlay, each right after its answer,
as the unit does it; its own answers must equal pass 1's (the object finder sits before the overlay, so the text
cannot change what it sees).  A test bench cannot answer the bridge while it runs, hence the two passes: together
they show what the unit would show.

The script also does what the DRONES page does on the unit: the edge threshold 9 steps down (48 -> 12), the edge
view, the object finder on above the horizon (fcl_calc.blob_line), the horizon line drawn.
Shared with fpga/full/sim_video.py: the scene (render), the start-up, the parts of 4 camera frames each.
"""
import json
import math
import os
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "osd"))
import sim_video as sv           # noqa: E402
import test_full as tf           # noqa: E402
import fcl_calc                  # noqa: E402
import blob_model                # noqa: E402

RUNS, PER, K, END_MS = sv.RUNS, sv.PER, sv.K, sv.END_MS
FT = 0.3048
DARK, LIGHT = (38, 38, 44), (150, 150, 155)
WORLD = [(37.5, 5.0, 80 * FT, DARK), (40.0, 3.0, 160 * FT, DARK), (42.5, 6.0, 320 * FT, DARK), (45.0, 4.0, 640 * FT, DARK),
         (41.0, 8.0, 100 * FT, LIGHT)]          # bearing, elevation, metres, colour
# the camera: the stock OV7670 lens (45 degrees diagonal, f = 3.5 mm), blurred by the lens and the colour filter,
# with sensor noise of a clear day (doc/DRONE_RANGE.md); the unit is told its angle, as the lens calibration would
LENS_F = 400 / math.tan(math.radians(22.5))      # pixels
HFOV = math.degrees(480 / LENS_F)                # over the panel's 480 columns, as fcl_calc counts it (28.5)
BLUR_LENS, BLUR_CFA, NOISE_PCT = 0.7, 0.5, 0.6
STEPS = 10                                       # threshold presses, as fcl_app.Drones.STEPS: 48 -> 8
T_VIEW_US, T_STEPS_US = 5000, 11500             # not before 2.6 ms: the debouncers start out 'pressed' and settle then
KEY_HOLD_US, KEY_EVERY_US = 3500, 6500           # the camera design ignores a key held under 2.6 ms (2^16 clocks of 25 MHz)
PICTURE_US = 18135                               # one panel picture (FRAME period_us of the earlier runs)
FIRST_END_US = 37892                             # the end of picture 1 (FRAME 1 at_us of the earlier runs)


def pose(g):
    t = g / 15.0
    return 37 + 8 * t, 2.5 + 1.0 * math.sin(2 * math.pi * 0.5 * t), 10 * math.sin(2 * math.pi * 0.8 * t)


_pic = {}


def picture(g):
    """camera frame of scene g: the pinhole picture through the lens, the colour filter and the sensor's noise (the
    noise seeded by g, so that both passes see the same pictures)"""
    import numpy as np
    import drone_study
    if g not in _pic:
        img = sv.render(*pose(g), ss=4, drones=WORLD, fpx=LENS_F).astype(float)
        img = drone_study.gauss_blur(img, BLUR_LENS)
        img = img + np.random.default_rng(1000 + g).normal(0, NOISE_PCT / 100 * 255, img.shape)
        img = drone_study.gauss_blur(img, BLUR_CFA)
        _pic[g] = np.clip(img + 0.5, 0, 255).astype(np.uint8)
    return _pic[g]


def pose_at(run, t_us):
    """what the ESP32 knows at time t: the position of the camera frame it last sent graphics for"""
    j = max(0, int((t_us - 26000) // sv.FRAME_US))
    return pose(sv.scene_of(run, j))


def query_times():
    """a 0x2B query just after every picture ends"""
    out, t = [], FIRST_END_US + 400
    while t < END_MS * 1000 - 1500:
        out.append(int(t))
        t += PICTURE_US
    return out


def page_rows(n_seen, ranges):
    rows = {12: "DRONES  %d SEEN" % n_seen, 13: "%.2fM  EDGE %d  B2 = M" % (fcl_calc.DRONE_M, 48 - 4 * STEPS)}
    grid = [" " * 30] * 15
    for r, s in rows.items():
        c = (30 - len(s)) // 2
        grid[r] = " " * c + s + " " * (30 - c - len(s))
    for r, c, s in fcl_calc.drone_marks(ranges):
        grid[r] = (grid[r][:c] + s + grid[r][c + len(s):])[:30]
    return grid


def stimulus(run, answers=None):
    f = tf.fcl_hub.frame
    bm = tf.bm
    ev = [(300, f(bm.PING, b""))]
    grid = page_rows(0, [])
    for r in (12, 13):
        ev.append((1500 + 500 * (r - 12), f(bm.OSD_TEXT, struct.pack("<H", r * 30) + grid[r].encode())))
    for i in range(STEPS):                                          # the page: threshold down 9 steps, edge view
        ev.append((T_STEPS_US + KEY_EVERY_US * i, f(bm.OUT, bytes((0x40, 0x40)))))
        ev.append((T_STEPS_US + KEY_EVERY_US * i + KEY_HOLD_US, f(bm.OUT, bytes((0x40, 0x00)))))
    ev.append((T_VIEW_US, f(bm.OUT, bytes((0x10, 0x10)))))
    ev.append((T_VIEW_US + KEY_HOLD_US, f(bm.OUT, bytes((0x10, 0x00)))))
    for frame in range(K):                                          # per camera frame: horizon line, object finder
        at = 3000 if frame == 0 else int(frame * sv.FRAME_US + 26000)
        h, p, r = pose(sv.scene_of(run, frame))
        ok, a, b, c, tape = fcl_calc.hud_values(h, p, r, HFOV)
        ev.append((at, f(bm.OSD_HUD, struct.pack("<BhhhB", 2 if ok else 0, a, b, c, 0))))
        ev.append((at + 500, f(bm.BLOB_CFG, struct.pack("<Bhhh", 3, a, b, fcl_calc.blob_line(c)))))
    shown = grid
    for k, t in enumerate(query_times()):
        ev.append((t, f(bm.BLOBS, b"")))
        if answers is not None and k < len(answers):
            slots, over = blob_model.unpack(bytes(answers[k]))
            h, p, r = pose_at(run, t)
            ranges = fcl_calc.drone_ranges(slots, r, HFOV, threshold=48 - 4 * STEPS)
            new = page_rows(len(ranges), ranges)
            at = t + 1200
            for row in range(15):
                if new[row] != shown[row]:
                    ev.append((at, f(bm.OSD_TEXT, struct.pack("<H", row * 30) + new[row].encode())))
                    at += 450
            shown = new
    lines, now = [], 0
    end_us = END_MS * 1000
    for t, what in sorted((e for e in ev if e[0] < end_us - 500), key=lambda e: e[0]):
        t = max(t, now + 20)                                        # never two commands at once
        lines.append("D %x" % (t - now))
        now = t
        lines += ["B %02x" % b for b in what]
        now += int(len(what) * 10e6 / 921600) + 1
    lines += ["D %x" % max(1, end_us - now), "E 0"]
    return lines


def part_dir(p, run):
    return os.path.join(HERE, "sim_video", "drones%d_part%d" % (p, run))


def answers_of(build):
    data = bytes(int(x, 16) for x in open(os.path.join(build, "tb_out.txt")).read().split())
    return [list(pl) for t, pl in tf.fcl_hub.Parser().feed(data) if t == tf.bm.BLOBS]


def run_part(p, run):
    build = part_dir(p, run)
    answers = None
    if p == 2:
        answers = json.load(open(os.path.join(part_dir(1, run), "answers.json")))
    tf.prepare(build)
    for n in os.listdir(build):
        if n.startswith("tb_") or n == "answers.json":
            os.remove(os.path.join(build, n))
    with open(os.path.join(build, "tb_scene.hex"), "w", newline="\n") as fh:
        for frame in range(K):
            fh.write("\n".join("%04x" % w for w in sv.rgb565(picture(sv.scene_of(run, frame))).ravel()) + "\n")
    open(os.path.join(build, "tb_stim.txt"), "w", newline="\n").write("\n".join(stimulus(run, answers)) + "\n")
    tf.compile_tb(build)
    t0 = time.time()
    out = subprocess.run([tf.tool("vvp"), "-n", "tb_full.vvp", "+scene=%d" % K], cwd=build, env=tf.env(), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT).stdout.decode(errors="replace").replace("\r\n", "\n")
    open(os.path.join(build, "tb_stdout.txt"), "w", newline="\n").write(out)
    os.remove(os.path.join(build, "tb_scene.hex"))
    got = answers_of(build)
    json.dump(got, open(os.path.join(build, "answers.json"), "w"))
    same = "" if answers is None else ("; answers %s pass 1's" % ("EQUAL to" if got == answers[:len(got)] else "DIFFER from"))
    print("pass %d part %d: simulated %d ms in %.0f s, %d pictures, %d answers%s" % (p, run, END_MS, time.time() - t0,
                                                                                   out.count("FRAME "), len(got), same))
    return 0 if "CLOCKS us" in out and (answers is None or got == answers[:len(got)]) else 1


# ------------------------------------------------------------------------------------------------ the video

def project(h, p, r, bear, elev):
    """panel pixel of a direction (pinhole camera as sim_video.render)"""
    fpx = LENS_F
    d = [math.cos(math.radians(elev)) * math.sin(math.radians(bear)), math.sin(math.radians(elev)),
         math.cos(math.radians(elev)) * math.cos(math.radians(bear))]
    hr, pr, rr = math.radians(h), math.radians(p), math.radians(r)
    x, y, z = d                                                       # undo heading, pitch, roll (render's order reversed)
    x, z = math.cos(hr) * x - math.sin(hr) * z, math.sin(hr) * x + math.cos(hr) * z
    y, z = math.cos(pr) * y - math.sin(pr) * z, math.sin(pr) * y + math.cos(pr) * z
    x, y = math.cos(rr) * x - math.sin(rr) * y, math.sin(rr) * x + math.cos(rr) * y
    return 240 + fpx * x / z, 240 - fpx * y / z


def assemble(out_path=None):
    import numpy as np
    from PIL import Image, ImageDraw
    out_path = out_path or os.path.join(ROOT, "doc", "fw", "fpga_drones_sim.mp4")
    W, H, FPS = 1280, 720, 25
    fb, fm, fs = sv.font(30, True), sv.font(20), sv.font(15)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", out_path],
                          stdin=subprocess.PIPE)

    def emit(im, seconds):
        b = im.tobytes()
        for _ in range(int(seconds * FPS)):
            ff.stdin.write(b)

    def card(lines, seconds):
        im = Image.new("RGB", (W, H), (18, 20, 26))
        d = ImageDraw.Draw(im)
        y = 190
        for i, s in enumerate(lines):
            d.text((W // 2, y), s, font=fb if i == 0 else fm, fill=(240, 240, 245) if i == 0 else (190, 195, 210), anchor="mm")
            y += 70 if i == 0 else 38
        emit(im, seconds)

    card(["Drone ranging, simulated with a realistic camera",
          "2 ft drones at 80, 160, 320 and 640 ft (dark grey) and 100 ft (light grey) go in at the camera's pins.",
          "Camera: the stock 3.5 mm lens (45 deg diagonal), lens and colour-filter blur, clear-day sensor noise.",
          "The FPGA's edge filter finds their outlines; a new block (fcl_blob.v) boxes small objects above the horizon.",
          "The ESP32 reads the boxes and writes the distance a box's width gives under it.",
          "Every pixel on the right is what the whole FPGA design puts on the panel's pins (Icarus Verilog).",
          "Not a hardware recording: models without delays, shown about 20 times slower than real time."], 7)
    rows_out, still, still_n = [], None, -1
    for run in range(RUNS):
        build = part_dir(2, run)
        if not os.path.exists(os.path.join(build, "tb_stdout.txt")):
            print("pass 2 part %d has not been run" % run)
            continue
        frames, cams, _ = read_part(build)
        answers = json.load(open(os.path.join(build, "answers.json")))
        qt = query_times()
        for fr in frames:
            path = os.path.join(build, "tb_lcd_%d.txt" % fr["n"])
            if fr["n"] < 3 or not os.path.exists(path):
                continue
            px = tf.read_frame(path)
            if len(px) != 230400:
                continue
            start = fr["at"] - fr["period"]
            k = max([i for i, t in enumerate(qt) if t <= fr["at"] + 1000] or [0]) - 1     # the picture before's boxes:
            if not 0 <= k < len(answers):                                              # what this picture frames
                continue
            j = max([c for c, t in cams.items() if t + sv.FRAME_US <= start] or [1])
            g = sv.scene_of(run, j)
            h, p, r = pose(g)
            slots, over = blob_model.unpack(bytes(answers[k]))
            ranges = fcl_calc.drone_ranges(slots, pose_at(run, qt[k])[2], HFOV, threshold=48 - 4 * STEPS)
            im = Image.new("RGB", (W, H), (18, 20, 26))
            d = ImageDraw.Draw(im)
            d.text((24, 14), "What the camera sees (stock lens, blur, noise; drones enlarged below)", font=fm, fill=(230, 230, 235))
            d.text((760, 14), "What the FPGA sends to the panel (edge view)", font=fm, fill=(230, 230, 235))
            cam = picture(g)
            sc = Image.fromarray(cam).resize((560, 420), Image.LANCZOS)
            im.paste(sc, (24, 46))
            d.rectangle([24 + 70, 46, 24 + 490, 46 + 419], outline=(250, 230, 120), width=1)
            im.paste(sv.panel_image(px), (760, 46))
            y0 = 478
            n_found = 0
            for i, wd in enumerate(WORLD):
                bear, elev, dist = wd[:3]
                ux, uy = project(h, p, r, bear, elev)
                cx, cy = int(round(ux)) + 80, int(round(uy))
                x0 = 24 + i * 113
                if 17 <= cx < 623 and 9 <= cy < 471:
                    crop = Image.fromarray(cam[cy - 9:cy + 9, cx - 17:cx + 17]).resize((105, 56), Image.NEAREST)
                    im.paste(crop, (x0, y0))
                    sx, sy = 24 + cx * 560 / 640.0, 46 + cy * 420 / 480.0
                    d.ellipse([sx - 9, sy - 9, sx + 9, sy + 9], outline=(250, 120, 60), width=2)
                    d.text((sx + 10, sy - 22), str(i + 1), font=fs, fill=(250, 120, 60))
                else:
                    d.rectangle([x0, y0, x0 + 104, y0 + 55], outline=(80, 80, 90))
                d.text((x0 + 2, y0 + 1), str(i + 1), font=fs, fill=(250, 120, 60))
                best = None
                for x0b, y0b, x1b, y1b, m, far in ranges:
                    e = math.hypot((x0b + x1b) / 2.0 - ux, (y0b + y1b) / 2.0 - uy)
                    if e < 15 and (best is None or e < best[0]):
                        best = (e, m, far, x1b - x0b + 1)
                n_found += best is not None
                truth = "%d ft%s" % (round(dist / FT), " light" if wd[3] == LIGHT else "")
                got = ("not found" if best is None else
                       "%s%d ft, %dpx" % (">" if best[2] else "", round(best[1] / FT), best[3]))
                d.text((x0, y0 + 60), "%s" % truth, font=fs, fill=(200, 205, 220))
                d.text((x0, y0 + 80), got, font=fs, fill=(250, 230, 120) if best else (200, 205, 220))
                rows_out.append((run, fr["n"], i, dist / FT, None if best is None else best[1] / FT, None if best is None else best[2]))
            d.text((24, 640), "Real distance: measured from the box the FPGA found (box width in pixels)", font=fs,
                   fill=(160, 165, 180))
            d.text((24, 665), "heading %.0f, pitch %+.1f, roll %+.1f degrees; picture %d of part %d" % (h, p, r, fr["n"], run + 1),
                   font=fs, fill=(160, 165, 180))
            d.text((760, 540), "%d boxes from the FPGA, %d drone-shaped%s" % (len(blob_model.found(slots)), len(ranges),
                   ", overflow" if over else ""), font=fs, fill=(200, 205, 220))
            d.text((760, 562), "yellow frames: fcl_blob.v; distances: ESP32, from the", font=fs, fill=(200, 205, 220))
            d.text((760, 583), "boxes of the picture before (as on the unit)", font=fs, fill=(200, 205, 220))
            emit(im, 0.8)
            if n_found > still_n:                       # the still: the picture with the most drones measured
                still, still_n = im, n_found
    lines = ["What this shows (edge threshold %d)" % (48 - 4 * STEPS)]
    for i, wd in enumerate(WORLD):
        got = [x for x in rows_out if x[2] == i]
        sized = [x[4] for x in got if x[4] is not None and not x[5]]
        far = [x for x in got if x[4] is not None and x[5]]
        what = "%d ft%s: " % (round(wd[2] / FT), " light grey" if wd[3] == LIGHT else "")
        if sized:
            what += "read %d-%d ft in %d of %d pictures" % (min(sized), max(sized), len(sized), len(got))
            if far:
                what += ", 'far' in %d" % len(far)
        elif far:
            what += "seen but too small to size ('far') in %d of %d pictures" % (len(far), len(got))
        else:
            what += "not found"
        lines.append(what)
    lines.append("Made by fpga/full/sim_drones.py (2 passes of 4 parts of 185 ms).")
    card(lines, 8)
    ff.stdin.close()
    ff.wait()
    if still is not None:
        still.save(os.path.join(ROOT, "doc", "manual", "fpga_drones.png"))
    json.dump(rows_out, open(os.path.join(HERE, "sim_video", "drones_results.json"), "w"))
    for i, wd in enumerate(WORLD):
        dist = wd[2]
        got = [x for x in rows_out if x[2] == i]
        seen = [x for x in got if x[4] is not None]
        print("drone %d at %d ft: found in %d of %d pictures%s" % (i + 1, round(dist / FT), len(seen), len(got),
              (", measured %d..%d ft" % (min(x[4] for x in seen), max(x[4] for x in seen))) if seen else ""))
    print("-> %s" % out_path)
    return 0


def read_part(build):
    import re
    out = open(os.path.join(build, "tb_stdout.txt")).read()
    frames = [dict(zip(("n", "pixels", "lines", "hsync", "at", "period"), [int(x) for x in g])) for g in
              re.findall(r"FRAME (\d+) pixels (\d+) lines (\d+) hsync (\d+) at_us (\d+) period_us (\d+)", out)]
    cams = {int(a): int(b) for a, b in re.findall(r"CAMFRAME (\d+) at_us (\d+)", out)}
    return frames, cams, None


if __name__ == "__main__":
    if "--run" in sys.argv:
        i = sys.argv.index("--run")
        sys.exit(run_part(int(sys.argv[i + 1]), int(sys.argv[i + 2])))
    if "--assemble" in sys.argv:
        sys.exit(assemble())
    print(__doc__)
