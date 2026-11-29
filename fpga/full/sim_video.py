#!/usr/bin/env python3
"""A video of the whole FPGA design at work: a moving horizon (blue sky, brown ground) goes in at the camera's pins,
and every picture the design sends to the round panel's pins comes out of the simulation of fcl_top.v (the same one as
fpga/full/test_full.py), with the overlay drawn by fcl_osd.v: horizon line, reticle, compass tape and text, as the
ESP32 sends them over the bridge.

    python fpga/full/sim_video.py --run 0..3        one part (about 2.5 hours each; run the four at once)
    python fpga/full/sim_video.py --assemble        -> doc/fw/fpga_horizon_sim.mp4 and doc/manual/fpga_horizon_*.png
    python fpga/full/sim_video.py --scene           only the camera pictures, as doc/manual/fpga_horizon_scene.png

The scene: a camera 1.6 m above flat brown fields with a pale track and some stones, a blue sky with clouds; it rolls,
pitches and turns.  Each of the camera's frames (one every 32 ms) is a new position.  The ESP32's part is played by
the script: for every frame it sends the graphics for the same position (fcl_calc.hud_values, as the unit computes
them from its sensors), so the drawn horizon line should lie on the picture's horizon.  Parts 0 to 2 show the camera
picture; in part 3 the view key is pressed first, so it shows the design's edge picture.
Each part starts from power-on (the design's start-up and test pattern take the first 56 ms), then 4 camera frames.
"""
import math
import os
import re
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
import test_full as tf           # noqa: E402
import fcl_calc                  # noqa: E402  (firmware/esp32, on the path through test_full)

RUNS, PER, K, END_MS = 4, 4, 6, 185          # parts, camera frames shown per part, pictures loaded, simulated ms
FRAME_US = 1568 * 510 / 25.0                 # the camera model's frame: 31987 us
EDGE_RUN = 3
PPD = 480 / 40.0                             # pixels per degree (hud_values' 40 degree field across the panel)


def pose(g):
    """camera position for scene number g (0..15): heading, pitch, roll in degrees"""
    t = g / 15.0
    return 20 + 50 * t, 6 * math.sin(2 * math.pi * 0.6 * t + 0.5), 22 * math.sin(2 * math.pi * 0.9 * t)


def scene_of(run, frame):
    """the scene number the camera model shows in its frame `frame` of part `run`"""
    j = min(max(frame, 1), PER + 1)          # frame 0 is before the design takes pictures; frame 5 = the next part's first
    return min(PER * run + j - 1, RUNS * PER - 1)


CLOUDS = [(az, el, w, h) for az0, el0 in ((8, 14), (37, 12.5), (58, 16), (83, 13), (-15, 15)) for az, el, w, h in
          ((az0, el0, 4.5, 1.4), (az0 + 2.5, el0 + 0.9, 3.2, 1.3), (az0 - 2.4, el0 + 0.3, 2.6, 1.0))]
STONES = [(-3.0, 9.0), (2.5, 14.0), (-6.0, 22.0), (7.0, 30.0), (12.0, 18.0), (-1.0, 36.0), (16.0, 40.0), (4.0, 6.5)]


_cache = {}


DRONE_W, DRONE_H = 0.61, 0.18           # a 2 ft quadcopter: arms and rotors 0.61 m across, 0.18 m high


def drone_shape(du, dv):
    """where a level quadcopter seen from the side covers the view; du, dv in drone widths / heights from its middle
    (dv up).  Arms 0.84 wide with a rotor at each end (the whole 1.0 wide), a body, legs and a skid."""
    import numpy as np
    arm = (np.abs(du) < 0.42) & (np.abs(dv) < 0.09)
    rotor = (np.abs(np.abs(du) - 0.36) < 0.14) & (np.abs(dv - 0.22) < 0.06)
    hub_ = (np.abs(np.abs(du) - 0.36) < 0.025) & (dv > 0) & (dv < 0.22)
    body = ((du / 0.17) ** 2 + (dv / 0.3) ** 2 < 1)
    legs = (np.abs(np.abs(du) - 0.12) < 0.02) & (dv < 0) & (dv > -0.5)
    skid = (np.abs(du) < 0.2) & (np.abs(dv + 0.5) < 0.04)
    return arm | rotor | hub_ | body | legs | skid


