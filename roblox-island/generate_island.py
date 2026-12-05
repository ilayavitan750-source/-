#!/usr/bin/env python3
"""Voxel island generator -> Roblox Luau build script.

Builds a blocky island village (teal-roof timber houses, towers, a small
volcano, beaches, cliffs, spruce/oak forest, dock, blocky clouds) on a voxel
grid, greedy-merges equal blocks into as few Parts as possible, and writes:

  build_island.luau   run once in Roblox Studio (Command Bar or Studio MCP run_code)
  parts.json          same data, used by the local preview renderer

Units: 1 voxel = BLOCK studs (3 by default, so a door is 2 blocks = 6 studs).
Axes: x east, y up, z south (the beaches face +z).
"""
import json
import math
import random
from pathlib import Path

import numpy as np

BLOCK = 3            # studs per voxel
SEED = 7
OUT = Path(__file__).resolve().parent

rng = random.Random(SEED)

# ---------------------------------------------------------------- palette
# name -> (rgb, Roblox material). Shade variants are separate entries so the
# block look survives greedy merging.
PALETTE = {}


def pal(name, rgb, mat):
    PALETTE[name] = (len(PALETTE) + 1, rgb, mat)


for i, c in enumerate([(98, 153, 58), (110, 166, 62), (88, 140, 52), (122, 172, 70)]):
    pal(f"grass{i}", c, "Grass")
for i, c in enumerate([(226, 205, 150), (235, 216, 163), (214, 192, 138)]):
    pal(f"sand{i}", c, "Sand")
for i, c in enumerate([(176, 128, 76), (160, 114, 66), (190, 142, 88), (146, 104, 60)]):
    pal(f"cliff{i}", c, "Wood")          # stripped-log cliff faces
for i, c in enumerate([(92, 88, 82), (110, 106, 98)]):
    pal(f"stone{i}", c, "Cobblestone")
for i, c in enumerate([(205, 178, 128), (196, 168, 118), (214, 188, 140)]):
    pal(f"plank{i}", c, "WoodPlanks")    # house walls
pal("frame", (74, 52, 36), "Wood")       # dark timber posts / beams
pal("door", (92, 62, 40), "WoodPlanks")
pal("window", (54, 70, 84), "Glass")
for i, c in enumerate([(52, 150, 140), (40, 120, 140), (70, 168, 150), (34, 104, 120), (88, 156, 168)]):
    pal(f"roof{i}", c, "Slate")          # teal glazed roofs (signature motif)
for i, c in enumerate([(150, 52, 44), (128, 40, 38), (168, 66, 52)]):
    pal(f"redroof{i}", c, "Slate")
for i, c in enumerate([(120, 180, 210), (92, 150, 196), (140, 196, 222)]):
    pal(f"glass{i}", c, "Glass")         # greenhouse roof
for i, c in enumerate([(222, 196, 120), (210, 182, 106), (232, 208, 136)]):
    pal(f"sandstone{i}", c, "Sandstone")
for i, c in enumerate([(122, 92, 60), (110, 82, 54)]):
    pal(f"trunk{i}", c, "Wood")
for i, c in enumerate([(46, 96, 50), (38, 84, 44), (56, 108, 58)]):
    pal(f"spruce{i}", c, "Grass")
for i, c in enumerate([(92, 150, 54), (80, 136, 48), (108, 162, 66)]):
    pal(f"oak{i}", c, "Grass")
for i, c in enumerate([(46, 42, 46), (60, 54, 56), (36, 34, 38)]):
    pal(f"basalt{i}", c, "Basalt")
for i, c in enumerate([(140, 42, 32), (118, 34, 30), (176, 62, 36)]):
    pal(f"netherrack{i}", c, "Rock")
pal("magma", (214, 96, 34), "CrackedLava")
pal("lava", (255, 120, 30), "Neon")       # the single strong accent
for i, c in enumerate([(150, 146, 140), (172, 166, 158), (128, 124, 120)]):
    pal(f"ash{i}", c, "Slate")
for i, c in enumerate([(232, 230, 222), (210, 208, 200), (190, 188, 182)]):
    pal(f"rock{i}", c, "Limestone")       # beach boulders
pal("path0", (150, 124, 86), "Ground")
pal("path1", (138, 114, 80), "Ground")
for i, c in enumerate([(152, 112, 70), (138, 100, 62)]):
    pal(f"dock{i}", c, "WoodPlanks")
