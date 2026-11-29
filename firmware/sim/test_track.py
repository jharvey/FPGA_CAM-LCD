#!/usr/bin/env python3
"""Drone tracking (firmware/esp32/fcl_calc.py: box_direction, DroneTracker) on made-up pictures: drones in the world,
the unit turning, the object finder's boxes with +-1 px of width noise and one-picture false boxes.

    python firmware/sim/test_track.py
"""
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "esp32"))
import fcl_calc     # noqa: E402

fail = 0
FT = 0.3048
HFOV = 28.5                                   # the stock lens, as the lens calibration would set it
F = 480 / math.radians(HFOV)
THR = 8


def check(ok, text):
    global fail
    print("PASS " if ok else "FAIL ", text)
    fail += not ok


def project(h, p, r, bear, elev):
    """world direction -> screen pixel (the simulator's camera, fpga/full/sim_drones.project)"""
    d = [math.cos(math.radians(elev)) * math.sin(math.radians(bear)), math.sin(math.radians(elev)),
         math.cos(math.radians(elev)) * math.cos(math.radians(bear))]
    hr, pr, rr = math.radians(h), math.radians(p), math.radians(r)
    x, y, z = d
    x, z = math.cos(hr) * x - math.sin(hr) * z, math.sin(hr) * x + math.cos(hr) * z
    y, z = math.cos(pr) * y - math.sin(pr) * z, math.sin(pr) * y + math.cos(pr) * z
    x, y = math.cos(rr) * x - math.sin(rr) * y, math.sin(rr) * x + math.cos(rr) * y
    return 240 + F * x / z, 240 - F * y / z


# ---- box_direction undoes the camera
worst = 0.0
for h, p, r in ((37, 2.5, 10), (359, -4, -15), (180, 8, 25), (2, 0, 0)):
    for bear, elev in ((h + 5, 4), (h - 9, 1), (h + 1, 7)):
        cx, cy = project(h, p, r, bear, elev)
        b, e = fcl_calc.box_direction(cx, cy, h, p, r, HFOV)
        worst = max(worst, abs((b - bear + 180) % 360 - 180), abs(e - elev))
check(worst < 0.01, "box_direction: screen pixel back to bearing and elevation, worst error %.4f deg" % worst)


