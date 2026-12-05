#!/usr/bin/env python3
"""Smooth island generator -> Roblox Luau build script.

Builds the island from the reference picture with smooth shapes:
  * ground, cliffs, beaches and the volcano are Roblox smooth Terrain
    (Terrain:WriteVoxels with fractional occupancy), sea is Terrain water;
  * timber houses with sloped, striped teal roofs (wedge gables), towers,
    a glass-roofed greenhouse, a well, a sandstone terrace and a dock are Parts;
  * trees use cylinder trunks, stacked-disc spruces and ball canopies;
  * boulders and ash spires are Terrain balls, clouds are ball clusters.

Outputs:
  build_island.luau          run once in Roblox Studio (Command Bar or Studio MCP run_code)
  --preview PATH (optional)  JSON for the local three.js preview renderer

Units are studs. Axes: x east, y up, z south (the beaches face +z). Water level y = 0.
"""
import argparse
import json
import math
import random
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent
rng = random.Random(11)
B = 3.0          # layout is authored in 3-stud "blocks"; everything below is converted to studs

# ------------------------------------------------------------------ part palette
# name -> (rgb, part material, zone folder)
PAL = {}


def pal(name, rgb, mat, zone):
    PAL[name] = (rgb, mat, zone)


for i, c in enumerate([(214, 190, 142), (205, 178, 128), (222, 200, 154)]):
    pal(f"wall{i}", c, "WoodPlanks", "Village")
pal("frame", (72, 50, 34), "Wood", "Village")
pal("door", (96, 64, 40), "WoodPlanks", "Village")
pal("window", (52, 70, 86), "Glass", "Village")
pal("found0", (112, 108, 100), "Cobblestone", "Village")
pal("found1", (96, 92, 86), "Cobblestone", "Village")
for i, c in enumerate([(52, 150, 140), (40, 120, 140), (70, 168, 150), (34, 104, 120), (88, 156, 168)]):
    pal(f"roof{i}", c, "Slate", "Village")
for i, c in enumerate([(150, 52, 44), (128, 40, 38), (168, 66, 52)]):
    pal(f"redroof{i}", c, "Slate", "Village")
for i, c in enumerate([(120, 180, 210), (92, 150, 196), (140, 196, 222)]):
    pal(f"glass{i}", c, "Glass", "Village")
for i, c in enumerate([(222, 196, 120), (210, 182, 106), (232, 208, 136)]):
    pal(f"sandstone{i}", c, "Sandstone", "Village")
pal("lantern", (255, 196, 120), "Neon", "Village")
for i, c in enumerate([(120, 90, 58), (104, 78, 52), (134, 100, 64)]):
    pal(f"trunk{i}", c, "Wood", "Trees")
for i, c in enumerate([(44, 94, 50), (36, 82, 44), (54, 106, 56)]):
    pal(f"spruce{i}", c, "LeafyGrass", "Trees")
for i, c in enumerate([(92, 150, 54), (80, 136, 48), (108, 162, 66), (98, 142, 50)]):
    pal(f"oak{i}", c, "LeafyGrass", "Trees")
for i, c in enumerate([(152, 112, 70), (138, 100, 62), (162, 120, 76)]):
    pal(f"dock{i}", c, "WoodPlanks", "Dock")
pal("post", (88, 64, 44), "Wood", "Dock")
pal("lava", (255, 120, 30), "Neon", "Volcano")       # the one strong accent
pal("cloud0", (250, 250, 252), "SmoothPlastic", "Clouds")
pal("cloud1", (238, 240, 246), "SmoothPlastic", "Clouds")
PAL_NAMES = list(PAL)
PAL_INDEX = {n: i + 1 for i, n in enumerate(PAL_NAMES)}


def pick(prefix, avoid=None):
    opts = [k for k in PAL if k.startswith(prefix) and k[len(prefix):].isdigit()]
    if avoid in opts and len(opts) > 1:
        opts.remove(avoid)
    return rng.choice(opts)


# ------------------------------------------------------------------ rotations
def rot_x(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_z(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


I3 = np.eye(3)
# Wedge whose slope rises toward the world direction `up_dir` (+x or -x); local X becomes the thin axis.
WEDGE_TO_PX = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], dtype=float)   # columns: X->(0,0,-1), Y->(0,1,0), Z->(1,0,0)
WEDGE_TO_NX = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]], dtype=float)   # columns: X->(0,0,1),  Y->(0,1,0), Z->(-1,0,0)

# ------------------------------------------------------------------ part list
PARTS = []   # (shape, pos[3], size[3], R 3x3, colour name)


class Frame:
    """Local coordinate frame for building a structure."""

    def __init__(self, origin, R=I3):
        self.o = np.array(origin, dtype=float)
        self.R = np.array(R, dtype=float)

    def add(self, shape, pos, size, colour, R=I3):
        p = self.o + self.R @ np.array(pos, dtype=float)
        PARTS.append((shape, p, np.array(size, dtype=float), self.R @ np.array(R, dtype=float), colour))


WORLD = Frame((0, 0, 0))

# ------------------------------------------------------------------ noise
def value_noise(seed, scale):
    r = random.Random(seed)
    table = {}

    def lattice(ix, iz):
        if (ix, iz) not in table:
            table[(ix, iz)] = r.random()
        return table[(ix, iz)]

    def f(x, z):
        x, z = x / scale, z / scale
        ix, iz = math.floor(x), math.floor(z)
        fx, fz = x - ix, z - iz
        sx, sz = fx * fx * (3 - 2 * fx), fz * fz * (3 - 2 * fz)
        a = lattice(ix, iz) + (lattice(ix + 1, iz) - lattice(ix, iz)) * sx
        b = lattice(ix, iz + 1) + (lattice(ix + 1, iz + 1) - lattice(ix, iz + 1)) * sx
        return a + (b - a) * sz
    return f


