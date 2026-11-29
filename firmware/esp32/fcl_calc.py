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
DRONE_THRESHOLD = 12            # the edge threshold the boxes were found with, unless told (fcl_app.Drones tells it)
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
    """how many pixels wider than the drone its box is, at this edge threshold: blur spreads a drone's edge, a low
    threshold takes in more of the spread.  Fitted to the realistic-camera study (doc/DRONE_RANGE.md, hazy day):
    +2.3 px at 4, +0.7 at 12, -0.9 at 20; a clear blue sky gives about 1 px less, a bright overcast one 1 px more."""
    return 2.3 - 0.2 * (threshold - 4)


def drone_ranges(slots, roll, hfov=CAM_HFOV_DEG, width_m=DRONE_M, threshold=DRONE_THRESHOLD):
    """the object finder's boxes -> [(x0, y0, x1, y1, metres, far)] for those shaped like a drone seen from the side
    (wider than high; clouds, the horizon's leftovers and other large things are left out).  The distance is
    width_m over the angle the box's width spans, at hfov / 480 px per pixel; the box is drone_pad(threshold) pixels
    wider than the drone, and with the picture rolled a level drone's box is wider by cos(roll) + 0.3 sin(roll).  far: the box
    is too small to measure, the distance is only a lower bound."""
    f = LCD_HALF_PX * 2 / math.radians(hfov)
    wmax = int(round(math.radians(DRONE_MAX_DEG) * f))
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


def drone_marks(ranges, feet=True):
    """-> [(row, col, text)]: each distance in the text cells just under its box (above it at the bottom)"""
    out = []
    for x0, y0, x1, y1, m, far in ranges:
        t = drone_label(m, far, feet)
        row = (y1 + 2) // 32 + 1
        if row >= OSD_ROWS:
            row = max(0, (y0 - 2) // 32 - 1)
        col = max(0, min(OSD_COLS - len(t), (x0 + x1) // 32 - len(t) // 2))
        out.append((row, col, t))
    return out