def picture(rng, t, drones, pose, false_box):
    """boxes as the object finder gives them, for drones (bearing, elevation, metres) seen from pose"""
    h, p, r = pose
    boxes = []
    for bear, elev, m in drones:
        cx, cy = project(h, p, r, bear, elev)
        k = math.cos(math.radians(abs(r))) + 0.3 * math.sin(math.radians(abs(r)))   # a level drone, rolled picture
        w = 0.61 * F / m * k + fcl_calc.drone_pad(THR) - 1.0 + rng.choice((0, 1, 2))  # blue sky: pad - 1 px, +-1 px
        w = max(1, int(round(w)))
        hgt = max(1, w // 3)
        x0, y0 = int(round(cx - w / 2.0)), int(round(cy - hgt / 2.0))
        if 4 <= x0 and x0 + w < 476 and 4 <= y0 < 470:
            boxes.append((x0, y0, x0 + w - 1, y0 + hgt - 1))
    if false_box:
        x, y = rng.randint(40, 440), rng.randint(40, 200)
        boxes.append((x, y, x + rng.randint(1, 8), y + rng.randint(0, 2)))
    return (boxes + [None] * 8)[:8]


def run(drones_at, pose_at, seconds=6.0, period_ms=50, false_every=4, seed=1):
    """-> list of (t, shown, truth) per picture"""
    rng = random.Random(seed)
    tr = fcl_calc.DroneTracker()
    out = []
    t = 0
    while t <= seconds * 1000:
        pose = pose_at(t / 1000.0)
        truth = drones_at(t / 1000.0)
        slots = picture(rng, t, truth, pose, false_every and (t // period_ms) % false_every == 1)
        rs = fcl_calc.drone_ranges(slots, pose[2], HFOV, threshold=THR)
        out.append((t, tr.update(rs, pose[0], pose[1], pose[2], t, HFOV), truth))
        t += period_ms
    return out


# ---- one drone coming nearer at 10 m/s from 60 m, the unit panning 20 deg/s with it and rolling, a false box in
# every fourth picture
def drone1(s):
    return [(30 + 3 * s, 4 + 0.3 * s, 60 - 10 * s)]


def pan(s):
    return (28 + 3 * s + 3 * math.sin(2.0 * s), 3 + math.sin(1.3 * s), 12 * math.sin(0.9 * s))


res = run(drone1, pan, seconds=4.0)
shown = [x for x in res if x[1]]
ids = set(d[6] for t, ds, tr in res for d in ds)
check(all(len(ds) <= 1 for t, ds, tr in res) and len(ids) == 1,
      "one drone, a false box in every fourth picture: only the drone is ever shown, always as track %s" % sorted(ids))
first = shown[0][0] if shown else None
check(first is not None and first <= 150, "the drone is shown from the third picture on (%s ms)" % first)
err = [abs(ds[0][4] - tr[0][2]) / tr[0][2] for t, ds, tr in res if ds and t >= 1000]
check(err and max(err) < 0.08, "distance averaged over 2 s: worst %.1f %% out (one picture alone: up to 10 %%)" % (100 * max(err or [1])))
rates = [ds[0][7] for t, ds, tr in res if ds and t >= 1500]
known = [v for v in rates if v is not None]
check(known and len(known) >= 0.8 * len(rates) and all(abs(v - 10) < 2.5 for v in known),
      "closing speed 10 m/s read as %.1f .. %.1f m/s (known in %d of %d pictures after 1.5 s)"
      % (min(known or [0]), max(known or [0]), len(known), len(rates)))
grid = fcl_calc.drone_marks(res[-1][1])
check(len(grid) == 2 and grid[1][2] in ("IN 32", "IN 33", "IN 31") and grid[1][0] == grid[0][0] + 1,
      "the speed under the distance: %s" % [g[2] for g in grid])

# ---- a drone hovering at 150 ft: no speed is given
res = run(lambda s: [(40, 5, 150 * FT)], pan, seconds=4.0, seed=2)
rates = [ds[0][7] for t, ds, tr in res if ds and t >= 1000]
d = [ds[0][4] / FT for t, ds, tr in res if ds and t >= 1000]
check(rates and sum(v is not None for v in rates) <= 0.02 * len(rates),
      "a hovering drone gets no speed (in %d of %d pictures)" % (sum(v is not None for v in rates), len(rates)))
check(d and 135 < min(d) and max(d) < 165, "hovering at 150 ft reads %d .. %d ft" % (min(d or [0]), max(d or [0])))

# ---- two drones 3 degrees apart crossing the picture as the unit turns fast (60 deg/s): they keep their numbers
res = run(lambda s: [(40, 3, 40), (43, 5, 70)], lambda s: (20 + 60 * s, 2, 0), seconds=1.0, false_every=0, seed=3)
seen = {}
for t, ds, tr in res:
    for d in ds:
        k = 0 if d[4] < 55 else 1
        seen.setdefault(k, set()).add(d[6])
check(len(seen) == 2 and all(len(v) == 1 for v in seen.values()),
      "two drones, the unit turning 60 deg/s: each keeps one track number %s" % seen)

# ---- a drone that goes behind something for 0.4 s keeps its track; one gone for 1 s is a new one
def hidden(a, b):
    def f(s):
        return [] if a <= s < b else [(40, 4, 50)]
    return f


still = lambda s: (38, 2, 0)        # noqa: E731
r1 = run(hidden(1.0, 1.4), still, seconds=2.5, false_every=0)
r2 = run(hidden(1.0, 2.0), still, seconds=3.5, false_every=0)
n1 = set(d[6] for t, ds, tr in r1 for d in ds)
n2 = set(d[6] for t, ds, tr in r2 for d in ds)
check(len(n1) == 1 and len(n2) == 2, "hidden for 0.4 s: one track (%d); hidden for 1 s: a new track (%d)" % (len(n1), len(n2)))

print("ALL PASS" if not fail else "%d FAILED" % fail)
sys.exit(1 if fail else 0)