pal("cloud0", (250, 250, 252), "SmoothPlastic")
pal("cloud1", (236, 238, 244), "SmoothPlastic")
pal("lantern", (255, 200, 120), "Neon")
pal("filler", (120, 90, 60), "Ground")    # hidden interior blocks

ID = {k: v[0] for k, v in PALETTE.items()}
NAMES = {v[0]: k for k, v in PALETTE.items()}

# ---------------------------------------------------------------- grid
X0, X1 = -64, 64
Z0, Z1 = -50, 50
Y0, Y1 = -4, 64
SX, SY, SZ = X1 - X0, Y1 - Y0, Z1 - Z0
grid = np.zeros((SX, SY, SZ), dtype=np.uint8)


def setv(x, y, z, name, overwrite=True):
    i, j, k = x - X0, y - Y0, z - Z0
    if 0 <= i < SX and 0 <= j < SY and 0 <= k < SZ:
        if overwrite or grid[i, j, k] == 0:
            grid[i, j, k] = ID[name]


def getv(x, y, z):
    i, j, k = x - X0, y - Y0, z - Z0
    if 0 <= i < SX and 0 <= j < SY and 0 <= k < SZ:
        return int(grid[i, j, k])
    return 0


def pick(prefix, n=None):
    opts = [k for k in PALETTE if k.startswith(prefix) and k[len(prefix):].isdigit()]
    return rng.choice(opts)


# ---------------------------------------------------------------- noise
def value_noise(seed, scale):
    r = random.Random(seed)
    table = {}

    def lattice(ix, iz):
        key = (ix, iz)
        if key not in table:
            table[key] = r.random()
        return table[key]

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
n_shade = value_noise(4, 3)
n_lava = value_noise(5, 3)

# ---------------------------------------------------------------- island shape
VOLC = (14, -30)


def island_radius(x, z):
    """>1 outside, <1 inside, wobbly coastline."""
    ang = math.atan2(z, x)
    wob = 0.10 * (n_edge(math.cos(ang) * 40 + 80, math.sin(ang) * 40 + 80) - 0.5) \
        + 0.05 * (n_edge2(x + 100, z + 100) - 0.5)
    e = 2.6
    return (abs(x) / 55.0) ** e + (abs(z) / (39.0 if z > 0 else 41.0)) ** e - wob


heights = {}
surface = {}   # (x,z) -> 'grass' | 'sand' | 'path' | 'volcano'
for x in range(X0, X1):
    for z in range(Z0, Z1):
        r = island_radius(x, z)
        if r > 1.0:
            continue
        # base plateau rising toward the back and the left
        h = 10.0 + (-z) * 0.1 + (-x) * 0.02 + (n_h(x, z) - 0.5) * 4
        if z < -18:
            h += 3
        if x < -38:
            h += 2.5
        # front lowlands
        if z > 16:
            h = max(h - (z - 16) * 0.3, 4)
        kind = "grass"
        # beaches: front-left and front-centre lobes
        bl = ((x + 24) / 15) ** 2 + ((z - 33) / 7) ** 2
        bc = ((x - 8) / 18) ** 2 + ((z - 36) / 6) ** 2
        if bl < 1 or bc < 1 or (r > 0.86 and z > 22 and -40 < x < 30):
            h = 1 if min(bl, bc) < 0.55 or r > 0.93 else 2
            kind = "sand"
        # right-front grass cliffs stay tall
        if x > 32 and z > 8:
            h = max(h, 8 + (n_h(x * 2, z * 2) - 0.5) * 4 - max(0, z - 26) * 0.4)
            kind = "grass"
        # left-front grassy cliff
        if x < -40 and z > 6:
            h = max(h, 7 + (n_h(x * 2, z) - 0.5) * 3)
            kind = "grass"
        # coastline drop
        if r > 0.95 and kind == "grass":
            h = max(h - 2, 4)   # small grassy ledge at the cliff foot
        # volcano
        d = math.hypot(x - VOLC[0], (z - VOLC[1]) * 1.15)
        if d < 17:
            cone = 31 - d * 1.05 + (n_h(x * 3, z * 3) - 0.5) * 2.5
            if d < 3.6:
                cone = 27
            if cone > h:
                h = cone
                kind = "volcano"
        heights[(x, z)] = max(int(round(h)), 1)
        surface[(x, z)] = kind