def render(heading, pitch, roll, ss=2, drones=(), fpx=None):
    """the 640 x 480 picture the camera would see (a pinhole camera, focal length PPD * 180 / pi pixels, so that its
    horizon falls where hud_values draws the line; fpx gives another focal length), as an RGB uint8 array (ss x ss
    samples per pixel).  drones: (bearing, elevation, metres[, RGB]), dark grey without a colour"""
    import numpy as np
    key = (heading, pitch, roll, ss, tuple(drones), fpx)
    if key in _cache:
        return _cache[key]
    n = np.arange(640 * ss) / float(ss) + 0.5 / ss - 0.5
    m = np.arange(480 * ss) / float(ss) + 0.5 / ss - 0.5
    dx, dy = np.meshgrid(n - 320, m - 240)
    f = fpx or PPD * 180 / math.pi
    r, p, h = math.radians(roll), math.radians(pitch), math.radians(heading)
    x, y, z = dx, -dy, np.full(dx.shape, f)                        # camera: x right, y up, z along the lens
    x, y = math.cos(r) * x + math.sin(r) * y, -math.sin(r) * x + math.cos(r) * y          # roll: right side down
    y, z = math.cos(p) * y + math.sin(p) * z, -math.sin(p) * y + math.cos(p) * z          # pitch: lens up
    x, z = math.cos(h) * x + math.sin(h) * z, -math.sin(h) * x + math.cos(h) * z          # heading
    norm = np.sqrt(x * x + y * y + z * z)
    el = np.degrees(np.arcsin(y / norm))
    az = np.degrees(np.arctan2(x, z))
    img = np.zeros(dx.shape + (3,))
    # sky: pale at the horizon, deep blue from 10 degrees up; clouds
    t = np.clip(el / 10.0, 0, 1) ** 0.6
    for k, (lo, hi) in enumerate(((210, 45), (228, 105), (252, 212))):
        img[..., k] = lo + (hi - lo) * t
    cloud = np.zeros(dx.shape, bool)
    shade = np.zeros(dx.shape)
    for caz, cel, w, hh in CLOUDS:
        q = ((az - caz) / w) ** 2 + ((el - cel) / hh) ** 2
        inside = q < 1
        cloud |= inside
        shade = np.where(inside, np.maximum(shade, 1 - 0.12 * np.clip((cel - el) / hh, 0, 1)), shade)
    for k, full in enumerate((250, 250, 252)):
        img[..., k] = np.where(cloud & (el > 0), full * shade, img[..., k])
    # drones: dark grey, level, seen from the side: arms with a rotor at each end, a body, legs
    for dr in drones:
        bear, elev, dist = dr[:3]
        w, hh = math.degrees(DRONE_W / dist), math.degrees(DRONE_H / dist)
        du = ((az - bear + 180) % 360 - 180) * math.cos(math.radians(elev)) / w        # in drone widths
        dv = (el - elev) / hh                                                           # in drone heights, up +
        m = drone_shape(du, dv) & (el > 0)
        img[m] = dr[3] if len(dr) > 3 else (38, 38, 44)
    # ground: fields seen from 1.6 m, a track, stones; hazy towards the horizon
    g = y < 0
    tt = 1.6 / np.maximum(-y, 1e-6)
    xw, zw = tt * x, tt * z
    zd = np.sqrt(xw * xw + zw * zw)
    field = ((np.floor(xw / 18.0) + np.floor(zw / 14.0)) % 2).astype(float)
    furrow = 0.5 + 0.5 * np.sin(zw * 2 * math.pi / 1.3)
    col = np.stack([70 + 25 * field + 6 * furrow, 45 + 17 * field + 4 * furrow, 22 + 8 * field + 2 * furrow], -1)
    tb = math.radians(40)
    track = np.abs(xw * math.cos(tb) - zw * math.sin(tb) - 5.0) < 1.2
    stone = np.zeros(dx.shape, bool)
    for sx, sz in STONES:
        stone |= (xw - sx) ** 2 + (zw - sz) ** 2 < 0.5 ** 2
    col = np.where((track | stone)[..., None], np.array([230.0, 215, 180]), col)
    haze = np.clip((zd - 60) / 400.0, 0, 1)[..., None]
    col = col * (1 - haze) + np.array([80.0, 55, 30]) * haze
    img = np.where(g[..., None], col, img)
    img = img.reshape(480, ss, 640, ss, 3).mean(axis=(1, 3))
    _cache[key] = np.clip(img + 0.5, 0, 255).astype(np.uint8)
    return _cache[key]