n_edge = value_noise(1, 9)
n_edge2 = value_noise(2, 4)
n_h = value_noise(3, 14)
n_lava = value_noise(5, 3)
n_red = value_noise(6, 5)

# ------------------------------------------------------------------ layout (blocks)
VOLC = (14, -30)
HOUSES = [  # x, z, width_x, depth_z, wall_height, ridge axis, roof colour   (min corner, blocks)
    (-13, 17, 9, 11, 4, "z", "roof"), (-2, 21, 9, 9, 4, "z", "roof"),
    (-30, 2, 8, 7, 4, "x", "roof"), (-24, -8, 7, 9, 4, "z", "roof"),
    (-36, -14, 7, 7, 3, "x", "roof"), (-29, 13, 7, 6, 3, "x", "roof"),
    (-14, -4, 9, 7, 4, "x", "roof"), (-10, -15, 7, 8, 4, "z", "redroof"),
    (-2, -10, 7, 7, 3, "x", "roof"), (-16, 6, 7, 6, 3, "x", "roof"),
    (19, 9, 8, 9, 4, "z", "roof"), (29, -4, 7, 7, 4, "x", "roof"),
    (26, 21, 7, 6, 3, "x", "roof"), (38, -22, 7, 7, 3, "z", "roof"),
    (9, 14, 7, 7, 3, "x", "roof"), (30, -16, 6, 6, 3, "x", "redroof"),
    (-14, -27, 7, 7, 3, "x", "roof"), (-2, -24, 6, 6, 3, "z", "redroof"),
]
TOWERS = [(-34, -27, 5, 10), (-46, -7, 5, 9), (44, -9, 5, 10), (-4, -32, 5, 8), (34, 6, 5, 7)]
GREENHOUSE = (6, -16, 15, 9)
TERRACE = (38, 2, 10, 9)
PLAZA = (0, 0, 9, 9)
PATHS = [
    [(-6, 34), (-6, 26), (-4, 10), (2, 4), (12, 2), (24, 2), (36, 4)],
    [(2, 4), (-8, 2), (-22, 0), (-34, -6), (-40, -10)],
    [(4, 0), (0, -12), (-6, -22), (-8, -28)],
    [(12, 2), (14, 18), (20, 26), (24, 32)],
    [(-22, 0), (-24, 12), (-22, 24)],
]


def island_radius(x, z):
    ang = math.atan2(z, x)
    wob = 0.10 * (n_edge(math.cos(ang) * 40 + 80, math.sin(ang) * 40 + 80) - 0.5) \
        + 0.05 * (n_edge2(x + 100, z + 100) - 0.5)
    e = 2.6
    return (abs(x) / 55.0) ** e + (abs(z) / (39.0 if z > 0 else 41.0)) ** e - wob


def raw_height(x, z):
    """Height in blocks and surface kind at block coords (x, z); None = sea."""
    if -8 <= x < 0 and 30 <= z < 45 and (x + 4) ** 2 / 9 + (z - 40) ** 2 / 40 < 1:
        return None
    r = island_radius(x, z)
    if r > 1.0:
        return None
    h = 10.0 + (-z) * 0.1 + (-x) * 0.02 + (n_h(x, z) - 0.5) * 4
    if z < -18:
        h += 3
    if x < -38:
        h += 2.5
    if z > 16:
        h = max(h - (z - 16) * 0.3, 4)
    kind = "G"
    bl = ((x + 24) / 15) ** 2 + ((z - 33) / 7) ** 2
    bc = ((x - 8) / 18) ** 2 + ((z - 36) / 6) ** 2
    if bl < 1 or bc < 1 or (r > 0.86 and z > 22 and -40 < x < 30):
        h = 1.0 + 1.2 * (1 - min(bl, bc, 1))
        kind = "S"
    if x > 32 and z > 8:
        h = max(h, 8 + (n_h(x * 2, z * 2) - 0.5) * 4 - max(0, z - 26) * 0.4)
        kind = "G"
    if x < -40 and z > 6:
        h = max(h, 7 + (n_h(x * 2, z) - 0.5) * 3)
        kind = "G"
    if r > 0.95 and kind == "G":
        h = max(h - 2, 4)
    d = math.hypot(x - VOLC[0], (z - VOLC[1]) * 1.15)
    if d < 17:
        cone = 31 - d * 1.05 + (n_h(x * 3, z * 3) - 0.5) * 2.0
        if d < 4.2:
            cone = 26 + (d / 4.2) * 1.5          # crater bowl
        if cone > h:
            h = cone
            kind = "V"
    return h, kind


# ------------------------------------------------------------------ terrain grid (4-stud cells)
CELL = 4
GX0, GX1 = -192, 192
GZ0, GZ1 = -176, 176
GY0, GY1 = -24, 104
NX, NZ = (GX1 - GX0) // CELL, (GZ1 - GZ0) // CELL
SEABED = -14.0

H = np.full((NX, NZ), SEABED)
K = np.full((NX, NZ), "W", dtype="<U1")
for i in range(NX):
    for k in range(NZ):
        xs, zs = GX0 + (i + 0.5) * CELL, GZ0 + (k + 0.5) * CELL
        res = raw_height(xs / B, zs / B)
        if res is None:
            continue
        H[i, k] = res[0] * B
        K[i, k] = res[1]