# cove / inlet between the two beaches
for x in range(-8, 0):
    for z in range(30, 45):
        if (x + 4) ** 2 / 9 + (z - 40) ** 2 / 40 < 1:
            heights.pop((x, z), None)
            surface.pop((x, z), None)


def flatten(x0, z0, x1, z1, h, kind="grass", feather=2):
    """Level a pad for a building; neighbouring cells blend toward it."""
    for x in range(x0 - feather, x1 + feather + 1):
        for z in range(z0 - feather, z1 + feather + 1):
            if (x, z) not in heights:
                continue
            inside = x0 <= x <= x1 and z0 <= z <= z1
            if inside:
                heights[(x, z)] = h
                if surface[(x, z)] != "volcano":
                    surface[(x, z)] = kind
            else:
                cur = heights[(x, z)]
                if abs(cur - h) > 2:
                    heights[(x, z)] = h + (2 if cur > h else -1)


# ---------------------------------------------------------------- buildings
# (x, z, width_x, depth_z, wall_h, ridge_axis, roof_kind)
HOUSES = [
    # big front houses by the cove
    (-13, 17, 9, 11, 4, "z", "roof"),
    (-2, 21, 9, 9, 4, "z", "roof"),
    # left cluster
    (-30, 2, 8, 7, 4, "x", "roof"),
    (-24, -8, 7, 9, 4, "z", "roof"),
    (-36, -14, 7, 7, 3, "x", "roof"),
    (-29, 13, 7, 6, 3, "x", "roof"),
    # centre
    (-14, -4, 9, 7, 4, "x", "roof"),
    (-10, -15, 7, 8, 4, "z", "redroof"),
    (-2, -10, 7, 7, 3, "x", "roof"),
    (-16, 6, 7, 6, 3, "x", "roof"),
    # right cluster
    (19, 9, 8, 9, 4, "z", "roof"),
    (29, -4, 7, 7, 4, "x", "roof"),
    (26, 21, 7, 6, 3, "x", "roof"),
    (38, -22, 7, 7, 3, "z", "roof"),
    (9, 14, 7, 7, 3, "x", "roof"),
    (30, -16, 6, 6, 3, "x", "redroof"),
    # back
    (-14, -27, 7, 7, 3, "x", "roof"),
    (-2, -24, 6, 6, 3, "z", "redroof"),
]
TOWERS = [  # (x, z, size, height)
    (-34, -27, 5, 10),
    (-46, -7, 5, 9),
    (44, -9, 5, 10),
    (-4, -32, 5, 8),
    (34, 6, 5, 7),
]
GREENHOUSE = (6, -16, 15, 9)      # x, z, w, d  (blue glass roof)
TERRACE = (38, 2, 10, 9)          # sandstone stepped plaza
PLAZA = (0, 0, 9, 9)              # sandstone square in the middle

pads = []
for (x, z, w, d, wh, ax, rk) in HOUSES:
    pads.append((x, z, x + w - 1, z + d - 1))
for (x, z, s, th) in TOWERS:
    pads.append((x, z, x + s - 1, z + s - 1))
pads.append((GREENHOUSE[0], GREENHOUSE[1], GREENHOUSE[0] + GREENHOUSE[2] - 1, GREENHOUSE[1] + GREENHOUSE[3] - 1))


def pad_height(x0, z0, x1, z1):
    vals = [heights[(x, z)] for x in range(x0, x1 + 1) for z in range(z0, z1 + 1) if (x, z) in heights]
    if not vals:
        return 5
    return int(round(sum(vals) / len(vals)))


pad_levels = []
for p in pads:
    h = max(pad_height(*p), 3)
    flatten(*p, h)
    pad_levels.append(h)

# plaza + terrace (sandstone surface)
flatten(PLAZA[0], PLAZA[1], PLAZA[0] + PLAZA[2] - 1, PLAZA[1] + PLAZA[3] - 1,
        pad_height(PLAZA[0], PLAZA[1], PLAZA[0] + PLAZA[2] - 1, PLAZA[1] + PLAZA[3] - 1), "plaza")
flatten(TERRACE[0], TERRACE[1], TERRACE[0] + TERRACE[2] - 1, TERRACE[1] + TERRACE[3] - 1,
        pad_height(TERRACE[0], TERRACE[1], TERRACE[0] + TERRACE[2] - 1, TERRACE[1] + TERRACE[3] - 1), "plaza")