def rgb565(img):
    import numpy as np
    i = img.astype(np.uint32)
    return ((i[..., 0] >> 3) << 11) | ((i[..., 1] >> 2) << 5) | (i[..., 2] >> 3)


def hud(g):
    h, p, r = pose(g)
    ok, a, b, c, tape = fcl_calc.hud_values(h, p, r)
    return (7 if ok else 5, a, b, c, tape)


def texts(g):
    h, p, r = pose(g)
    return {1: ("%03d" % round(h % 360)).center(30), 12: ("ROLL %+03d  PITCH %+03d" % (round(r), round(p))).center(30)}


def stimulus(run):
    f = tf.fcl_hub.frame
    bm = tf.bm
    ev = [(300, f(bm.PING, b""))]
    t = 1500
    for frame in range(K):
        at = t if frame == 0 else int(frame * FRAME_US + 26000)     # graphics for frame n while the camera sends it
        g = scene_of(run, frame)
        for row, s in sorted(texts(g).items()):
            ev.append((at, f(bm.OSD_TEXT, struct.pack("<H", row * 30) + s.encode())))
            at += 500
        ev.append((at, f(bm.OSD_HUD, struct.pack("<BhhhB", *hud(g)))))
    if run == EDGE_RUN:
        ev.append((44000, f(bm.OUT, bytes((0x10, 0x10)))))           # the view key: edge picture
        ev.append((48000, f(bm.OUT, bytes((0x10, 0x00)))))
    lines, now = [], 0
    end_us = END_MS * 1000
    for t, what in sorted((e for e in ev if e[0] < end_us), key=lambda e: e[0]):
        lines.append("D %x" % (t - now))
        now = t
        lines += ["B %02x" % b for b in what]
        now += int(len(what) * 10e6 / 921600) + 1
    lines += ["D %x" % (end_us - now), "E 0"]
    return lines


def part_dir(run):
    return os.path.join(HERE, "sim_video", "part%d" % run)


def run_part(run, ms=None):
    global END_MS
    if ms:
        END_MS = ms
    build = part_dir(run)
    tf.prepare(build)
    for n in os.listdir(build):
        if n.startswith("tb_"):
            os.remove(os.path.join(build, n))
    with open(os.path.join(build, "tb_scene.hex"), "w", newline="\n") as fh:
        for frame in range(K):
            fh.write("\n".join("%04x" % w for w in rgb565(render(*pose(scene_of(run, frame)))).ravel()) + "\n")
    open(os.path.join(build, "tb_stim.txt"), "w", newline="\n").write("\n".join(stimulus(run)) + "\n")
    tf.compile_tb(build)
    t0 = time.time()
    out = subprocess.run([tf.tool("vvp"), "-n", "tb_full.vvp", "+scene=%d" % K], cwd=build, env=tf.env(), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT).stdout.decode(errors="replace").replace("\r\n", "\n")
    open(os.path.join(build, "tb_stdout.txt"), "w", newline="\n").write(out)
    os.remove(os.path.join(build, "tb_scene.hex"))
    print("part %d: simulated %d ms in %.0f s, %d pictures" % (run, END_MS, time.time() - t0, out.count("FRAME ")))
    return 0 if "CLOCKS us" in out else 1


# ------------------------------------------------------------------------------------------------ the video

def font(size, bold=False):
    import matplotlib
    from PIL import ImageFont
    d = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
    return ImageFont.truetype(os.path.join(d, "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"), size)


def panel_image(px):
    """480 x 480 panel picture (18-bit values) -> PIL image, round mask, undefined pins dark red"""
    import numpy as np
    from PIL import Image
    a = np.zeros((480 * 480, 3), np.uint8)
    for i, p in enumerate(px):
        a[i] = (80, 0, 0) if p is None else (p[0] << 2 | p[0] >> 4, p[1] << 2 | p[1] >> 4, p[2] << 2 | p[2] >> 4)
    a = a.reshape(480, 480, 3)
    yy, xx = np.mgrid[0:480, 0:480]
    a[(xx - 239.5) ** 2 + (yy - 239.5) ** 2 > 240 ** 2] = (24, 24, 28)
    return Image.fromarray(a)


