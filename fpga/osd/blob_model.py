"""Python models for drone ranging: fcl_blob.v (exactly, pixel for pixel) and the camera design's edge filter it
used before (approximately: values exact, position within a pixel or two; kept for drone_study.py --sobel).  Used
by fpga/osd/test_blob.py, fpga/full/sim_video.py, firmware/sim/bridge_model.py and the firmware's own tests.

fcl_blob.v looks at the camera picture on its way to the panel, before the overlay.  A pixel counts when detection
is on, it stands out from the sky around it (contrast(), below), it lies MARGIN or more pixels inside the picture
and it is on the sky side of a line given like the horizon's:  a*dx + b*dy + 128*c < 0  (dx, dy from the centre
240, 240).  Counted pixels are gathered into at most NBLOB boxes, in the order they come (row by row, left to
right).  A box is "near" a pixel when the pixel lies within GAP pixels of it: GAP columns left or right of it, and
no more than GAP rows below its last row.  A pixel joins the first box near it; every other box near it is merged
into that one and freed (so the parts of a drone or a cloud that start apart become one box when they meet).  A
pixel near no box opens a new box in the first free place, while there is one; otherwise the overflow flag is set.
At the end of the picture the boxes are kept for reading (the bridge's 0x2B) and for drawing, and gathering starts
again empty.
"""
NBLOB, GAP, MARGIN = 8, 6, 6


def gather(white, cfg):
    """white: 480 x 480 rows of booleans (a pixel that stands out); cfg = (flags, a, b, c) as sent with 0x2A.
    -> (slots, overflow) as the FPGA keeps them at the end of the picture: slots = NBLOB entries, each
    (x0, y0, x1, y1) or None for a free place"""
    flags, a, b, c = cfg
    boxes, over = [], False
    if not flags & 1:
        return [None] * NBLOB, over
    for y in range(MARGIN, 480 - MARGIN):
        row = white[y]
        for x in range(MARGIN, 480 - MARGIN):
            if not row[x]:
                continue
            if a * (x - 240) + b * (y - 240) + 128 * c >= 0:
                continue
            near = [i for i, bx in enumerate(boxes) if bx is not None and x + GAP >= bx[0] and x <= bx[2] + GAP and y <= bx[3] + GAP]
            if near:
                i = near[0]
                x0, y0, x1, y1 = x, y, x, y
                for j in near:
                    bx = boxes[j]
                    x0, y0, x1 = min(x0, bx[0]), min(y0, bx[1]), max(x1, bx[2])
                    if j != i:
                        boxes[j] = None
                boxes[i] = (x0, y0, x1, y)
            elif None in boxes:
                boxes[boxes.index(None)] = (x, y, x, y)
            elif len(boxes) < NBLOB:
                boxes.append((x, y, x, y))
            else:
                over = True
    return boxes + [None] * (NBLOB - len(boxes)), over


def found(slots):
    return [bx for bx in slots if bx is not None]


def box_pixel(x, y, slots):
    """True where fcl_blob.v draws a box: a frame 2 pixels outside each box"""
    for x0, y0, x1, y1 in found(slots):
        if (x in (x0 - 2, x1 + 2) and y0 - 2 <= y <= y1 + 2) or (y in (y0 - 2, y1 + 2) and x0 - 2 <= x <= x1 + 2):
            return True
    return False


def pack(slots, over):
    """the 0x2B answer: valid mask (bit i = slot i holds a box), overflow (0 or 1), then 5 bytes per slot:
    x0, y0, x1, y1 as 9-bit numbers in 36 bits, little-endian (4 spare bits); a free slot is all zeros"""
    out = bytearray([sum(1 << i for i, bx in enumerate(slots) if bx is not None), 1 if over else 0])
    for bx in slots:
        x0, y0, x1, y1 = bx if bx is not None else (0, 0, 0, 0)
        v = x0 | y0 << 9 | x1 << 18 | y1 << 27
        out += bytes((v >> (8 * k)) & 255 for k in range(5))
    return bytes(out)