# paths: polylines of cells -> surface 'path'
def path(points, width=1):
    for (ax, az), (bx, bz) in zip(points, points[1:]):
        n = max(abs(bx - ax), abs(bz - az))
        for t in range(n + 1):
            cx = round(ax + (bx - ax) * t / max(n, 1))
            cz = round(az + (bz - az) * t / max(n, 1))
            for dx in range(-width + 1, width + 1):
                for dz in range(-width + 1, width + 1):
                    c = (cx + dx, cz + dz)
                    if surface.get(c) == "grass":
                        surface[c] = "path"


path([(-6, 34), (-6, 26), (-4, 10), (2, 4), (12, 2), (24, 2), (36, 4)])
path([(2, 4), (-8, 2), (-22, 0), (-34, -6), (-40, -10)])
path([(4, 0), (0, -12), (-6, -22), (-8, -28)])
path([(12, 2), (14, 18), (20, 26), (24, 32)])
path([(-22, 0), (-24, 12), (-22, 24)])

# ---------------------------------------------------------------- terrain voxels
for (x, z), h in heights.items():
    kind = surface[(x, z)]
    # vertical striping on cliffs: shade fixed per column
    col_shade = f"cliff{rng.randrange(4)}"
    for y in range(Y0, h):
        top = y == h - 1
        if kind == "sand":
            name = pick("sand") if top else ("sand1" if y > -2 else "stone0")
        elif kind == "volcano":
            v = n_lava(x * 1.0, z * 1.0 + y * 0.6)
            if v > 0.74:
                name = "magma" if v > 0.9 else pick("netherrack")
            elif v > 0.66 and y > 16:
                name = pick("netherrack")
            else:
                name = pick("basalt")
        elif kind == "plaza":
            name = pick("sandstone") if top else col_shade
        else:
            if top:
                if kind == "path":
                    name = pick("path")
                else:
                    s = n_shade(x, z)
                    name = "grass0" if s < 0.35 else "grass1" if s < 0.6 else "grass2" if s < 0.8 else "grass3"
            elif y >= 1:
                name = col_shade
            else:
                name = "sand1" if y > -2 else "stone0"
        setv(x, y, z, name)

# volcano crater lava + smoke spires
for x in range(VOLC[0] - 4, VOLC[0] + 5):
    for z in range(VOLC[1] - 4, VOLC[1] + 5):
        if math.hypot(x - VOLC[0], (z - VOLC[1]) * 1.15) < 3.3:
            for y in range(24, 27):
                setv(x, y, z, "lava" if y == 26 else "magma")
# lava rivulets down the front face
for sx in (VOLC[0] - 2, VOLC[0] + 3):
    for step in range(0, 14):
        z = VOLC[1] + 4 + step
        x = sx + (1 if step % 5 == 4 else 0) * (1 if sx > VOLC[0] else -1)
        h = heights.get((x, z))
        if h and surface.get((x, z)) == "volcano":
            setv(x, h - 1, z, "magma")


def spire(x, z, base, height):
    for y in range(base, base + height):
        t = (y - base) / height
        r = 1 if t < 0.55 else 0
        for dx in range(-r, r + 1):
            for dz in range(-r, r + 1):
                if r and abs(dx) + abs(dz) == 2 and rng.random() < 0.6:
                    continue
                setv(x + dx, y, z + dz, pick("ash"))


for (sx, sz, sh) in [(VOLC[0] - 6, VOLC[1] - 3, 9), (VOLC[0] - 3, VOLC[1] - 7, 12),
                     (VOLC[0] + 2, VOLC[1] - 8, 14), (VOLC[0] + 7, VOLC[1] - 5, 10),
                     (VOLC[0] + 9, VOLC[1] + 1, 7), (VOLC[0] - 9, VOLC[1] + 2, 6)]:
    base = heights.get((sx, sz), 18)
    spire(sx, sz, base, sh)