def read_part(run):
    build = part_dir(run)
    out = open(os.path.join(build, "tb_stdout.txt")).read()
    frames = [dict(zip(("n", "pixels", "lines", "hsync", "at", "period"), [int(x) for x in g])) for g in
              re.findall(r"FRAME (\d+) pixels (\d+) lines (\d+) hsync (\d+) at_us (\d+) period_us (\d+)", out)]
    cams = {int(a): int(b) for a, b in re.findall(r"CAMFRAME (\d+) at_us (\d+)", out)}
    pins = {}
    p = os.path.join(build, "tb_campins.txt")
    if os.path.exists(p):
        for line in open(p):
            fr, x, href, vs, db = line.split()
            pins.setdefault(int(fr), []).append((int(x), int(href), int(vs), int(db, 16)))
    return frames, cams, pins


def best_scene(px, run):
    """which camera frame of this part the picture shows: compared with each scene on 4000 pixels away from the
    overlay -> (frame, share of those pixels exactly equal)"""
    import numpy as np
    cand = []
    pts = [(x, y) for y in range(70, 380, 5) for x in range(60, 420, 7) if not (150 <= x <= 330 and 150 <= y <= 330)]
    for frame in range(K):
        sc = rgb565(render(*pose(scene_of(run, frame))))
        hit = sum(px[y * 480 + x] == tf.cam_rgb6(int(sc[y, x + 80])) for x, y in pts)
        cand.append((hit / float(len(pts)), frame))
    share, frame = max(cand)
    return frame, share


def differ(px, g):
    """pixels of a panel picture that differ from scene g cropped, in 6 bits, with g's text and graphics on top"""
    sc = rgb565(render(*pose(g)))
    grid = [" " * 30] * 15
    for row, s in texts(g).items():
        grid[row] = s
    return sum(px[y * 480 + x] != tf.fcl_osd.overlay_pixel(x, y, tf.cam_rgb6(int(sc[y, x + 80])), grid, (0, 0, 0, 0), hud(g), white=63)
               for y in range(480) for x in range(480))


_rows = {}


def expected_rows(g, o):
    """the 480 rows of camera scene g with the text and graphics sent for scene o, as 6-bit pixels"""
    if (g, o) not in _rows:
        sc = rgb565(render(*pose(g)))
        grid = [" " * 30] * 15
        for row, t in texts(o).items():
            grid[row] = t
        h = hud(o)
        _rows[(g, o)] = [[tf.fcl_osd.overlay_pixel(x, y, tf.cam_rgb6(int(sc[y, x + 80])), grid, (0, 0, 0, 0), h, white=63)
                          for x in range(480)] for y in range(480)]
    return _rows[(g, o)]


def rows_check(px, run, frame):
    """Explain a camera picture row by row: each row must equal a row of camera frame frame-1, frame or frame+1 with
    the overlay sent for one of them.  A row that several frames explain (plain sky looks the same in neighbouring
    frames) counts for the picture's main frame.  -> (rows explained by no combination, {scene: rows}, {overlay: rows},
    first row of the last frame when the picture is split between frames, else None)"""
    cands = sorted(set(scene_of(run, j) for j in (frame - 1, frame, frame + 1) if 0 <= j < K))
    sets = []
    for y in range(480):
        row = px[y * 480:(y + 1) * 480]
        sets.append(set((g, o) for g in cands for o in cands if expected_rows(g, o)[y] == row))
    count = {}
    for st in sets:
        for g in set(g for g, o in st):
            count[g] = count.get(g, 0) + 1
    main = max(count, key=lambda g: count[g]) if count else None
    bad, by_scene, by_ov = 0, {}, {}
    for st in sets:
        if not st:
            bad += 1
            continue
        gs = set(g for g, o in st)
        g = main if main in gs else min(gs)
        os_ = set(o for g_, o in st if g_ == g)
        o = max(os_)
        by_scene[g] = by_scene.get(g, 0) + 1
        by_ov[o] = by_ov.get(o, 0) + 1
    return bad, by_scene, by_ov


