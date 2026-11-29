#!/usr/bin/env python3
"""How far the unit can range a drone with a real camera: the simulation's pinhole picture made realistic (lens
focal length, lens and colour-filter blur, sensor noise, haze, the drone's colour), then the same chain as the unit:
fcl_blob.v's colour contrast test and box finder (the Python model, identical pixel for pixel) and the ESP32's
fcl_calc.drone_ranges.  Monte Carlo over the drone's position within a pixel and the noise.  With --sobel, the
finder as it was before 2026-11-29 (the white pixels of the camera design's edge filter), for comparison
(-> drone_study_sobel.json; results printed only).

    python fpga/full/drone_study.py            -> doc/DRONE_RANGE.md and doc/manual/drone_range_*.png (a few minutes)
    python fpga/full/drone_study.py --quick    fewer trials
    python fpga/full/drone_study.py --chart    doc/manual/drone_range.png from the stored results

What it does not model: the drone turned (its width seen changes with its heading), motion blur, rolling shutter,
auto exposure hunting, a drone against clouds, trees or ground, the OV7670's own colour processing.
"""
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "fpga", "osd"))
sys.path.insert(0, os.path.join(ROOT, "firmware", "esp32"))
import sim_video as sv           # noqa: E402
import blob_model                # noqa: E402
import fcl_calc                  # noqa: E402

FT = 0.3048
PIXEL_UM = 3.6                   # OV7670 pixel pitch
# lenses: (name, focal length in pixels).  The firmware's CAM_HFOV_DEG = 40 over the panel's 480 columns is
# f = 480 / rad(40) = 687.5 px = 2.5 mm; Arducam's stock OV7670 lens is 45 degrees diagonal (f = 400 / tan 22.5 =
# 966 px = 3.5 mm); 6 mm lenses (about 27 degrees diagonal) are sold for the same modules.
LENSES = [("2.5 mm (the firmware's 40 deg)", 480 / math.radians(40)),
          ("3.5 mm (stock, 45 deg diagonal)", 400 / math.tan(math.radians(22.5))),
          ("6 mm (27 deg diagonal)", 6000 / PIXEL_UM)]
# conditions: (name, lens blur sigma px, colour-filter blur sigma px, noise sigma in % of full scale, visibility km,
#              sky RGB)
CONDITIONS = [("ideal (the earlier simulation)", 0.0, 0.0, 0.0, None, (101, 147, 226)),
              ("clear day", 0.7, 0.5, 0.6, 20.0, (101, 147, 226)),
              ("hazy day", 0.7, 0.5, 0.6, 4.0, (150, 175, 215)),
              ("overcast", 0.7, 0.5, 1.5, 8.0, (196, 200, 206)),
              ("dusk", 0.9, 0.5, 4.0, 8.0, (120, 120, 150))]
DRONES = [("dark grey", (38, 38, 44)), ("light grey", (150, 150, 155))]
SOBEL = "--sobel" in sys.argv          # the old detector: the camera design's edge filter, white pixels counted
THRESHOLDS = [4, 8, 12, 16, 20] if SOBEL else [4, 8, 12, 16, 24]
T_IDEAL = 12                             # the only threshold tried in the ideal picture
DIST_FT = [40, 60, 80, 100, 130, 160, 200, 250, 320, 400, 500, 640]