# ---------------------------------------------------------------- house builder
def walls(x0, z0, w, d, base, wh, door_side):
    for y in range(base, base + wh):
        for x in range(x0, x0 + w):
            for z in range(z0, z0 + d):
                edge_x = x in (x0, x0 + w - 1)
                edge_z = z in (z0, z0 + d - 1)
                if not (edge_x or edge_z):
                    continue
                corner = edge_x and edge_z
                ly = y - base
                if corner or ly == wh - 1:
                    name = "frame"
                elif ly == 0:
                    name = "stone1" if rng.random() < 0.5 else "stone0"
                else:
                    along = (z - z0) if edge_x else (x - x0)
                    span = d if edge_x else w
                    mid = span // 2
                    is_door = (door_side == "s" and z == z0 + d - 1 and x == x0 + mid and ly in (1, 2)) or \
                              (door_side == "n" and z == z0 and x == x0 + mid and ly in (1, 2)) or \
                              (door_side == "e" and x == x0 + w - 1 and z == z0 + mid and ly in (1, 2)) or \
                              (door_side == "w" and x == x0 and z == z0 + mid and ly in (1, 2))
                    if is_door:
                        name = "door"
                    elif along % 3 == 0:
                        name = "frame"            # timber posts every 3
                    elif ly in (1, 2) and wh >= 4 and along % 3 == 2 and ly == 2:
                        name = "window"
                    elif ly == 2 and along % 3 == 1:
                        name = "window"
                    else:
                        name = pick("plank")
                setv(x, y, z, name)
        # floor
    for x in range(x0 + 1, x0 + w - 1):
        for z in range(z0 + 1, z0 + d - 1):
            setv(x, base - 1, z, "plank1")


def gable_roof(x0, z0, w, d, y0, axis, kind):
    """Stepped gable roof of cubes; stripes vary along the ridge."""
    if axis == "z":   # ridge runs along z, slopes face east/west
        across0, across1 = x0 - 1, x0 + w
        along0, along1 = z0 - 1, z0 + d
    else:
        across0, across1 = z0 - 1, z0 + d
        along0, along1 = x0 - 1, x0 + w
    stripes = {a: pick(kind) for a in range(along0, along1 + 1)}
    layer = 0
    lo, hi = across0, across1
    while lo <= hi:
        y = y0 + layer
        for a in range(along0, along1 + 1):
            for c in (lo, hi) if hi - lo > 1 else range(lo, hi + 1):
                name = stripes[a] if rng.random() > 0.12 else pick(kind)
                if axis == "z":
                    setv(c, y, a, name)
                else:
                    setv(a, y, c, name)
            # gable end infill
            if lo + 1 <= hi - 1 and layer > 0:
                for c in range(lo + 1, hi):
                    for a2 in (along0 + 1, along1 - 1):
                        nm = "frame" if (c - lo) % 3 == 0 else pick("plank")
                        if axis == "z":
                            setv(c, y, a2, nm)
                        else:
                            setv(a2, y, c, nm)
        lo += 1
        hi -= 1
        layer += 1
    # ridge cap
    return y0 + layer