def waveform(draw, box, samples, f_small):
    """the camera pins of one line end: PCLK, VSYNC, HREF, D[7:0]"""
    x0, y0, x1, y1 = box
    rows = (("PCLK", None), ("VSYNC", 2), ("HREF", 1), ("D[7:0]", 3))
    dx = (x1 - x0 - 90) / float(len(samples))
    h = (y1 - y0) / 4.0
    for k, (name, idx) in enumerate(rows):
        yt, yb = y0 + k * h + 6, y0 + (k + 1) * h - 6
        draw.text((x0, (yt + yb) / 2 - 8), name, font=f_small, fill=(200, 200, 210))
        xs = x0 + 90
        last = None
        for i, s in enumerate(samples):
            xa, xb = xs + i * dx, xs + (i + 1) * dx
            if idx is None:                    # the clock: high for the first half of each sample
                draw.line([(xa, yb), (xa, yt), ((xa + xb) / 2, yt), ((xa + xb) / 2, yb), (xb, yb)], fill=(120, 200, 120), width=2)
            elif idx == 3:
                draw.line([(xa, yt), (xb, yt)], fill=(230, 190, 90), width=2)
                draw.line([(xa, yb), (xb, yb)], fill=(230, 190, 90), width=2)
                if last != s[3]:
                    draw.line([(xa, yt), (xa, yb)], fill=(230, 190, 90), width=2)
                    if dx >= 14:
                        draw.text((xa + 2, yt + 1), "%02X" % s[3], font=f_small, fill=(240, 240, 240))
                last = s[3]
            else:
                yv = yt if s[idx] else yb
                draw.line([(xa, yv), (xb, yv)], fill=(120, 170, 240), width=2)
                if i and samples[i - 1][idx] != s[idx]:
                    draw.line([(xa, yt), (xa, yb)], fill=(120, 170, 240), width=2)


