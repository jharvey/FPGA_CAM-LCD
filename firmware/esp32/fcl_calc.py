# FCL calculations shared by the ESP32 (MicroPython) and the PC tools: charge from cell voltage, the down dot,
# the LCD overlay text.  Pure Python, no imports beyond math.  The layout matches firmware/common/osd.c.
import math

OSD_COLS, OSD_ROWS = 30, 15
CAM_HFOV_DEG, LCD_HALF_PX, DOT_RIM_PX = 40.0, 240, 226      # CHECK the lens angle on the real camera
TF_RECORDING, TF_CELL_LOW, TF_CUTOFF, TF_TOF_VALID, TF_HOT, TF_DOT_INSIDE = 1, 2, 4, 8, 16, 32
TF_EDGES, TF_MENU, TF_LOG = 64, 128, 256            # edge view on the LCD, menu open, logging
OV_DOT, OV_HEADING, OV_ATTITUDE, OV_BARO, OV_DIST, OV_BATT = 1, 2, 4, 8, 16, 32
SOC_NO_CELL = 255
SOC_TABLE = ((3300, 0), (3450, 5), (3600, 10), (3680, 20), (3720, 30), (3760, 40), (3800, 50), (3850, 60), (3920, 70),
             (4000, 80), (4100, 90), (4200, 100))
CARD = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def soc_from_mv(mv):
    """Li-ion rest voltage -> percent; SOC_NO_CELL below 2.5 V (empty slot)"""
    if mv < 2500:
        return SOC_NO_CELL
    if mv <= SOC_TABLE[0][0]:
        return 0
    m0, p0 = SOC_TABLE[0]
    for m1, p1 in SOC_TABLE[1:]:
        if mv <= m1:
            return p0 + (p1 - p0) * (mv - m0) // (m1 - m0)
        m0, p0 = m1, p1
    return 100


def down_dot(pitch_deg, roll_deg, hfov_deg=CAM_HFOV_DEG):
    """-> (x, y, inside): where straight down appears, pixels from the screen centre (+x right, +y down)"""
    p, r = math.radians(pitch_deg), math.radians(roll_deg)
    sp, cp, sr, cr = math.sin(p), math.cos(p), math.sin(r), math.cos(r)
    dx, u, v = -sp, cp * sr, cp * cr
    f = LCD_HALF_PX / math.tan(math.radians(hfov_deg / 2))
    if dx > 0.05:
        px, py = f * u / dx, f * v / dx
        if px * px + py * py <= DOT_RIM_PX * DOT_RIM_PX:
            return int(round(px)), int(round(py)), True
    m = math.sqrt(u * u + v * v)
    if m < 1e-6:
        u, v, m = 0.0, 1.0, 1.0
    return int(round(DOT_RIM_PX * u / m)), int(round(DOT_RIM_PX * v / m)), False


def _round10(v):
    return int((v + (-5 if v < 0 else 5)) / 10)       # as C integer division: toward zero