def house(x0, z0, w, d, wh, axis, kind, base):
    door = rng.choice(["s", "e", "w"]) if z0 < 20 else "s"
    walls(x0, z0, w, d, base, wh, door)
    gable_roof(x0, z0, w, d, base + wh, axis, kind)
    # chimney on some houses
    if rng.random() < 0.5:
        cx = x0 + (1 if rng.random() < 0.5 else w - 2)
        cz = z0 + d // 2
        for y in range(base + wh, base + wh + (w // 2) + 3):
            setv(cx, y, cz, "stone0" if y % 2 else "stone1")
    # lantern by the door
    lx, lz = (x0 + w // 2 + 1, z0 + d) if door == "s" else (x0 - 1, z0 + d // 2 + 1) if door == "w" else (x0 + w, z0 + d // 2 + 1)
    setv(lx, base + 2, lz, "lantern", overwrite=False)


def tower(x0, z0, s, th, base):
    walls(x0, z0, s, s, base, th, "s")
    # balcony ring
    for x in range(x0 - 1, x0 + s + 1):
        for z in range(z0 - 1, z0 + s + 1):
            if x in (x0 - 1, x0 + s) or z in (z0 - 1, z0 + s):
                setv(x, base + th - 1, z, "frame")
    # pyramid roof
    y = base + th
    lo = -1
    hi = s
    stripes = {}
    while lo <= hi:
        for x in range(x0 + lo, x0 + hi + 1):
            for z in range(z0 + lo, z0 + hi + 1):
                if x in (x0 + lo, x0 + hi) or z in (z0 + lo, z0 + hi):
                    k = (x - z) % 5
                    stripes.setdefault(k, pick("roof"))
                    setv(x, y, z, stripes[k])
        lo += 1
        hi -= 1
        y += 1
    # spire
    for yy in range(y, y + 3):
        setv(x0 + s // 2, yy, z0 + s // 2, "frame")


for (hx, hz, w, d, wh, ax, rk), lvl in zip(HOUSES, pad_levels[:len(HOUSES)]):
    house(hx, hz, w, d, wh, ax, rk, lvl)
for (tx, tz, s, th), lvl in zip(TOWERS, pad_levels[len(HOUSES):len(HOUSES) + len(TOWERS)]):
    tower(tx, tz, s, th, lvl)

# greenhouse: low walls, big blue glass shed roof
gx, gz, gw, gd = GREENHOUSE
glvl = pad_levels[-1]
walls(gx, gz, gw, gd, glvl, 3, "s")
for x in range(gx - 1, gx + gw + 1):
    stripe = pick("glass")
    for i, z in enumerate(range(gz - 1, gz + gd + 1)):
        y = glvl + 3 + min(i, gd + 1 - i) // 2
        setv(x, y, z, "frame" if (x - gx) % 4 == 0 else stripe)

# sandstone terrace steps (right side) — three stepped tiers
tx, tz, tw, td = TERRACE
tl = heights.get((tx + tw // 2, tz + td // 2), 6)
for tier in range(3):
    for x in range(tx + tier * 2, tx + tw - tier * 2):
        for z in range(tz + tier * 2, tz + td - tier):
            setv(x, tl + tier, z, pick("sandstone"))

# plaza fountain-ish well
px, pz = PLAZA[0] + PLAZA[2] // 2, PLAZA[1] + PLAZA[3] // 2
pl = heights.get((px, pz), 6)
for dx in range(-1, 2):
    for dz in range(-1, 2):
        if dx or dz:
            setv(px + dx, pl, pz + dz, "stone1")
for y in (pl + 1, pl + 2):
    for dx, dz in [(-1, -1), (1, 1), (-1, 1), (1, -1)]:
        setv(px + dx, y, pz + dz, "frame")
for dx in range(-1, 2):
    for dz in range(-1, 2):
        setv(px + dx, pl + 3, pz + dz, pick("roof"))

# dock
for z in range(32, 46):
    for x in (24, 25, 26):
        setv(x, 0, z, "dock0" if (z + x) % 2 else "dock1")
    if z % 4 == 0:
        for x in (23, 27):
            for y in range(-3, 1):
                setv(x, y, z, "frame")


# ---------------------------------------------------------------- vegetation
def occupied(x, z, y0, y1, r=1):
    for dx in range(-r, r + 1):
        for dz in range(-r, r + 1):
            for y in range(y0, y1):
                if getv(x + dx, y, z + dz):
                    return True
    return False


def spruce(x, z, base, h):
    shade = pick("spruce")
    for y in range(base, base + h):
        setv(x, y, z, pick("trunk"))
    radii = []
    r = 1
    for i in range(h - 2):
        radii.append(r)
        r = r + 1 if r < 3 and i % 2 == 0 else max(1, r - 1)
    radii = list(reversed(sorted(radii)))
    # irregular layered cone
    for i, rr in enumerate(radii):
        y = base + 2 + i
        rr = max(0, min(rr, 3 - i * 3 // max(len(radii), 1) + (1 if i % 2 == 0 else 0)))
        for dx in range(-rr, rr + 1):
            for dz in range(-rr, rr + 1):
                if dx * dx + dz * dz <= rr * rr + 0.5 and not (dx == 0 and dz == 0):
                    if rng.random() < 0.92:
                        setv(x + dx, y, z + dz, shade if rng.random() < 0.8 else pick("spruce"), overwrite=False)
    for y in range(base + h, base + h + 2):
        setv(x, y, z, shade)


def oak(x, z, base, h, r):
    for y in range(base, base + h):
        setv(x, y, z, pick("trunk"))
    cy = base + h
    shade = pick("oak")
    for dx in range(-r, r + 1):
        for dz in range(-r, r + 1):
            for dy in range(-1, r):
                d = (dx * dx + dz * dz) / (r * r) + (dy * dy) / ((r - 0.5) ** 2)
                if d <= 1.05 and rng.random() < 0.93:
                    setv(x + dx, cy + dy, z + dz, shade if rng.random() < 0.75 else pick("oak"), overwrite=False)


def tall_tree(x, z, base, h):
    for y in range(base, base + h):
        setv(x, y, z, pick("trunk"))
    cy = base + h
    shade = pick("oak")
    for dx in range(-2, 3):
        for dz in range(-2, 3):
            if abs(dx) + abs(dz) <= 3:
                setv(x + dx, cy, z + dz, shade, overwrite=False)
            if abs(dx) + abs(dz) <= 1:
                setv(x + dx, cy + 1, z + dz, shade, overwrite=False)
    for dx, dz in [(-3, 0), (3, 0), (0, -3), (0, 3)]:
        setv(x + dx, cy - 1, z + dz, shade, overwrite=False)


def ground(x, z):
    h = heights.get((x, z))
    if h is None or surface[(x, z)] not in ("grass",):
        return None
    return h


# Poisson-ish scatter: denser at the island rim and the back ridge
placed = []


def far_enough(x, z, d):
    return all((x - a) ** 2 + (z - b) ** 2 >= d * d for a, b in placed)


attempts = 0
while attempts < 9000 and len(placed) < 105:
    attempts += 1
    x = rng.randint(X0 + 4, X1 - 4)
    z = rng.randint(Z0 + 4, Z1 - 4)
    g = ground(x, z)
    if g is None:
        continue
    r = island_radius(x, z)
    edge = r > 0.55 or z < -20 or x < -38
    if not edge and rng.random() < 0.65:
        continue
    if not far_enough(x, z, 4 if edge else 5):
        continue
    if occupied(x, z, g, g + 6, 2):
        continue
    placed.append((x, z))
    roll = rng.random()
    if x < -36 and roll < 0.35:
        tall_tree(x, z, g, rng.randint(9, 14))
    elif roll < 0.5 or (z < -15 and roll < 0.75):
        spruce(x, z, g, rng.randint(9, 16))
    else:
        oak(x, z, g, rng.randint(4, 6), rng.choice([2, 3, 3]))

# beach boulders (odd clusters)
for (cx, cz, n) in [(-30, 30, 5), (-18, 33, 3), (4, 34, 5), (16, 37, 3), (-36, 26, 3), (10, 31, 1)]:
    for _ in range(n):
        x = cx + rng.randint(-3, 3)
        z = cz + rng.randint(-2, 2)
        h = heights.get((x, z))
        if h is None:
            continue
        sx, sz, sy = rng.randint(1, 2), rng.randint(1, 2), rng.randint(1, 2)
        nm = pick("rock")
        for dx in range(sx):
            for dz in range(sz):
                for dy in range(sy):
                    setv(x + dx, h + dy, z + dz, nm if rng.random() < 0.7 else pick("rock"), overwrite=False)

# blocky clouds over the sea
for (cx, cy, cz, rx, rz) in [(-95, 14, 30, 16, 7), (-100, 18, -40, 14, 6), (80, 15, 45, 14, 6),
                             (100, 20, -20, 18, 8), (-20, 22, -85, 20, 7), (40, 13, 75, 14, 5),
                             (-70, 12, 70, 12, 5), (60, 24, -80, 16, 7)]:
    pass  # clouds are placed outside the voxel grid; handled below

# ---------------------------------------------------------------- hide interior
solid = grid > 0
inner = solid.copy()
inner[1:-1, 1:-1, 1:-1] &= solid[:-2, 1:-1, 1:-1] & solid[2:, 1:-1, 1:-1] & solid[1:-1, :-2, 1:-1] \
    & solid[1:-1, 2:, 1:-1] & solid[1:-1, 1:-1, :-2] & solid[1:-1, 1:-1, 2:]
inner[0, :, :] = inner[-1, :, :] = False
inner[:, 0, :] = inner[:, -1, :] = False
inner[:, :, 0] = inner[:, :, -1] = False
# Only collapse terrain-type interiors (keeps houses/trees untouched).
terrain_ids = np.array([ID[k] for k in PALETTE if k.startswith(("cliff", "sand", "stone", "basalt", "netherrack", "grass", "magma", "path", "sandstone"))])
inner &= np.isin(grid, terrain_ids)
grid[inner] = ID["filler"]


# ---------------------------------------------------------------- greedy merge
def greedy(g):
    g = g.copy()
    boxes = []
    sx, sy, sz = g.shape
    for j in range(sy):
        for k in range(sz):
            for i in range(sx):
                v = g[i, j, k]
                if v == 0:
                    continue
                # extend x
                i1 = i + 1
                while i1 < sx and g[i1, j, k] == v:
                    i1 += 1
                # extend z
                k1 = k + 1
                while k1 < sz and np.all(g[i:i1, j, k1] == v):
                    k1 += 1
                # extend y
                j1 = j + 1
                while j1 < sy and np.all(g[i:i1, j1, k:k1] == v):
                    j1 += 1
                g[i:i1, j:j1, k:k1] = 0
                boxes.append((i, j, k, i1 - i, j1 - j, k1 - k, int(v)))
    return boxes


boxes = greedy(grid)

# clouds (outside the grid, merged by hand into slabs)
cloud_boxes = []
for (cx, cy, cz, rx, rz) in [(-95, 14, 30, 16, 7), (-100, 18, -40, 14, 6), (82, 15, 45, 14, 6),
                             (100, 20, -20, 18, 8), (-20, 24, -85, 20, 7), (40, 12, 78, 14, 5),
                             (-72, 11, 72, 12, 5), (62, 26, -80, 16, 7)]:
    for layer in range(3):
        w = rx - layer * rng.randint(3, 5)
        d = rz - layer * 2
        if w < 2 or d < 2:
            break
        for _ in range(3):
            ox = rng.randint(-rx // 3, rx // 3)
            oz = rng.randint(-1, 1)
            ww = max(2, w - rng.randint(0, 6))
            cloud_boxes.append((cx + ox - ww // 2 - X0, cy + layer - Y0, cz + oz - d // 2 - Z0, ww, 1 + (layer == 0), d,
                                ID["cloud0"] if rng.random() < 0.6 else ID["cloud1"]))

all_boxes = boxes + cloud_boxes
print("voxels:", int((grid > 0).sum()), "parts:", len(all_boxes))

# ---------------------------------------------------------------- outputs
parts = []
for (i, j, k, w, h, d, v) in all_boxes:
    # centre in studs; voxel (X0,Y0,Z0) has its min corner at (X0,Y0,Z0)*BLOCK
    cx = (i + X0 + w / 2) * BLOCK
    cy = (j + Y0 + h / 2) * BLOCK
    cz = (k + Z0 + d / 2) * BLOCK
    parts.append([cx, cy, cz, w * BLOCK, h * BLOCK, d * BLOCK, v])

pal_list = [None] * (len(PALETTE) + 1)
for name, (pid, rgb, mat) in PALETTE.items():
    pal_list[pid] = [name, rgb, mat]

(OUT / "parts.json").write_text(json.dumps({"block": BLOCK, "palette": pal_list, "parts": parts}))


def fmt(v):
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}"


# Group parts into zones for a tidy Explorer.
def zone_of(name):
    if name.startswith(("grass", "sand", "cliff", "path", "filler", "stone")):
        return "Terrain"
    if name.startswith(("basalt", "netherrack", "magma", "lava", "ash")):
        return "Volcano"
    if name.startswith(("trunk", "spruce", "oak")):
        return "Trees"
    if name.startswith("cloud"):
        return "Clouds"
    if name.startswith("rock"):
        return "Rocks"
    if name.startswith("dock"):
        return "Dock"
    return "Village"


lines = []
for p in parts:
    lines.append(",".join(fmt(v) for v in p))
data = "\n".join(lines)

pal_lua = ",\n".join(
    f'\t[{pid}] = {{"{name}", Color3.fromRGB({rgb[0]}, {rgb[1]}, {rgb[2]}), Enum.Material.{mat}, "{zone_of(name)}"}}'
    for name, (pid, rgb, mat) in PALETTE.items()
)

template = (OUT / "build_template.luau").read_text()
luau = template.replace("--@@PALETTE@@", pal_lua).replace("@@DATA@@", data) \
    .replace("@@COUNT@@", str(len(parts))).replace("@@BLOCK@@", str(BLOCK))
(OUT / "build_island.luau").write_text(luau)
print("wrote", OUT / "build_island.luau", f"{len(luau) / 1024:.0f} KB")