def unpack(data):
    """-> (slots, overflow)"""
    slots = []
    for i in range(NBLOB):
        v = 0
        for k in range(5):
            v |= data[2 + 5 * i + k] << (8 * k)
        slots.append((v & 511, v >> 9 & 511, v >> 18 & 511, v >> 27 & 511) if data[0] >> i & 1 else None)
    return slots, bool(data[1] & 1)


# ---------------------------------------------------------------- the camera design's edge filter (numpy)
def edges(img565, threshold):
    """img565: 480 x 640 array of RGB565 words -> 480 x 640 booleans, the edge picture before the crop.
    The design: grey = 0.3 R + 0.6 G + 0.125 B (shifts), 5 bits of it; x = sum over 3 rows of (p[c] - p[c-2]),
    y = (sum of 3 pixels in row r) - (the same in row r-2); |x| + |y| (a negative value v counts as -v-1) > threshold."""
    import numpy as np
    w = np.asarray(img565, dtype=np.int32)
    r, g, b = (w >> 11) << 3, ((w >> 5) & 63) << 2, (w & 31) << 3
    grey = (r >> 2) + (r >> 5) + (r >> 6) + (g >> 1) + (g >> 4) + (g >> 5) + (b >> 3)
    p = (grey >> 3) & 31
    dxr = np.zeros_like(p)
    dxr[:, 2:] = p[:, 2:] - p[:, :-2]
    x = np.zeros_like(p)
    x[2:] = dxr[2:] + dxr[1:-1] + dxr[:-2]
    s3 = np.zeros_like(p)
    s3[:, 2:] = p[:, 2:] + p[:, 1:-1] + p[:, :-2]
    y = np.zeros_like(p)
    y[2:] = s3[2:] - s3[:-2]
    ax = np.where(x < 0, -x - 1, x)
    ay = np.where(y < 0, -y - 1, y)
    return ((ax + ay) & 255) > threshold


# ---------------------------------------------------------------- the colour local-contrast detector (numpy)
KX, KY = 64, 16                  # the four neighbours a pixel is compared with: KX columns left and right, KY rows
                                 # up and down (a drone up to 63 x 15 pixels is found whole)


def panel(img565):
    """RGB565 words -> the 6-bit-per-colour picture the panel gets (and fcl_blob.v sees): int array (..., 3)"""
    import numpy as np
    w = np.asarray(img565, dtype=np.int32)
    r, g, b = w >> 11, (w >> 5) & 63, w & 31
    return np.stack([r << 1 | r >> 4, g, b << 1 | b >> 4], axis=-1)


def contrast(pic, threshold):
    """pic: 480 x 480 x 3 picture (6 bits a colour) -> 480 x 480 booleans: the pixels that stand out from the sky
    around them.  Each pixel P is compared with four others: L and R, KX columns left and right, U and D, KY rows up
    and down (where one lies outside the picture the opposite one is used twice; the last KY rows are not looked at).
    With d(A, B) = |dR| + |dG| + |dB| and M the mean of the four (each colour summed, then shifted right by 2), P
    counts when d(P, S) > threshold for every one of the four (an edge or a line of something large has a neighbour
    like itself) and d(P, M) > threshold (a smooth change of the sky, brighter on one side, has a mean like P)."""
    import numpy as np
    p = np.asarray(pic, dtype=np.int32)
    h, w = p.shape[:2]

    def shifted(dy, dx):                                    # out[y, x] = p[y + dy, x + dx], 0 outside
        out = np.zeros_like(p)
        ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
        xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
        out[yd, xd] = p[ys, xs]
        return out
    lft, rgt, up, dn = shifted(0, -KX), shifted(0, KX), shifted(-KY, 0), shifted(KY, 0)
    xs = np.arange(w)[None, :, None]
    ys = np.arange(h)[:, None, None]
    lft, rgt = np.where(xs >= KX, lft, rgt), np.where(xs < w - KX, rgt, lft)
    up = np.where(ys >= KY, up, dn)
    mean = (lft + rgt + up + dn) >> 2

    def d(a, b):
        return np.abs(a - b).sum(axis=-1)
    lo = np.minimum(np.minimum(d(p, lft), d(p, rgt)), np.minimum(d(p, up), d(p, dn)))
    hit = (lo > threshold) & (d(p, mean) > threshold)
    hit[h - KY:] = False
    return hit