def _fix1(v10, plus):
    a = abs(v10)
    return "%s%d.%d" % ("-" if v10 < 0 else ("+" if plus else ""), a // 10, a % 10)


def osd_compose(t):
    """telemetry dict -> list of OSD_ROWS strings of OSD_COLS characters"""
    grid = [" " * OSD_COLS] * OSD_ROWS

    def centre(row, s):
        s = s[:OSD_COLS]
        c = (OSD_COLS - len(s)) // 2
        grid[row] = " " * c + s + " " * (OSD_COLS - c - len(s))

    ov, fl = t["overlay"], t["flags"]
    if ov & OV_HEADING:
        h = (int(round(t["heading"] * 100)) + 36000) % 36000
        centre(1, "%03d %s" % (((h + 50) // 100) % 360, CARD[((h + 2250) // 4500) % 8]))
    if fl & TF_RECORDING:
        centre(2, "REC")
    if ov & OV_ATTITUDE:
        centre(3, "P" + _fix1(_round10(int(round(t["pitch"] * 100))), True) + "  R" + _fix1(_round10(int(round(t["roll"] * 100))), True))
    if ov & OV_DIST:
        d = t["tof_mm"]
        centre(10, "D %d.%02dm" % (d // 1000, (d % 1000) // 10) if fl & TF_TOF_VALID else "D ---")
    if ov & OV_BARO:
        centre(11, "ALT " + _fix1(_round10(int(round(t["alt_m"] * 100))), True) + "m %dhPa" % ((t["press_pa"] + 50) // 100))
    if ov & OV_BATT:
        soc = (t["soc1"], t["soc2"], t["soc3"])
        s = " ".join(["--" if x == SOC_NO_CELL else "%d%%" % x for x in soc])
        s += " OFF" if fl & TF_CUTOFF else (" LOW" if fl & TF_CELL_LOW else "")
        centre(12, s)
        tc = (t["temp1_c"], t["temp2_c"], t["temp3_c"])
        s = " ".join(["--" if x == SOC_NO_CELL else "%d" % _round10(int(round(c * 10))) for x, c in zip(soc, tc)])
        centre(13, s + "C" + (" HOT" if fl & TF_HOT else ""))
    return grid


HUD_RETICLE, HUD_HORIZON, HUD_TAPE = 1, 2, 4
DRONE_M = 0.61                  # width of the drones looked for, metres (2 ft)
DRONE_THRESHOLD = 12            # the finder's contrast threshold, unless told (fcl_app.Drones tells it)
DRONE_MIN_PX = 3.0              # below this many pixels the width says little: the distance is shown as "more than"
DRONE_MARGIN = 8                # objects are looked for this many pixels above the horizon and higher
DRONE_MAX_DEG = 5.0             # wider objects are left out (clouds, the horizon's leftovers): 60 px with a 40 deg lens


def hud_values(heading, pitch, roll, hfov=40.0):
    """-> (horizon_ok, a, b, c, tape) for the FPGA's graphics (fpga/osd/fcl_osd.v).
    Horizon: the line a*dx + b*dy + 128*c = 0 in pixels from the screen centre (dx right, dy down); (a, b) is 512 x
    its unit normal, c in quarter pixels.  Lens up (pitch +) moves it down; right side down (roll +) raises its
    right end.  horizon_ok is False when the line has left the picture.  Tape: pixels the ticks are moved right,
    0..31, 3.2 px per degree (a tall tick every 10 degrees passes the pointer when the heading is a multiple of 10)."""
    r = math.radians(roll)
    s, co = math.sin(r), math.cos(r)
    px_per_deg = 480.0 / hfov
    d = pitch * px_per_deg                       # the horizon's distance from the centre, pixels, + = below
    a, b = int(round(512 * s)), int(round(512 * co))
    c = int(round(-4 * d))
    ok = -900 <= c <= 900
    tape = int(round(heading * 3.2)) & 31
    return ok, a, b, max(-1023, min(1023, c)), tape


def blob_line(c, margin=DRONE_MARGIN):
    """the object finder's line: the horizon's (hud_values' c) moved up by margin pixels, as an 11-bit number"""
    return max(-1024, min(1023, c + 4 * margin))


def drone_pad(threshold):
    """how many pixels wider than the drone its box is, at this contrast threshold (fpga/osd/fcl_blob.v): blur
    spreads a drone's edge over partly covered pixels, and one counts when its share of the drone's contrast passes
    the threshold, so a higher threshold gives a narrower box.
    Fitted to the realistic-camera study (doc/DRONE_RANGE.md, dark drone) where it matters, at the far end (boxes
    of 4-8 px): 0 at 8, -0.6 px at 12, -1.2 at 16, -2.4 at 24.  Near drones come out up to 1.5 px wider (5 %)."""
    return -0.15 * (threshold - 8)


def sobel_pad(threshold):
    """the same for the edge filter the finder used before (kept for fpga/full/drone_study.py --sobel): +2.3 px at
    edge threshold 4, +0.7 at 12, -0.9 at 20 (hazy day)"""
    return 2.3 - 0.2 * (threshold - 4)


def drone_ranges(slots, roll, hfov=CAM_HFOV_DEG, width_m=DRONE_M, threshold=DRONE_THRESHOLD, pad=None):
    """the object finder's boxes -> [(x0, y0, x1, y1, metres, far)] for those shaped like a drone seen from the side
    (wider than high; clouds, the horizon's leftovers and other large things are left out).  The distance is
    width_m over the angle the box's width spans, at hfov / 480 px per pixel; the box is drone_pad(threshold) pixels
    wider than the drone, and with the picture rolled a level drone's box is wider by cos(roll) + 0.3 sin(roll).  far: the box
    is too small to measure, the distance is only a lower bound."""
    f = LCD_HALF_PX * 2 / math.radians(hfov)
    wmax = int(round(math.radians(DRONE_MAX_DEG) * f))
    if pad is None:
        pad = drone_pad(threshold)
    r = abs(math.radians(roll))
    k = math.cos(r) + 0.3 * math.sin(r)
    out = []
    for bx in slots:
        if bx is None:
            continue
        x0, y0, x1, y1 = bx
        w, h = x1 - x0 + 1, y1 - y0 + 1
        if w > wmax or h > 0.6 * w + 3:
            continue
        px = (w - pad) / k
        out.append((x0, y0, x1, y1, width_m * f / max(px, DRONE_MIN_PX), px < DRONE_MIN_PX))
    return out


def drone_noise(slots, over):
    """how noisy the edge picture is: the number of boxes of at most 2 x 2 pixels (sensor noise at a low edge
    threshold gives specks like these; one real far drone is one such box), all 8 when the finder ran out of places"""
    if over:
        return len(slots)
    return sum(1 for bx in slots if bx is not None and bx[2] - bx[0] < 2 and bx[3] - bx[1] < 2)


def drone_label(metres, far, feet=True):
    """'250FT', '>390FT', '76M'"""
    v = metres / 0.3048 if feet else metres
    v = int(round(v / 10.0)) * 10 if v >= 100 else int(round(v))
    return (">" if far else "") + str(v) + ("FT" if feet else "M")


def drone_speed_label(rate, feet=True):
    """closing speed (metres a second, + = coming nearer) -> 'IN 12', 'OUT 5' (feet or metres a second)"""
    v = int(round(abs(rate) / (0.3048 if feet else 1.0)))
    return ("IN %d" if rate > 0 else "OUT %d") % v


def drone_marks(ranges, feet=True, mark_id=None):
    """-> [(row, col, text)]: each distance in the text cells just under its box (above it at the bottom); a tracked
    drone whose distance changes measurably gets its speed toward or away from the unit in the row below that; the
    track mark_id (the one the servos follow) gets a '*' before its distance"""
    out = []
    for d in ranges:
        x0, y0, x1, y1, m, far = d[:6]
        t = ("*" if mark_id is not None and len(d) > 6 and d[6] == mark_id else "") + drone_label(m, far, feet)
        row = (y1 + 2) // 32 + 1
        down = 1
        if row >= OSD_ROWS:
            row, down = max(0, (y0 - 2) // 32 - 1), -1
        col = max(0, min(OSD_COLS - len(t), (x0 + x1) // 32 - len(t) // 2))
        out.append((row, col, t))
        if len(d) > 7 and d[7] is not None and 0 <= row + down < OSD_ROWS:
            s = drone_speed_label(d[7], feet)
            out.append((row + down, max(0, min(OSD_COLS - len(s), (x0 + x1) // 32 - len(s) // 2)), s))
    return out


RING_BLINK_MS = 250             # the fastest approaching drone's ring: this long on, this long off


def drone_rings(drones, t_ms):
    """the overlay's two rings for the tracked drones (DroneTracker.update): ring 0 green around the nearest, ring 1
    red around the next (a drone that can be sized before one that is too small), each a little outside its box
    (the green one at least 20 px, the red 13).  The ring of the drone coming nearer fastest blinks.
    -> two (x, y, r, on, red); r = 0 / on = 0 for a ring not in use"""
    ds = sorted(drones, key=lambda d: (d[5], d[4]))
    fast, best = None, 0.0
    for d in drones:
        if len(d) > 7 and d[7] is not None and d[7] > best:
            fast, best = d[6], d[7]
    out = [(0, 0, 0, 0, 0), (0, 0, 0, 0, 1)]
    for i, d in enumerate(ds[:2]):
        x0, y0, x1, y1 = d[:4]
        half = (max(x1 - x0, y1 - y0) + 1) // 2
        r = max(20, half + 8) if i == 0 else max(13, half + 5)
        on = not (d[6] == fast and (t_ms // RING_BLINK_MS) & 1)
        out[i] = ((x0 + x1 + 1) // 2, (y0 + y1 + 1) // 2, min(255, r), 1 if on else 0, i)
    return out


def box_direction(cx, cy, heading, pitch, roll, hfov=CAM_HFOV_DEG):
    """screen pixel (0..479, y down) -> (bearing, elevation) in degrees: where that pixel looks in the world, with the
    unit's heading, pitch and roll (the same camera as hud_values: lens up moves the horizon down, right side down
    raises its right end)"""
    f = LCD_HALF_PX * 2 / math.radians(hfov)
    x, y, z = (cx - 240) / f, (240 - cy) / f, 1.0
    h, p, r = math.radians(heading), math.radians(pitch), math.radians(roll)
    x, y = math.cos(r) * x + math.sin(r) * y, -math.sin(r) * x + math.cos(r) * y
    y, z = math.cos(p) * y + math.sin(p) * z, -math.sin(p) * y + math.cos(p) * z
    x, z = math.cos(h) * x + math.sin(h) * z, -math.sin(h) * x + math.cos(h) * z
    return math.degrees(math.atan2(x, z)) % 360.0, math.degrees(math.atan2(y, math.sqrt(x * x + z * z)))


class DroneTrack:
    def __init__(self, n, b, e, t):
        self.id, self.b, self.e, self.vb, self.ve = n, b, e, 0.0, 0.0
        self.t0 = self.t = t
        self.hits = 1
        self.samples = []               # (t ms, metres, far)
        self.box = None
        self.metres, self.far, self.rate = 0.0, True, None


class DroneTracker:
    """follows the drones from picture to picture (doc/DRONE_RANGE.md, tracking).  Each box is turned into a direction
    in the world (box_direction), so that turning the unit does not break a track, and paired with the nearest track
    where that track is expected (its last direction moved on by its angular speed).  A box seen in fewer than
    CONFIRM pictures in a row is not shown: a speck of noise, a bird crossing or a cloud's edge for one picture is
    left out.  A track not seen for LOST_MS ends.  The distance is a straight line fitted through the last WINDOW_MS
    of widths, which averages the +-1 px of one picture away; its slope is the closing speed, given only where it
    is at least MIN_RATE and three times its own uncertainty."""
    GATE_DEG = 2.0                      # how far from where it is expected a track's box may be (plus the box's size)
    CONFIRM = 3
    LOST_MS = 600
    WINDOW_MS = 2000
    MIN_RATE_MS = 700                   # the speed needs widths over this long
    MIN_RATE = 1.0                      # and is given from this many metres a second

    def __init__(self):
        self.tracks = []
        self.next_id = 1

    def reset(self):
        self.tracks = []

    def update(self, ranges, heading, pitch, roll, t_ms, hfov=CAM_HFOV_DEG):
        """ranges: drone_ranges of a new picture.  -> [(x0, y0, x1, y1, metres, far, id, rate)] for the confirmed tracks
        seen in it; rate in metres a second, + = coming nearer, None when not known"""
        deg_px = hfov / (LCD_HALF_PX * 2)
        dets = []
        for d in ranges:
            x0, y0, x1, y1, m, far = d[:6]
            b, e = box_direction((x0 + x1) / 2.0, (y0 + y1) / 2.0, heading, pitch, roll, hfov)
            dets.append((b, e, d, max(x1 - x0, y1 - y0) * deg_px / 2))
        pairs = []
        for i, tr in enumerate(self.tracks):
            dt = (t_ms - tr.t) / 1000.0
            pb, pe = tr.b + tr.vb * dt, tr.e + tr.ve * dt
            ce = math.cos(math.radians(pe))
            for j, (b, e, d, half) in enumerate(dets):
                db = ((b - pb + 180.0) % 360.0 - 180.0) * ce
                dist = math.sqrt(db * db + (e - pe) * (e - pe))
                if dist <= self.GATE_DEG + half:
                    pairs.append((dist, i, j))
        pairs.sort()
        used_t, used_d = set(), set()
        for dist, i, j in pairs:
            if i in used_t or j in used_d:
                continue
            used_t.add(i)
            used_d.add(j)
            tr = self.tracks[i]
            b, e, d, half = dets[j]
            dt = (t_ms - tr.t) / 1000.0
            if dt > 0:
                vb = ((b - tr.b + 180.0) % 360.0 - 180.0) / dt
                ve = (e - tr.e) / dt
                k = 0.5 if tr.hits > 1 else 1.0
                tr.vb, tr.ve = tr.vb + k * (vb - tr.vb), tr.ve + k * (ve - tr.ve)
            tr.b, tr.e, tr.t = b, e, t_ms
            tr.hits += 1
            self._measure(tr, d, t_ms)
        for j, (b, e, d, half) in enumerate(dets):
            if j not in used_d:
                tr = DroneTrack(self.next_id, b, e, t_ms)
                self.next_id += 1
                self._measure(tr, d, t_ms)
                self.tracks.append(tr)
        self.tracks = [tr for tr in self.tracks if t_ms - tr.t <= self.LOST_MS]
        out = []
        for tr in self.tracks:
            if tr.t == t_ms and tr.hits >= self.CONFIRM:
                x0, y0, x1, y1 = tr.box
                out.append((x0, y0, x1, y1, tr.metres, tr.far, tr.id, tr.rate))
        return out

    def aim(self, n, t_ms):
        """-> (bearing, elevation) where track n is expected at t_ms, or None when it has ended"""
        for tr in self.tracks:
            if tr.id == n and tr.hits >= self.CONFIRM:
                dt = min(t_ms - tr.t, self.LOST_MS) / 1000.0
                return (tr.b + tr.vb * dt) % 360.0, tr.e + tr.ve * dt
        return None

    def _measure(self, tr, d, t_ms):
        x0, y0, x1, y1, m, far = d[:6]
        tr.box = (x0, y0, x1, y1)
        tr.samples.append((t_ms, m, far))
        tr.samples = [s for s in tr.samples if t_ms - s[0] <= self.WINDOW_MS]
        sized = [s for s in tr.samples if not s[2]]
        tr.far = 2 * len(sized) < len(tr.samples)
        tr.rate = None
        if tr.far:                                                          # a lower bound: the latest one
            tr.metres = m if far else max(s[1] for s in tr.samples if s[2])
            return
        if len(sized) < 3:
            tr.metres = sum(s[1] for s in sized) / len(sized)
            return
        n = len(sized)
        tm = sum(s[0] for s in sized) / n
        mm = sum(s[1] for s in sized) / n
        stt = sum((s[0] - tm) ** 2 for s in sized)
        if stt <= 0:
            tr.metres = mm
            return
        slope = sum((s[0] - tm) * (s[1] - mm) for s in sized) / stt          # metres per ms
        tr.metres = mm + slope * (t_ms - tm)
        if n >= 4 and sized[-1][0] - sized[0][0] >= self.MIN_RATE_MS:
            res = sum((s[1] - mm - slope * (s[0] - tm)) ** 2 for s in sized) / (n - 2)
            se = math.sqrt(res / stt)
            if abs(slope) > max(3 * se, self.MIN_RATE / 1000.0):
                tr.rate = -slope * 1000.0