def assemble(out_path=None):
    import numpy as np
    from PIL import Image, ImageDraw
    out_path = out_path or os.path.join(ROOT, "doc", "fw", "fpga_horizon_sim.mp4")
    W, H, FPS = 1280, 720, 25
    fb, fm, fs = font(30, True), font(20), font(15)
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
        y = 200
        for i, s in enumerate(lines):
            d.text((W // 2, y), s, font=fb if i == 0 else fm, fill=(240, 240, 245) if i == 0 else (190, 195, 210), anchor="mm")
            y += 70 if i == 0 else 38
        emit(im, seconds)

    card(["The FPGA design, simulated", "A camera model sends a moving horizon (blue sky, brown ground) to the camera pins.",
          "Icarus Verilog runs the whole design: camera interface, SDRAM, edge filter, overlay, ESP32 bridge.",
          "On the right: every pixel the design puts on the round panel's pins.",
          "Not a hardware recording: models without delays, shown about 20 times slower than real time."], 6)
    stills = {}
    total = 0
    exact = []
    for run in range(RUNS):
        if not os.path.exists(os.path.join(part_dir(run), "tb_stdout.txt")):
            print("part %d has not been run" % run)
            continue
        frames, cams, pins = read_part(run)
        for fr in frames:
            path = os.path.join(part_dir(run), "tb_lcd_%d.txt" % fr["n"])
            if not os.path.exists(path):
                continue
            px = tf.read_frame(path)
            if len(px) != 230400:
                continue
            start_ms = (fr["at"] - fr["period"]) / 1000.0 if fr["n"] else fr["at"] / 1000.0
            edges = run == EDGE_RUN and all(p in ((0, 0, 0), (63, 63, 63)) for p in px[480 * 200 + 40: 480 * 200 + 440])
            if fr["n"] <= 2 and run != 0:
                continue                                       # the start-up (test pattern, memory being filled), shown once
            if fr["n"] <= 1:
                frame, share, what = 0, 0.0, "start-up: the design's own test pattern" if fr["n"] == 1 else "start-up"
            elif edges:
                frame = max([k for k, t in cams.items() if t + FRAME_US <= fr["at"] - fr["period"]] or [1])   # last one complete
                share, what = 0.0, "edge picture (view key pressed by the ESP32)"
            else:
                frame, share = best_scene(px, run)
                bad, by_scene, by_ov = rows_check(px, run, frame)
                exact.append(bad == 0)
                fr_txt = " and ".join("%d rows of camera frame %d" % (n, g_ + 1) for g_, n in sorted(by_scene.items()))
                ov_txt = " and ".join("frame %d" % (g_ + 1) for g_ in sorted(by_ov))
                if bad >= 200:
                    what = "the first camera frame is still being written into the memory (%d rows not there yet)" % bad
                elif bad:
                    what = "camera picture: %d of 480 rows match no camera frame (written while being read)" % bad
                elif len(by_scene) == 1:
                    what = "camera picture: every pixel as expected (camera frame %d with the overlay on top)" % (min(by_scene) + 1)
                else:
                    what = ("every pixel as expected, but split: the camera was writing its next frame into the memory while the "
                            "panel read it (one picture buffer): %s" % fr_txt)
                print("part %d picture %d: %s" % (run, fr["n"], what))
            g = scene_of(run, frame)
            im = Image.new("RGB", (W, H), (18, 20, 26))
            d = ImageDraw.Draw(im)
            d.text((24, 16), "What the camera sees  (640 x 480, model)", font=fm, fill=(230, 230, 235))
            d.text((760, 16), "What the FPGA sends to the panel  (480 x 480)", font=fm, fill=(230, 230, 235))
            sc = Image.fromarray(render(*pose(g))).resize((640, 480))
            sc = sc.resize((560, 420), Image.LANCZOS)
            im.paste(sc, (24, 52))
            d.rectangle([24 + 70, 52, 24 + 490, 52 + 419], outline=(250, 230, 120), width=2)
            d.text((24 + 76, 56), "panel's crop", font=fs, fill=(250, 230, 120))
            im.paste(panel_image(px), (760, 52))
            h_, p_, r_ = pose(g)
            d.text((24, 482), "camera frame %d: heading %.0f, pitch %+.1f, roll %+.1f degrees" % (g + 1, h_, p_, r_), font=fm,
                   fill=(200, 205, 220))
            d.text((24, 510), "ESP32 sends the overlay for the same position: horizon line, reticle, tape, text", font=fs,
                   fill=(160, 165, 180))
            d.text((760, 540), "panel picture %d of part %d, %.1f to %.1f ms after power-on" % (fr["n"], run + 1, start_ms, fr["at"] / 1000.0),
                   font=fs, fill=(200, 205, 220))
            import textwrap
            for k, line in enumerate(textwrap.wrap(what, 54)):
                d.text((760, 562 + 21 * k), line, font=fs, fill=(200, 205, 220))
            smp = pins.get(frame) or pins.get(max(pins) if pins else -1)
            if smp:
                smp = [q for q in smp if 1266 <= q[0] < 1290]
                d.text((24, 560), "camera pins at the end of line 260 (one column per PCLK): data bytes, then HREF goes low",
                       font=fs, fill=(160, 165, 180))
                waveform(d, (24, 586, 740, 706), smp, fs)
            emit(im, 0.6)
            total += 1
            if run == 1 and "c" not in stills and what.startswith("camera picture: every"):
                stills["c"] = im
            if edges:
                stills["e"] = im
    card(["What this shows", "The camera interface, SDRAM frame buffer and panel timing carry a moving picture exactly,",
          "but with one picture buffer: when the camera writes a frame while the panel reads, the picture splits (a tear).",
          "The overlay's horizon line, computed on the ESP32 from the same angles, lies on the picture's horizon.",
          "The edge filter finds the horizon, the track and the clouds.",
          "Made by fpga/full/sim_video.py (4 parts of 185 ms, about 3 hours each)."], 6)
    ff.stdin.close()
    ff.wait()
    man = os.path.join(ROOT, "doc", "manual")
    for k, name in (("c", "fpga_horizon_camera.png"), ("e", "fpga_horizon_edges.png")):
        if k in stills:
            stills[k].save(os.path.join(man, name))
    print("%d panel pictures -> %s; camera pictures exact: %d of %d" % (total, out_path, sum(exact), len(exact)))
    return 0


def scene_sheet():
    from PIL import Image
    im = Image.new("RGB", (4 * 320, 4 * 240))
    for g in range(16):
        im.paste(Image.fromarray(render(*pose(g))).resize((320, 240), Image.LANCZOS), ((g % 4) * 320, (g // 4) * 240))
    p = os.path.join(ROOT, "doc", "manual", "fpga_horizon_scene.png")
    im.save(p)
    print(p)


if __name__ == "__main__":
    if "--run" in sys.argv:
        ms = int(sys.argv[sys.argv.index("--ms") + 1]) if "--ms" in sys.argv else None
        sys.exit(run_part(int(sys.argv[sys.argv.index("--run") + 1]), ms))
    if "--assemble" in sys.argv:
        sys.exit(assemble())
    if "--scene" in sys.argv:
        sys.exit(scene_sheet())
    print(__doc__)