def cell_of(xs, zs):
    return int((xs - GX0) // CELL), int((zs - GZ0) // CELL)


def rect_cells(x0b, z0b, wb, db, margin=0.0):
    """Cells covered by a block-space rectangle (min corner, size)."""
    xa, xb_ = x0b * B - margin, (x0b + wb) * B + margin
    za, zb_ = z0b * B - margin, (z0b + db) * B + margin
    out = []
    for i in range(NX):
        xs = GX0 + (i + 0.5) * CELL
        if not xa <= xs <= xb_:
            continue
        for k in range(NZ):
            zs = GZ0 + (k + 0.5) * CELL
            if za <= zs <= zb_:
                out.append((i, k))
    return out


# building pads
PADS = []   # (cells, level)
for (x, z, w, d, *_rest) in HOUSES:
    PADS.append(rect_cells(x, z, w, d, 3))
for (x, z, s, _th) in TOWERS:
    PADS.append(rect_cells(x, z, s, s, 3))
PADS.append(rect_cells(*GREENHOUSE, 3))
PADS.append(rect_cells(*PLAZA, 1))
PADS.append(rect_cells(*TERRACE, 1))
PAD_LEVELS = []
for cells in PADS:
    land = [H[c] for c in cells if K[c] != "W"]
    lvl = max(round(sum(land) / len(land)), 9.0) if land else 9.0
    PAD_LEVELS.append(lvl)
    for c in cells:
        H[c] = lvl
        if K[c] in ("S", "W"):
            K[c] = "G"

# light smoothing: soft hills inland, sloping beaches, but keep grass cliffs at the coast sharp
land = K != "W"
pad_mask = np.zeros_like(land)
for cells in PADS:
    for c in cells:
        pad_mask[c] = True
grassy = np.isin(K, ["G", "V"])
near_grass_coast = np.zeros_like(land)
for di in (-1, 0, 1):
    for dk in (-1, 0, 1):
        sh = np.roll(np.roll(grassy, di, 0), dk, 1)
        near_grass_coast |= sh & ~land
        near_grass_coast |= grassy & ~np.roll(np.roll(land, di, 0), dk, 1)
blur = H.copy()
for _ in range(2):
    acc = np.zeros_like(blur)
    for di in (-1, 0, 1):
        for dk in (-1, 0, 1):
            acc += np.roll(np.roll(blur, di, 0), dk, 1) * (4 if di == dk == 0 else 1)
    blur = acc / 12
keep = near_grass_coast | pad_mask
H = np.where(keep, H, blur)
# sea cells that the blur raised next to beaches become shallow sand slopes
K = np.where((K == "W") & (H > SEABED + 2), "S", K)
for cells, lvl in zip(PADS, PAD_LEVELS):
    for c in cells:
        H[c] = lvl

# surface materials: paths, plaza, steep slopes, volcano detail
for poly in PATHS:
    for (ax, az), (bx, bz) in zip(poly, poly[1:]):
        n = int(max(abs(bx - ax), abs(bz - az)) * B / 2) + 1
        for t in range(n + 1):
            xs = (ax + (bx - ax) * t / n) * B
            zs = (az + (bz - az) * t / n) * B
            for dx in (-2, 2):
                for dz in (-2, 2):
                    c = cell_of(xs + dx, zs + dz)
                    if 0 <= c[0] < NX and 0 <= c[1] < NZ and K[c] == "G":
                        K[c] = "P"
for c in PADS[-2]:
    K[c] = "Z"                       # plaza paving
gx, gz = np.gradient(H, CELL)
slope = np.hypot(gx, gz)
K = np.where((K == "G") & (slope > 1.1) & ~pad_mask, "C", K)
for i in range(NX):
    for k in range(NZ):
        if K[i, k] != "V":
            continue
        xs, zs = GX0 + (i + 0.5) * CELL, GZ0 + (k + 0.5) * CELL
        xb, zb = xs / B, zs / B
        v = n_lava(xb, zb * 0.6)
        d = math.hypot(xb - VOLC[0], (zb - VOLC[1]) * 1.15)
        rivulet = (zb > VOLC[1]) and abs(xb - (VOLC[0] - 2) - math.sin(zb * 0.5)) < 0.7 and d < 14
        if v > 0.88 or (rivulet and d > 4):
            K[i, k] = "L"
        elif n_red(xb, zb) > 0.62 and d < 12:
            K[i, k] = "R"


def ground_at(xs, zs):
    """Bilinear terrain height at a stud position."""
    fx = (xs - GX0) / CELL - 0.5
    fz = (zs - GZ0) / CELL - 0.5
    i, k = int(math.floor(fx)), int(math.floor(fz))
    tx, tz = fx - i, fz - k
    i = min(max(i, 0), NX - 2)
    k = min(max(k, 0), NZ - 2)
    a = H[i, k] * (1 - tx) + H[i + 1, k] * tx
    b = H[i, k + 1] * (1 - tx) + H[i + 1, k + 1] * tx
    return a * (1 - tz) + b * tz


def kind_at(xs, zs):
    c = cell_of(xs, zs)
    if 0 <= c[0] < NX and 0 <= c[1] < NZ:
        return K[c]
    return "W"


# ------------------------------------------------------------------ buildings
def timber_box(f, W, WH, D, door_face, wall_col, windows=True, rows=1):
    """Walls body with a dark timber frame, windows and a door. Local origin at base centre."""
    f.add("B", (0, -1.0, 0), (W + 1.4, 4.0, D + 1.4), pick("found"))
    f.add("B", (0, 1 + WH / 2, 0), (W, WH, D), wall_col)
    t = 0.9
    top = 1 + WH
    for sx in (-1, 1):
        for sz in (-1, 1):
            f.add("B", (sx * W / 2, 1 + WH / 2, sz * D / 2), (t, WH, t), "frame")
    for y in (1 + t / 2, top - t / 2) + ((1 + WH / 2,) if WH >= 15 else ()):
        for sz in (-1, 1):
            f.add("B", (0, y, sz * D / 2), (W + t, t, t), "frame")
        for sx in (-1, 1):
            f.add("B", (sx * W / 2, y, 0), (t, t, D + t), "frame")
    # intermediate posts + windows on the long (x = +-W/2) faces
    for side_len, axis in ((D, "x"), (W, "z")):
        bays = max(2, round(side_len / 6))
        bay = side_len / bays
        for s in (-1, 1):
            for b in range(1, bays):
                pos = -side_len / 2 + b * bay
                p = (s * W / 2, 1 + WH / 2, pos) if axis == "x" else (pos, 1 + WH / 2, s * D / 2)
                sz_ = (t * 0.8, WH, t * 0.8)
                f.add("B", p, sz_, "frame")
            if not windows:
                continue
            for b in range(bays):
                centre = -side_len / 2 + (b + 0.5) * bay
                is_door_face = (axis == "z" and s == 1 and door_face == "zp") or (axis == "x" and s == -1 and door_face == "xn")
                if is_door_face and b == bays // 2:
                    continue
                for row in range(rows):
                    y = 1 + WH * (0.55 if rows == 1 else (0.32 + 0.4 * row))
                    if axis == "x":
                        f.add("B", (s * (W / 2 + 0.15), y, centre), (0.4, 3.2, min(2.8, bay - 1.6)), "window")
                    else:
                        f.add("B", (centre, y, s * (D / 2 + 0.15)), (min(2.8, bay - 1.6), 3.2, 0.4), "window")
    # door + lantern
    if door_face == "zp":
        f.add("B", (0, 1 + 3.5, D / 2 + 0.25), (4, 7, 0.5), "door")
        f.add("B", (3.2, 1 + 6, D / 2 + 0.6), (0.8, 1.2, 0.8), "lantern")
    else:
        f.add("B", (-W / 2 - 0.25, 1 + 3.5, 0), (0.5, 7, 4), "door")
        f.add("B", (-W / 2 - 0.6, 1 + 6, 3.2), (0.8, 1.2, 0.8), "lantern")
    return top


def gable_roof(f, W, D, top, pitch, kind, ov=2.0, thick=1.2, strip=3.0, gable_col="wall0"):
    """Two sloped slabs split into coloured strips (the teal-stripe motif) + wedge gables."""
    a = math.radians(pitch)
    hr = (W / 2) * math.tan(a)
    yr = top + hr
    hs = W / 2 + ov
    L = hs / math.cos(a)
    span = D + 2 * ov
    n = max(2, round(span / strip))
    sw = span / n
    for side in (-1, 1):
        mx = side * hs / 2
        my = yr - (hs / 2) * math.tan(a)
        nx, ny = side * math.sin(a), math.cos(a)
        cx, cy = mx - nx * thick / 2, my - ny * thick / 2
        R = rot_z(-pitch * side)
        prev = None
        for s in range(n):
            col = pick(kind, avoid=prev)
            prev = col
            f.add("B", (cx, cy, -span / 2 + (s + 0.5) * sw), (L, thick, sw), col, R)
    f.add("B", (0, yr + 0.1, 0), (1.4, 1.0, span + 0.4), "frame")
    for sz in (-1, 1):
        z = sz * (D / 2 - 0.5)
        f.add("W", (-W / 4, top + hr / 2, z), (1.0, hr, W / 2), gable_col, WEDGE_TO_PX)
        f.add("W", (W / 4, top + hr / 2, z), (1.0, hr, W / 2), gable_col, WEDGE_TO_NX)
        f.add("B", (0, top + hr / 2, sz * D / 2), (0.9, hr, 0.9), "frame")
    return yr


def house(xb, zb, wb, db, whb, axis, kind, level):
    Wx, Dz = wb * B, db * B
    centre = (xb * B + Wx / 2, level, zb * B + Dz / 2)
    if axis == "z":
        f, W, D, door = Frame(centre), Wx, Dz, "zp"
    else:
        f, W, D, door = Frame(centre, rot_y(90)), Dz, Wx, "xn"
    WH = whb * B
    top = timber_box(f, W, WH, D, door, pick("wall"))
    yr = gable_roof(f, W, D, top, rng.uniform(36, 42), kind)
    if rng.random() < 0.55:
        cx = W / 4 * rng.choice((-1, 1))
        f.add("B", (cx, (top + yr) / 2 + 2, D / 4), (2.6, yr - top + 4, 2.6), pick("found"))


def tower(xb, zb, sb, thb, level):
    S = sb * B
    f = Frame((xb * B + S / 2, level, zb * B + S / 2), rot_y(rng.choice((0, 90))))
    TH = thb * B
    top = timber_box(f, S, TH, S, "zp", pick("wall"), rows=2)
    # balcony ring
    for sz in (-1, 1):
        f.add("B", (0, top - 0.5, sz * (S / 2 + 1)), (S + 3, 1, 1.2), "frame")
        f.add("B", (sz * (S / 2 + 1), top - 0.5, 0), (1.2, 1, S + 0.6), "frame")
    yr = gable_roof(f, S, S, top, 60, "roof", ov=1.5, strip=2.5)
    sp = Frame(f.o + f.R @ np.array((0, yr + 3, 0)), f.R)
    sp.add("C", (0, 0, 0), (6, 0.8, 0.8), "frame", rot_z(90))


def greenhouse(level):
    xb, zb, wb, db = GREENHOUSE
    W, D = db * B, wb * B           # ridge along world x
    f = Frame((xb * B + wb * B / 2, level, zb * B + db * B / 2), rot_y(90))
    top = timber_box(f, W, 8, D, "xn", "wall1")
    gable_roof(f, W, D, top, 24, "glass", ov=1.0, thick=0.8, strip=4.0, gable_col="glass1")


def well(level):
    xb, zb, wb, db = PLAZA
    f = Frame(((xb + wb / 2) * B, level, (zb + db / 2) * B), rot_y(12))
    f.add("C", (0, 1.2, 0), (2.4, 7, 7), "found0", rot_z(90))
    f.add("C", (0, 2.5, 0), (0.3, 5.6, 5.6), "window", rot_z(90))
    for sx, sz in ((-1, -1), (1, 1), (-1, 1), (1, -1)):
        f.add("B", (sx * 2.8, 5, sz * 2.8), (0.8, 6, 0.8), "frame")
    gable_roof(f, 7, 7, 8, 35, "roof", ov=0.8, thick=0.8, strip=2.4, gable_col="wall0")


def terrace(level):
    xb, zb, wb, db = TERRACE
    for tier in range(3):
        x0 = (xb + tier * 2) * B
        x1 = (xb + wb - tier * 2) * B
        z0 = (zb + tier * 2) * B
        z1 = (zb + db - tier) * B
        WORLD.add("B", ((x0 + x1) / 2, level + tier * 2 + 0.5, (z0 + z1) / 2), (x1 - x0, 3, z1 - z0),
                  pick("sandstone"), rot_y(rng.uniform(-0.6, 0.6)))


for spec, lvl in zip(HOUSES, PAD_LEVELS):
    house(*spec, lvl)
for spec, lvl in zip(TOWERS, PAD_LEVELS[len(HOUSES):]):
    tower(*spec, lvl)
greenhouse(PAD_LEVELS[len(HOUSES) + len(TOWERS)])
well(PAD_LEVELS[-2])
terrace(PAD_LEVELS[-1])

# dock: planks with small jitter (no stamped copies) on round posts
DOCK_X = 25 * B + 1.5
z = 30 * B
while z < 45 * B:
    WORLD.add("B", (DOCK_X + rng.uniform(-0.15, 0.15), 1.6, z), (9 + rng.uniform(-0.3, 0.3), 0.7, 1.7),
              pick("dock"), rot_y(rng.uniform(-1.5, 1.5)))
    z += 1.85
for zz in np.arange(31 * B, 45 * B, 9):
    for sx in (-1, 1):
        WORLD.add("C", (DOCK_X + sx * 4.6, -2.5, zz), (9, 1.2, 1.2), "post", rot_z(90) @ rot_x(rng.uniform(-3, 3)))

# volcano: lava pool, ash spires (terrain balls), boulders
TBALLS = []   # (terrain material, x, y, z, radius)
vx, vz = VOLC[0] * B, VOLC[1] * B
crater_y = ground_at(vx, vz)
WORLD.add("C", (vx, crater_y + 1.0, vz), (1.5, 17, 17), "lava", rot_z(90))
for (sxb, szb, shb) in [(-6, -3, 9), (-3, -7, 12), (2, -8, 14), (7, -5, 10), (9, 1, 7), (-9, 2, 6)]:
    xs, zs = (VOLC[0] + sxb) * B, (VOLC[1] + szb) * B
    y = ground_at(xs, zs) - 2
    height = shb * B
    steps = int(height / 2.2)
    for s in range(steps):
        t = s / steps
        r = 4.2 * (1 - t) + 0.9
        TBALLS.append(("Slate", xs + math.sin(s * 0.7) * 0.6, y + s * 2.2, zs + math.cos(s * 0.5) * 0.6, r))
for (cxb, czb, n) in [(-30, 30, 5), (-18, 33, 3), (4, 34, 5), (16, 37, 3), (-36, 26, 3), (10, 31, 1)]:
    for _ in range(n):
        xs = (cxb + rng.uniform(-3, 3)) * B
        zs = (czb + rng.uniform(-2, 2)) * B
        if kind_at(xs, zs) == "W":
            continue
        r = rng.uniform(1.8, 4.2)
        TBALLS.append(("Limestone", xs, ground_at(xs, zs) + r * 0.3, zs, r))

# ------------------------------------------------------------------ trees
blocked = []   # (x0, z0, x1, z1) stud rects to keep clear
for (x, z, w, d, *_r) in HOUSES:
    blocked.append((x * B - 6, z * B - 6, (x + w) * B + 6, (z + d) * B + 6))
for (x, z, s, _t) in TOWERS:
    blocked.append((x * B - 5, z * B - 5, (x + s) * B + 5, (z + s) * B + 5))
for (x, z, w, d) in (GREENHOUSE, TERRACE, PLAZA):
    blocked.append((x * B - 5, z * B - 5, (x + w) * B + 5, (z + d) * B + 5))


def clear_spot(xs, zs):
    if kind_at(xs, zs) not in ("G", "C"):
        return False
    for (a, b, c, d) in blocked:
        if a <= xs <= c and b <= zs <= d:
            return False
    for dx in (-4, 0, 4):
        for dz in (-4, 0, 4):
            if kind_at(xs + dx, zs + dz) in ("P", "Z", "W", "S"):
                return False
    return True


def trunk(xs, base, zs, height, dia):
    tilt = rng.uniform(-3, 3)
    R = rot_y(rng.uniform(0, 360)) @ rot_x(tilt) @ rot_z(90)
    WORLD.add("C", (xs, base + height / 2, zs), (height, dia, dia), pick("trunk"), R)


def spruce(xs, zs, base):
    h = rng.uniform(26, 44)
    trunk(xs, base - 1, zs, h, 2.0)
    rmax = rng.uniform(5.5, 7.5)
    layers = int((h - 6) / 2.6)
    shade = pick("spruce")
    for i in range(layers):
        t = i / max(layers - 1, 1)
        r = rmax * (1 - t) ** 1.05 + 0.8
        y = base + 6 + i * 2.6
        col = shade if rng.random() < 0.7 else pick("spruce")
        WORLD.add("C", (xs + rng.uniform(-0.3, 0.3), y, zs + rng.uniform(-0.3, 0.3)), (3.0, 2 * r, 2 * r), col,
                  rot_y(rng.uniform(0, 360)) @ rot_z(90))
    WORLD.add("S", (xs, base + 6 + layers * 2.6, zs), (2.2, 2.2, 2.2), shade)


def oak(xs, zs, base):
    h = rng.uniform(9, 14)
    trunk(xs, base - 1, zs, h, 2.4)
    top = base + h
    shade = pick("oak")
    r0 = rng.uniform(6, 8)
    WORLD.add("S", (xs, top + 1, zs), (2 * r0,) * 3, shade)
    for j in range(rng.choice((3, 3, 5))):
        ang = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(3.8, 5.8)
        off = r0 * 0.75
        WORLD.add("S", (xs + math.cos(ang) * off, top + rng.uniform(-1.5, 2.5), zs + math.sin(ang) * off),
                  (2 * r,) * 3, shade if rng.random() < 0.6 else pick("oak"))


def tall_tree(xs, zs, base):
    h = rng.uniform(30, 42)
    trunk(xs, base - 1, zs, h, 1.6)
    shade = pick("oak")
    for j in range(3):
        ang = j * 2.1 + rng.uniform(-0.4, 0.4)
        r = rng.uniform(3.2, 4.8)
        WORLD.add("S", (xs + math.cos(ang) * 2.6, base + h + rng.uniform(-1, 1.5), zs + math.sin(ang) * 2.6), (2 * r,) * 3, shade)


placed = []
attempts = 0
while attempts < 12000 and len(placed) < 105:
    attempts += 1
    xs = rng.uniform(-60 * B, 60 * B)
    zs = rng.uniform(-48 * B, 44 * B)
    if not clear_spot(xs, zs):
        continue
    xb, zb = xs / B, zs / B
    edge = island_radius(xb, zb) > 0.55 or zb < -20 or xb < -38
    if not edge and rng.random() < 0.65:
        continue
    mind = 12 if edge else 15
    if any((xs - a) ** 2 + (zs - b) ** 2 < mind * mind for a, b in placed):
        continue
    placed.append((xs, zs))
    base = ground_at(xs, zs)
    roll = rng.random()
    if xb < -36 and roll < 0.35:
        tall_tree(xs, zs, base)
    elif roll < 0.5 or (zb < -15 and roll < 0.75):
        spruce(xs, zs, base)
    else:
        oak(xs, zs, base)

# clouds: clusters of balls out over the sea
for (cxb, cyb, czb, rx) in [(-95, 14, 30, 16), (-100, 18, -40, 14), (82, 15, 45, 14), (100, 20, -20, 18),
                            (-20, 24, -85, 20), (40, 12, 78, 14), (-72, 11, 72, 12), (62, 26, -80, 16)]:
    cx, cy, cz = cxb * B, cyb * B, czb * B
    for j in range(rng.randint(6, 9)):
        r = rng.uniform(6, 13)
        ox = rng.uniform(-rx, rx) * B * 0.55
        WORLD.add("S", (cx + ox, cy + rng.uniform(-1, 3) - (abs(ox) / (rx * B)) * 6, cz + rng.uniform(-6, 6)),
                  (2 * r,) * 3, "cloud0" if rng.random() < 0.6 else "cloud1")

# ------------------------------------------------------------------ encode
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def enc_h(h):
    q = int(round((h - GY0) * 4))
    q = min(max(q, 0), 4095)
    return B64[q // 64] + B64[q % 64]


rows = []
for k in range(NZ):
    rows.append("".join(enc_h(H[i, k]) + K[i, k] for i in range(NX)))
terrain_data = "\n".join(rows)


def num(v):
    v = round(float(v), 2)
    if v == int(v):
        return str(int(v))
    return f"{v:.2f}".rstrip("0")


part_lines = []
for shape, p, s, R, col in PARTS:
    if np.allclose(R, I3):
        rot = "I"
    else:
        rot = ",".join(num(v) for v in R.flatten())
    part_lines.append(f"{shape}|{num(p[0])},{num(p[1])},{num(p[2])}|{num(s[0])},{num(s[1])},{num(s[2])}|{rot}|{PAL_INDEX[col]}")
ball_lines = [f"{m},{num(x)},{num(y)},{num(z)},{num(r)}" for (m, x, y, z, r) in TBALLS]

pal_lua = ",\n".join(
    f'\t{{"{n}", Color3.fromRGB({c[0]}, {c[1]}, {c[2]}), Enum.Material.{m}, "{zn}"}}' for n, (c, m, zn) in PAL.items()
)

LUAU = r'''--!nocheck
-- Smooth Island builder (generated by generate_island.py - edit the generator, not this file).
-- Run once in Roblox Studio: paste into the Command Bar, or send through the Studio MCP
-- run_code tool. Builds smooth Terrain (ground, cliffs, beaches, volcano, sea),
-- Workspace.Map (houses, towers, trees, dock, clouds) and golden-hour lighting.

local GX0, GZ0, GY0, GY1 = @@GX0@@, @@GZ0@@, @@GY0@@, @@GY1@@
local CELL, NX, NZ = 4, @@NX@@, @@NZ@@

local PALETTE = {
@@PALETTE@@
}

local TERRAIN = [==[
@@TERRAIN@@
]==]

local BALLS = [==[
@@BALLS@@
]==]

local PARTS = [==[
@@PARTS@@
]==]

local CHS = game:GetService("ChangeHistoryService")
local Lighting = game:GetService("Lighting")
local T = workspace.Terrain
local rec = CHS:TryBeginRecording("SmoothIsland: build")
local M = Enum.Material

---------------------------------------------------------------- terrain colours
local colours = {
	[M.Grass] = Color3.fromRGB(102, 158, 62),
	[M.Sand] = Color3.fromRGB(228, 208, 152),
	[M.Sandstone] = Color3.fromRGB(172, 126, 76),   -- cliff faces
	[M.Basalt] = Color3.fromRGB(46, 42, 46),
	[M.CrackedLava] = Color3.fromRGB(222, 96, 36),
	[M.Rock] = Color3.fromRGB(128, 44, 34),          -- red volcanic patches
	[M.Slate] = Color3.fromRGB(150, 146, 140),       -- ash spires
	[M.Limestone] = Color3.fromRGB(228, 226, 216),   -- beach boulders
	[M.Ground] = Color3.fromRGB(150, 122, 84),       -- paths
	[M.Pavement] = Color3.fromRGB(222, 198, 126),    -- plaza
}
for mat, c in colours do
	T:SetMaterialColor(mat, c)
end
T.Decoration = true

---------------------------------------------------------------- sea
T:FillBlock(CFrame.new(0, -14, 0), Vector3.new(2048, 28, 2048), M.Water)
T:FillBlock(CFrame.new(0, -34, 0), Vector3.new(2048, 12, 2048), M.Sand)

---------------------------------------------------------------- island terrain
local B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
local val = {}
for i = 1, 64 do
	val[string.sub(B64, i, i)] = i - 1
end
local SURFACE = { G = M.Grass, S = M.Sand, P = M.Ground, Z = M.Pavement, C = M.Sandstone,
	V = M.Basalt, L = M.CrackedLava, R = M.Rock, W = M.Sand }
local DEEP = { G = M.Sandstone, P = M.Sandstone, Z = M.Sandstone, C = M.Sandstone, S = M.Sand, W = M.Sand,
	V = M.Basalt, L = M.Basalt, R = M.Basalt }

local heights, kinds = {}, {}
local rowIndex = 0
for row in string.gmatch(TERRAIN, "[^\n]+") do
	rowIndex += 1
	for i = 1, NX do
		local p = (i - 1) * 3 + 1
		local q = val[string.sub(row, p, p)] * 64 + val[string.sub(row, p + 1, p + 1)]
		local idx = (rowIndex - 1) * NX + i
		heights[idx] = q / 4 + GY0
		kinds[idx] = string.sub(row, p + 2, p + 2)
	end
end

local NY = (GY1 - GY0) / CELL
local region = Region3.new(Vector3.new(GX0, GY0, GZ0), Vector3.new(GX0 + NX * CELL, GY1, GZ0 + NZ * CELL))
local mats, occs = {}, {}
for i = 1, NX do
	local mi, oi = {}, {}
	mats[i], occs[i] = mi, oi
	for j = 1, NY do
		local my, oy = table.create(NZ), table.create(NZ)
		mi[j], oi[j] = my, oy
		local y0 = GY0 + (j - 1) * CELL
		for k = 1, NZ do
			local idx = (k - 1) * NX + i
			local h, kind = heights[idx], kinds[idx]
			local occ = math.clamp((h - y0) / CELL, 0, 1)
			if occ > 0.02 then
				my[k] = if y0 >= h - 6 then SURFACE[kind] else DEEP[kind]
				oy[k] = occ
			elseif y0 + CELL <= 0 then
				my[k] = M.Water
				oy[k] = 1
			else
				my[k] = M.Air
				oy[k] = 0
			end
		end
	end
	if i % 16 == 0 then
		task.wait()
	end
end
T:WriteVoxels(region, CELL, mats, occs)

for line in string.gmatch(BALLS, "[^\n]+") do
	local f = string.split(line, ",")
	T:FillBall(Vector3.new(tonumber(f[2]), tonumber(f[3]), tonumber(f[4])), tonumber(f[5]), M[f[1]])
end

---------------------------------------------------------------- parts
local old = workspace:FindFirstChild("Map")
if old then
	old:Destroy()
end
local map = Instance.new("Model")
map.Name = "Map"
local zones = {}
local function zone(name)
	local z = zones[name]
	if not z then
		z = Instance.new("Folder")
		z.Name = name
		z.Parent = map
		zones[name] = z
	end
	return z
end

local count = 0
for line in string.gmatch(PARTS, "[^\n]+") do
	local f = string.split(line, "|")
	local shape, p, s, r, c = f[1], string.split(f[2], ","), string.split(f[3], ","), f[4], PALETTE[tonumber(f[5])]
	local part
	if shape == "W" then
		part = Instance.new("WedgePart")
	else
		part = Instance.new("Part")
		if shape == "C" then
			part.Shape = Enum.PartType.Cylinder
		elseif shape == "S" then
			part.Shape = Enum.PartType.Ball
		end
	end
	part.Name = c[1]
	part.Anchored = true
	part.Size = Vector3.new(tonumber(s[1]), tonumber(s[2]), tonumber(s[3]))
	local x, y, z = tonumber(p[1]), tonumber(p[2]), tonumber(p[3])
	if r == "I" then
		part.CFrame = CFrame.new(x, y, z)
	else
		local m = string.split(r, ",")
		for i = 1, 9 do
			m[i] = tonumber(m[i])
		end
		part.CFrame = CFrame.new(x, y, z, m[1], m[2], m[3], m[4], m[5], m[6], m[7], m[8], m[9])
	end
	part.Color = c[2]
	part.Material = c[3]
	part.TopSurface = Enum.SurfaceType.Smooth
	part.BottomSurface = Enum.SurfaceType.Smooth
	local zn = c[4]
	if c[3] == M.Glass then
		part.Transparency = 0.3
	end
	if zn == "Clouds" then
		part.CanCollide = false
		part.CanTouch = false
		part.CanQuery = false
		part.CastShadow = false
		part.Transparency = 0.06
	elseif zn == "Trees" and c[3] ~= M.Wood then
		part.CanCollide = false
		part.CanTouch = false
		part.CanQuery = false
	end
	if c[1] == "lantern" then
		part.CanCollide = false
		local l = Instance.new("PointLight")
		l.Color = Color3.fromRGB(255, 190, 120)
		l.Range = 14
		l.Brightness = 1.2
		l.Parent = part
	elseif c[1] == "lava" then
		local l = Instance.new("PointLight")
		l.Color = Color3.fromRGB(255, 120, 40)
		l.Range = 40
		l.Brightness = 3
		l.Parent = part
		local smoke = Instance.new("Smoke")
		smoke.Color = Color3.fromRGB(120, 116, 112)
		smoke.Opacity = 0.18
		smoke.Size = 22
		smoke.RiseVelocity = 12
		smoke.Parent = part
	end
	part.Parent = zone(zn)
	count += 1
	if count % 800 == 0 then
		task.wait()
	end
end
map.Parent = workspace

---------------------------------------------------------------- water + lighting
T.WaterColor = Color3.fromRGB(28, 82, 132)
T.WaterTransparency = 0.4
T.WaterReflectance = 0.9
T.WaterWaveSize = 0.12
T.WaterWaveSpeed = 8

Lighting.Technology = Enum.Technology.Future
Lighting.ClockTime = 16.6
Lighting.GeographicLatitude = 25
Lighting.Brightness = 3
Lighting.ExposureCompensation = 0.1
Lighting.Ambient = Color3.fromRGB(40, 38, 48)
Lighting.OutdoorAmbient = Color3.fromRGB(128, 120, 128)
Lighting.EnvironmentDiffuseScale = 0.5
Lighting.EnvironmentSpecularScale = 0.7
Lighting.ShadowSoftness = 0.15
local function fx(class)
	local e = Lighting:FindFirstChildOfClass(class) or Instance.new(class)
	e.Parent = Lighting
	return e
end
local atm = fx("Atmosphere")
atm.Density = 0.28; atm.Offset = 0.15; atm.Haze = 1.2; atm.Glare = 0.5
atm.Color = Color3.fromRGB(255, 222, 186); atm.Decay = Color3.fromRGB(110, 130, 170)
local cc = fx("ColorCorrectionEffect")
cc.Contrast = 0.08; cc.Saturation = 0.12; cc.TintColor = Color3.fromRGB(255, 246, 232)
local bloom = fx("BloomEffect")
bloom.Intensity = 0.35; bloom.Size = 24; bloom.Threshold = 1.7
local rays = fx("SunRaysEffect")
rays.Intensity = 0.04; rays.Spread = 0.6

local spawn = workspace:FindFirstChildOfClass("SpawnLocation")
if spawn then
	spawn.CFrame = CFrame.new(-60, 12, 96)
end
local cam = workspace.CurrentCamera
if cam then
	cam.CFrame = CFrame.lookAt(Vector3.new(0, 230, 330), Vector3.new(0, 10, -10))
end

if rec then
	CHS:FinishRecording(rec, Enum.FinishRecordingOperation.Commit)
end
print(("SmoothIsland: terrain written, %d parts built (expected @@COUNT@@)"):format(count))
'''

repl = {
    "@@GX0@@": str(GX0), "@@GZ0@@": str(GZ0), "@@GY0@@": str(GY0), "@@GY1@@": str(GY1),
    "@@NX@@": str(NX), "@@NZ@@": str(NZ), "@@PALETTE@@": pal_lua, "@@TERRAIN@@": terrain_data,
    "@@BALLS@@": "\n".join(ball_lines), "@@PARTS@@": "\n".join(part_lines), "@@COUNT@@": str(len(PARTS)),
}
luau = LUAU
for a, b in repl.items():
    luau = luau.replace(a, b)
(OUT / "build_island.luau").write_text(luau)
print(f"terrain {NX}x{NZ} cells, {len(TBALLS)} terrain balls, {len(PARTS)} parts, {len(placed)} trees, "
      f"build_island.luau {len(luau) / 1024:.0f} KB")

ap = argparse.ArgumentParser()
ap.add_argument("--preview")
args = ap.parse_args()
if args.preview:
    TCOL = {"G": (102, 158, 62), "S": (228, 208, 152), "P": (150, 122, 84), "Z": (222, 198, 126), "C": (172, 126, 76),
            "V": (46, 42, 46), "L": (222, 96, 36), "R": (128, 44, 34), "W": (200, 190, 150)}
    Path(args.preview).write_text(json.dumps({
        "grid": {"x0": GX0, "z0": GZ0, "cell": CELL, "nx": NX, "nz": NZ,
                 "h": [round(float(v), 2) for v in H.T.flatten()],
                 "c": [TCOL[v] for v in K.T.flatten()]},
        "balls": [[m, x, y, z, r] for (m, x, y, z, r) in TBALLS],
        "palette": [[n, c, m] for n, (c, m, zn) in PAL.items()],
        "parts": [[s, [round(float(v), 2) for v in p], [round(float(v), 2) for v in sz],
                   [round(float(v), 4) for v in R.flatten()], PAL_INDEX[col] - 1] for (s, p, sz, R, col) in PARTS],
    }))