def gauss_blur(img, sigma):
    if sigma <= 0:
        return img
    r = int(math.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    out = img
    for ax in (0, 1):
        pad = [(0, 0)] * img.ndim
        pad[ax] = (r, r)
        p = np.pad(out, pad, mode="edge")
        acc = np.zeros_like(out)
        for i, w in enumerate(k):
            sl = [slice(None)] * img.ndim
            sl[ax] = slice(i, i + out.shape[ax])
            acc = acc + w * p[tuple(sl)]
        out = acc
    return out


def camera_picture(f_px, cond, drone_rgb, dist_m, rng, cx=320.0, cy=200.0, ss=8):
    """480 x 640 RGB565 picture of plain sky with one level drone at the given distance, centred at (cx, cy)"""
    name, s_lens, s_cfa, noise, vis_km, sky = cond
    img = np.empty((480, 640, 3))
    img[:] = sky
    if dist_m is not None:
        w_px, h_px = sv.DRONE_W / dist_m * f_px, sv.DRONE_H / dist_m * f_px
        half = int(w_px / 2 + 8)
        x0, y0 = int(cx) - half, int(cy) - half
        n = 2 * half
        u = (np.arange(n * ss) + 0.5) / ss + x0 - cx                     # pixel coordinates from the drone's middle
        v = (np.arange(n * ss) + 0.5) / ss + y0 - cy
        du, dv = np.meshgrid(u / w_px, -v / h_px)
        cover = sv.drone_shape(du, dv).astype(float).reshape(n, ss, n, ss).mean(axis=(1, 3))
        col = np.array(drone_rgb, float)
        if vis_km:                                                          # haze: Koschmieder, 2 % contrast at V
            t = math.exp(-3.912 * dist_m / (vis_km * 1000))
            col = np.array(sky, float) + (col - sky) * t
        patch = img[y0:y0 + n, x0:x0 + n]
        img[y0:y0 + n, x0:x0 + n] = patch * (1 - cover[..., None]) + col * cover[..., None]
    img = gauss_blur(img, s_lens)
    if noise:
        img = img + rng.normal(0, noise / 100 * 255, img.shape)
    img = gauss_blur(img, s_cfa)
    img = np.clip(img + 0.5, 0, 255).astype(np.uint8)
    return sv.rgb565(img)


def boxes(img565, threshold):
    if SOBEL:
        white = blob_model.edges(img565, threshold)[:, 80:560]
    else:
        white = blob_model.contrast(blob_model.panel(img565)[:, 80:560], threshold)
    slots, over = blob_model.gather(white.tolist(), (1, 0, 0, -1))
    return slots, over


def pad(thr):
    return fcl_calc.sobel_pad(thr) if SOBEL else fcl_calc.drone_pad(thr)


def trial(args):
    li, ci, di, thr, dist_ft, seed = args
    rng = np.random.default_rng(seed)
    f_px = LENSES[li][1]
    cx, cy = 320 + rng.uniform(-0.5, 0.5), 200 + rng.uniform(-0.5, 0.5)
    pic = camera_picture(f_px, CONDITIONS[ci], DRONES[di][1], None if dist_ft is None else dist_ft * FT, rng, cx, cy)
    slots, over = boxes(pic, thr)
    hfov = math.degrees(480 / f_px)
    rs = fcl_calc.drone_ranges(slots, 0.0, hfov=hfov, threshold=thr, pad=pad(thr))
    hit, wrong = None, 0
    for x0, y0, x1, y1, m, far in rs:
        if dist_ft is not None and abs((x0 + x1) / 2 + 80 - cx) < 12 and abs((y0 + y1) / 2 - cy) < 12:
            hit = (m / FT, far, x1 - x0 + 1)
        else:
            wrong += 1
    return args, hit, wrong, over


def run(quick):
    n_tr = 4 if quick else 12
    n_empty = 3 if quick else 8
    jobs, seed = [], 1
    for li in range(len(LENSES)):
        for ci in range(len(CONDITIONS)):
            for di in range(len(DRONES)):
                for thr in THRESHOLDS:
                    if ci == 0 and thr != T_IDEAL:
                        continue
                    for d in DIST_FT:
                        for k in range(n_tr):
                            jobs.append((li, ci, di, thr, d, seed))
                            seed += 1
    for ci in range(len(CONDITIONS)):                                      # empty sky: false drones per picture
        for thr in THRESHOLDS:
            for k in range(n_empty):
                jobs.append((0, ci, 0, thr, None, seed))
                seed += 1
    with Pool(os.cpu_count()) as pool:
        return pool.map(trial, jobs, chunksize=8)


def stats(res):
    tab = {}
    for (li, ci, di, thr, d, seed), hit, wrong, over in res:
        t = tab.setdefault((li, ci, di, thr, d), {"n": 0, "sized": [], "far": 0, "wrong": 0, "over": 0, "px": []})
        t["n"] += 1
        t["wrong"] += wrong
        t["over"] += int(over)
        if hit:
            # the distance again from the box width, with the firmware's correction for this threshold (results
            # stored before the correction followed the threshold give the same answer as new ones)
            px = hit[2] - pad(thr)
            if px < fcl_calc.DRONE_MIN_PX:
                t["far"] += 1
            else:
                t["sized"].append(fcl_calc.DRONE_M * LENSES[li][1] / px / FT)
                t["px"].append(hit[2])
    return tab


def reach(tab, li, ci, di, thr, tol=0.15, need=0.8):
    """the furthest distance up to which the drone is sized within tol in at least need of the trials, every
    distance before it too"""
    best = 0
    for d in DIST_FT:
        t = tab.get((li, ci, di, thr, d))
        if not t:
            break
        if 0.61 / (d * FT) * LENSES[li][1] > 60:                 # wider than the firmware's 60 px: left out there
            continue
        good = sum(1 for m in t["sized"] if abs(m / d - 1) <= tol)
        if good >= need * t["n"]:
            best = d
        else:
            break
    return best


def seen(tab, li, ci, di, thr, need=0.8):
    """the furthest distance at which the drone is at least reported (sized or 'far') in need of the trials"""
    best = 0
    for d in DIST_FT:
        t = tab.get((li, ci, di, thr, d))
        if t and (len(t["sized"]) + t["far"]) >= need * t["n"]:
            best = d
    return best


def main():
    quick = "--quick" in sys.argv
    res = run(quick)
    tab = stats(res)
    import json
    out_json = os.path.join(HERE, "drone_study_sobel.json" if SOBEL else "drone_study.json")
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    json.dump([[list(a), h, w, int(o)] for a, h, w, o in res], open(out_json, "w"))
    # report on the console; the write-up is done from the json
    for li, (ln, f) in enumerate(LENSES):
        print("== lens %s, f = %.0f px" % (ln, f))
        for ci, cond in enumerate(CONDITIONS):
            for di, (dn, _) in enumerate(DRONES):
                row = []
                for thr in THRESHOLDS:
                    if ci == 0 and thr != T_IDEAL:
                        continue
                    row.append("thr %d: sized to %3d ft, seen to %3d ft" % (thr, reach(tab, li, ci, di, thr), seen(tab, li, ci, di, thr)))
                print("  %-32s %-10s %s" % (cond[0], dn, " | ".join(row)))
    print("== measured box width minus the drone's width in pixels (median), lens 0, dark grey")
    for ci, cond in enumerate(CONDITIONS):
        row = []
        for thr in THRESHOLDS:
            errs = []
            for d in DIST_FT:
                t = tab.get((0, ci, 0, thr, d))
                if t and t["px"]:
                    true = 0.61 / (d * FT) * LENSES[0][1]
                    errs.append("%d:%+.1f" % (d, sorted(t["px"])[len(t["px"]) // 2] - true))
            if errs:
                row.append("thr %d %s" % (thr, " ".join(errs[:8])))
        print("  %-32s %s" % (cond[0], " | ".join(row)))
    print("== false drones per picture of plain sky (lens independent: noise only)")
    for ci, cond in enumerate(CONDITIONS):
        row = []
        for thr in THRESHOLDS:
            t = tab.get((0, ci, 0, thr, None))
            if t:
                row.append("thr %d: %.1f%s" % (thr, t["wrong"] / float(t["n"]), " (overflow %d of %d)" % (t["over"], t["n"]) if t["over"] else ""))
        print("  %-32s %s" % (cond[0], " | ".join(row)))


def chart(out=None):
    """doc/manual/drone_range.png from the stored results: how far a dark 2 ft drone is sized to 15 %, against the
    contrast threshold, one line per lens, one panel per light"""
    import json
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    res = json.load(open(os.path.join(HERE, "drone_study.json")))
    tab = stats([(tuple(a), h, w, o) for a, h, w, o in res])
    out = out or os.path.join(ROOT, "doc", "manual", "drone_range.png")
    colours = ["#2a78d6", "#eb6834", "#1baf7a"]                 # categorical slots 1-3, fixed order
    ink, muted, grid, surface = "#2b2b29", "#6b6a63", "#e4e3de", "#fcfcfb"
    panels = [1, 3, 4]                                          # clear day, overcast, dusk
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.8), sharey=True, facecolor=surface)
    for ax, ci in zip(axes, panels):
        ax.set_facecolor(surface)
        for li, (ln, f) in enumerate(LENSES):
            ys = [reach(tab, li, ci, 0, t) for t in THRESHOLDS]
            ax.plot(THRESHOLDS, ys, color=colours[li], lw=2, marker="o", ms=5, mec=surface, mew=2, zorder=3,
                    label=ln.split(" (")[0] + " lens")
            ax.annotate("%d ft" % ys[0] if ys[0] else "", (THRESHOLDS[0], ys[0]), xytext=(-6, 0),
                        textcoords="offset points", ha="right", va="center", fontsize=8, color=ink)
        ax.set_title(CONDITIONS[ci][0], fontsize=11, color=ink, loc="left")
        ax.set_xticks(THRESHOLDS)
        ax.set_xlim(0, 27)
        ax.set_xlabel("contrast threshold", fontsize=9, color=muted)
        ax.grid(axis="y", color=grid, lw=0.8)
        ax.tick_params(colors=muted, labelsize=8, length=0)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.axvline(8, color=muted, lw=0.8, ls=":", zorder=1)
    axes[0].set_ylabel("sized to within 15 %, ft", fontsize=9, color=muted)
    axes[0].set_ylim(0, 700)
    axes[0].text(8.4, 680, "page: 8, up to 20 when noisy", fontsize=8, color=muted, va="top")
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper right", ncol=3, frameon=False, fontsize=9, labelcolor=ink)
    fig.suptitle("Dark 2 ft drone: how far its distance comes out right", x=0.01, ha="left", fontsize=12, color=ink)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(out, dpi=110, facecolor=surface)
    print("-> %s" % out)


if __name__ == "__main__":
    if "--chart" in sys.argv:
        chart()
    else:
        main()
