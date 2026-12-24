"""The land around the building: dunes beside the house, a coast of hills behind it, islands on the horizon, a
village on the nearest of them, and boats between.

Hills are painted. After a terrain is built, fields of numbers decide where rock, meadow and sand lie on it, and
the triangles are cut along the line where a field changes its sign. So the borders are smooth on a coarse grid."""

import math
import random

import plants
from geom import add, cross, dot, lerp, mul, sub, unit
from mapkit import Face

DEEP = -260  # nobody sees ground that far under the water
# The corners of a box around every player and camera.
VIEW = [(x, y, z) for x in (-1500, 17500) for y in (-12000, 1200) for z in (0, 3000)]


# ---- Numbers ----

def noise(x, y, seed=0):
    """Smooth random value in -1..1 with features of size 1."""
    def corner(i, j):
        h = (i * 374761393 + j * 668265263 + seed * 2246822519) & 0xffffffff
        h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
        return ((h ^ (h >> 16)) & 0xffff) / 0x7fff - 1
    i, j = math.floor(x), math.floor(y)
    u, v = x - i, y - j
    u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
    return ((corner(i, j) * (1 - u) + corner(i + 1, j) * u) * (1 - v) +
            (corner(i, j + 1) * (1 - u) + corner(i + 1, j + 1) * u) * v)


def ridged(x, y, seed=0, octaves=4):
    """Noise with sharp crests in 0..1, like eroded hills."""
    total, weight, scale = 0.0, 0.5, 1.0
    for k in range(octaves):
        total += weight * (1 - abs(noise(x * scale, y * scale, seed + k)))
        weight, scale = weight * 0.5, scale * 2.1
    return total / (1 - 0.5 ** octaves)


def smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def steps(start, stop, count, growth=1.0):
    """Grid lines from start to stop, each interval `growth` times as wide as the one before."""
    widths = [growth ** i for i in range(count)]
    lines, at = [float(start)], 0.0
    for w in widths:
        at += w
        lines.append(start + (stop - start) * at / sum(widths))
    return lines


# ---- Painted ground ----

def dry_hills(p, n):
    """[(material, value)]: a later one covers the earlier ones where its value is above 0."""
    x, y, z = p
    rough = noise(x / 340, y / 340, 41)
    return (("meadow", noise(x / 1700, y / 1700, 42) + 0.45 * rough - 0.05),
            ("cliff", (0.80 - n[2]) * 6 + 0.45 * rough),
            ("earth", min((34 + 14 * rough - z) / 30, (n[2] - 0.93) * 14)))


def bare_hills(p, n):
    """The same from very far away."""
    return (("cliff", (0.80 - n[2]) * 6 + 0.45 * noise(p[0] / 340, p[1] / 340, 41)),)


def terrain(m, xs, ys, height, material, lm, layers=None):
    """Map.terrain, painted, without what lies deep in the water and without slopes that everybody sees from behind."""
    first = len(m.solids)
    m.terrain(xs, ys, height, material, lm=lm)
    for solid in m.solids[first:]:
        solid.faces = [f for f in solid.faces if max(p[2] for p in f.points) > DEEP and _in_sight(f.points)]
        if layers:
            solid.faces = [part for f in solid.faces for part in _painted(f, layers, material)]
    m.solids[first:] = [s for s in m.solids[first:] if s.faces]
    if layers:
        for name in {f.material for s in m.solids[first:] for f in s.faces}:
            m._material(name)


def _in_sight(points):
    normals = [cross(sub(b, points[0]), sub(c, points[0])) for b, c in zip(points[1:], points[2:])]
    return any(dot(n, sub(eye, points[0])) > 0 for n in normals for eye in VIEW)


def _painted(face, layers, ground):
    """The face, cut where the layers change. Halves are cut as they are drawn, along the diagonal from corner 0."""
    values = [dict(layers(p, n)) for p, n in zip(face.points, face.normals)]
    names = list(values[0])
    if all(len({v[k] > 0 for v in values}) == 1 for k in names):
        top = [k for k in names if values[0][k] > 0]
        face.material = top[-1] if top else ground
        return [face]
    done, corners = [], list(zip(face.points, face.uvs, face.normals, face.tangents, values))
    for i in range(1, len(corners) - 1):
        left = [([corners[0], corners[i], corners[i + 1]], ground)]
        for name in names:
            cut = []
            for polygon, material in left:
                over, under = _parted(polygon, name)
                cut += [(over, name)] * (len(over) > 2) + [(under, material)] * (len(under) > 2)
            left = cut
        for polygon, material in left:
            points, uvs, normals, tangents, _ = map(list, zip(*polygon))
            done.append(Face(points, material, face.lm, face.group, uvs, normals, tangents, rough=True))
    return done


def _parted(polygon, name):
    over, under = [], []
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        va, vb = a[4][name], b[4][name]
        (over if va > 0 else under).append(a)
        if (va > 0) != (vb > 0):
            if math.dist(a[0], b[0]) == 0:
                continue
            low, high, flip = (a, b, False) if a[0] <= b[0] else (b, a, True)  # the same point from both sides
            t = low[4][name] / (low[4][name] - high[4][name])
            t = min(max(t, 0.02), 0.98)
            middle = (lerp(low[0], high[0], t), lerp(low[1], high[1], t), unit(lerp(low[2], high[2], t)),
                      unit(lerp(low[3], high[3], t)), {k: low[4][k] + (high[4][k] - low[4][k]) * t for k in low[4]})
            over.append(middle)
            under.append(middle)
    return over, under


# ---- Shapes of land ----

def north(x, y):
    """The coast behind the house. It bends away to the east, with bays, cliffs and higher hills."""
    east = smooth((x - 6000) / 5000)
    bays = 160 * noise(x / 900, y / 900, 3) + 900 * east * (noise(x / 3100, 0.5, 6) + 0.1)
    inland = y - 340 - 0.35 * max(x - 6200, 0) - bays
    cliffs = east * smooth(1.5 * noise(x / 2300, 2.5, 8) + 0.5) * smooth(inland / 260)
    bluff = cliffs * (170 + 130 * noise(x / 700, y / 700, 9))
    hills = smooth((inland - 350) / 6500)
    crest = 0.62 * ridged(x / 5200, y / 5200, 11, 4) + 0.38 * ridged(x / 1900 + 5, y / 1900, 14, 2)
    return -1500 + 1536 * smooth((inland + 1900) / 1900) + bluff + 3300 * hills * crest ** 1.7


def south(x, y):
    """Dunes between the rooms and the pool, and a beach."""
    shore = y + 3700 + 420 * noise(x / 1300, 0.5, 5) + 0.10 * (x - 5000)
    dunes = 26 * noise(x / 420, y / 420, 9) + 46 * max(0, noise(x / 900, y / 760, 12)) * smooth((-y - 1000) / 900)
    return -1500 + 1534 * smooth((shore + 1900) / 1900) + dunes * smooth(shore / 900)


class Island:
    """A ridge standing in the sea. Coarse, for the far distance."""

    def __init__(self, center, half_length, half_width, height, yaw, seed, beach=0.0):
        self.center, self.a, self.b, self.height, self.yaw, self.seed, self.beach = \
            center, half_length, half_width, height, yaw, seed, beach

    def rise(self, x, y):
        """Height at a place in the island's own directions."""
        edge = 1 - math.hypot(x / self.a, y / self.b) - 0.13 * (1 + noise(x / 900, y / 900, self.seed)) - \
            0.05 * noise(x / 330, y / 330, self.seed + 1)
        body = 0.40 * smooth(edge * (5 - 3.6 * self.beach)) + 0.60 * smooth(edge * 1.5)
        crest = 0.15 + 0.85 * ridged(x / self.a * 2.6 + 7, y / self.a * 2.6 + 3, self.seed) ** 1.7
        return -900 + 900 * smooth(edge * 9 + 0.6) + self.height * body * crest

    def build(self, m, cells=(28, 14), lm=200, layers=bare_hills):
        with m.at((*self.center, 0), self.yaw):
            xs, ys = steps(-self.a, self.a, cells[0]), steps(-self.b, self.b, cells[1])
            terrain(m, xs, ys, self.rise, "scrub", lm, layers)

    def spot(self, x, y):
        """A place on the ground: from the island's own directions to the map's."""
        c, s = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        return (self.center[0] + x * c - y * s, self.center[1] + x * s + y * c, self.rise(x, y))


# ---- What grows and stands on it ----

def maquis(m, spots, dice, size=(38, 80), sides=5):
    """Bushes and low trees on the ground. spots: places (x, y, z)."""
    for at in spots:
        r = dice.uniform(*size)
        height, green = r * dice.uniform(0.8, 1.35), "leaf2" if dice.random() < 0.72 else "leaf"
        plants.bush(m, add(at, (0, 0, -0.1 * r)), r, height, green, dice, sides)


def scattered(height, area, spacing, dice, low=34, high=3000, steep=0.55, seed=50, share=0.12):
    """Places for plants: in groups, on dry ground that is not too steep."""
    (x0, x1), (y0, y1) = area
    found = []
    for i in range(int((x1 - x0) / spacing)):
        for j in range(int((y1 - y0) / spacing)):
            x, y = x0 + (i + dice.random()) * spacing, y0 + (j + dice.random()) * spacing
            if noise(x / 800, y / 800, seed) + 0.5 * noise(x / 260, y / 260, seed + 1) < share:
                continue
            z = height(x, y)
            if low < z < high and math.hypot(height(x + 40, y) - z, height(x, y + 40) - z) < 40 * steep:
                found.append((x, y, z))
    return found


HOUSES = ("white", "white", "white", "pink", "white", "white", "yellow", "white", "white", "blue", "white", "orange")


def village(m, ground, places, view, dice):
    """White cubes that climb a slope. ground(x, y) -> (x, y, z) on the map, places: [(x, y)] in its directions,
    view: heading in degrees that the doors and windows look to."""
    for i, (x, y) in enumerate(places):
        at = ground(x, y)
        low = min(ground(x + dx, y + dy)[2] for dx in (-80, 80) for dy in (-80, 80))
        wide, deep, tall = dice.uniform(120, 190), dice.uniform(110, 160), dice.choice((105, 120, 190, 205))
        with m.at((at[0], at[1], 0), view + dice.uniform(-9, 9)):
            _house(m, wide, deep, low - 30, at[2] + tall, HOUSES[i % len(HOUSES)], dice)


def _house(m, wide, deep, low, top, color, dice):
    """Its front looks along +x."""
    plain = dict(kind="detail", bevel=0, lm=32)
    m.box((-deep / 2, -wide / 2, low), (deep / 2, wide / 2, top), color, **plain)
    if dice.random() < 0.6:
        side = dice.choice((-1, 1))
        y0, y1 = sorted((side * wide * 0.08, side * (wide / 2 - 8)))
        m.box((-deep / 2 + 10, y0, top - 1), (deep * dice.uniform(0.05, 0.3), y1, top + 85), "white", **plain)
    front, floors, windows = deep / 2 + 1.5, max(1, int((top - low - 40) // 100)), []
    for floor in range(min(floors, 3)):
        z = top - 70 - 95 * floor
        for y in (-0.22, 0.22):
            if dice.random() < 0.8:
                y0, y1 = y * wide - 13, y * wide + 13
                pane = ((front, y0, z), (front, y1, z), (front, y1, z + 40), (front, y0, z + 40))
                windows.append((pane, (1.0, 0.0, 0.0)))
    plants.leaves(m, windows, "dark", lm=32)


def church(m, at, yaw, size=1.0, solid=False):
    """A white church with a blue dome and two bells over its door. solid: a player can walk into it."""
    s, plain = size, dict(kind="solid" if solid else "detail", bevel=0, lm=8 if solid else 24)
    with m.at(at, yaw):
        m.box((-170 * s, -80 * s, -120), (90 * s, 80 * s, 190 * s), "white", **plain)
        m.column((-60 * s, 0, 188 * s), 76 * s, 60 * s, "white", sides=12, **plain)
        dome(m, (-60 * s, 0, 247 * s), 80 * s, "blue")
        for y0, y1, z0, z1 in ((-80, -46, 0, 360), (46, 80, 0, 360), (-46, 46, 0, 250), (-46, 46, 330, 360),
                               (-7, 7, 250, 330), (-40, 40, 360, 420), (-12, 12, 420, 450)):
            m.box((90 * s, y0 * s, z0 * s - (120 if z0 == 0 else 0)), (122 * s, y1 * s, z1 * s), "white", **plain)
        m.detail_box((121 * s, -30 * s, -93), (124 * s, 30 * s, 96 * s), "white", bevel=0, lm=16)
        m.detail_box((121 * s, -24 * s, -90), (126 * s, 24 * s, 90 * s), "blue", bevel=0, lm=16)
        for y in (-27, 27) if solid else ():
            bell(m, (106 * s, y * s, 276 * s), 15 * s)


def bell(m, at, radius):
    profile = ((0.8, 0), (1.0, 0), (0.78, 0.4), (0.6, 1.3), (0.25, 1.75), (0.08, 3.7))
    plants.turned(m, at, [(radius * r, radius * up) for r, up in profile], "gold", 8, lm=8)


def dome(m, at, radius, material, sides=14, rows=4, lm=10):
    """Half a sphere with a small knob."""
    angles = [math.pi / 2 * 0.97 * i / rows for i in range(rows + 1)]
    plants.turned(m, at, [(radius * math.cos(a), radius * math.sin(a)) for a in angles], material, sides, lm)
    plants.ball(m, add(at, (0, 0, radius * 1.06)), radius * 0.09, "white", sides=8, rows=4)


def lighthouse(m, at, height=620):
    x, y, z = at
    for material, *profile in (
            ("white", (62, -60), (41, height)), ("scarlet", (54.5, 0.40 * height), (49, 0.57 * height)),
            ("white", (60, height), (60, height + 12)), ("dark", (27, height + 11), (27, height + 67)),
            ("scarlet", (40, height + 66), (4, height + 100))):
        plants.turned(m, at, profile, material, 14, lm=24)
    m.detail_box((x - 190, y - 70, z - 90), (x - 50, y + 70, z + 100), "white", bevel=0, lm=24)
    m.detail_box((x - 200, y - 80, z + 100), (x - 45, y + 80, z + 112), "earth", bevel=0, lm=24)


def sailboat(m, at, yaw, size=1.0, sail="white", hull="white"):
    """A small yacht under sail, bow towards +x. The wind comes from its right side."""
    def spot(x, y, z):
        return (x * size, y * size, z * size)
    with m.at(at, yaw):
        _hull(m, size, hull, rail=False)
        m.detail_box(spot(-70, -17, 24), spot(20, 17, 41), "white", bevel=0, lm=32)
        m.detail_box(spot(-50, -17.6, 29), spot(8, 17.6, 36), "dark", bevel=0, lm=64)
        m.tube([spot(40, 0, 20), spot(40, 0, 420)], 2.6 * size, "oak", sides=5)
        for foot, clew, head, belly in (((36, 0, 62), (-116, 26, 56), (39, 0, 410), 20),
                                        ((150, 0, 42), (50, 24, 50), (44, 0, 350), 14)):
            grid = []
            for i in range(5):
                t = i / 4
                luff, leech, full = lerp(foot, head, t), lerp(clew, head, t), belly * (1 - t * 0.8)
                grid.append([spot(*add(lerp(luff, leech, u), (0, full * math.sin(math.pi * u), 0)))
                             for u in (0, 0.33, 0.67, 1)])
            normals = plants.skin(m, grid, sail, lm=24)
            behind = [[add(p, mul(n, -1.5)) for p, n in zip(*rows)][::-1] for rows in zip(grid, normals)]
            plants.skin(m, behind, sail, lm=24)  # its other side, clear of the first so that light reaches both


def rowboat(m, at, yaw, size=0.62, hull="blue"):
    """An open fishing boat with thwarts and oars."""
    with m.at(at, yaw):
        _hull(m, size, hull, deck=9)
        for x in (-70, -5, 60):
            w = (40 - abs(x) * 0.12) * size
            m.detail_box((x * size - 6, -w, 23 * size), (x * size + 6, w, 23 * size + 2.5), "oak", bevel=0)
        for s in (-1, 1):
            m.tube([(-80 * size, s * 14 * size, 27 * size), (90 * size, s * 22 * size, 30 * size)], 1.5, "oak", sides=5)


SECTION = ((1, 1), (0.95, 0.5), (0.6, 0.12), (0, 0), (-0.6, 0.12), (-0.95, 0.5), (-1, 1))  # of a hull: width, height


def _hull(m, size, material, deck=26, rail=True):
    """A slender hull, with a white rail if it is seen from near. deck: height of what closes it above."""
    rings, rim = [], []
    for k in range(9):
        t = k / 8
        x = (t - 0.5) * 320 * size
        wide = (5 + 40 * math.sin(math.pi * min(1, 0.16 + 0.9 * t) ** 1.25) ** 0.8) * size
        edge, keel = (26 + 20 * (2 * t - 1) ** 2 + 9 * t) * size, (-22 + 26 * abs(2 * t - 1) ** 3) * size
        rings.append([(x, wide * u, keel + (edge - keel) * v) for u, v in SECTION])
        rim.append((x, wide, edge))
    plants.skin(m, [ring[::-1] for ring in rings], material, lm=12)
    floor = [min(deck * size, z - 1) for _, _, z in rim]
    inner = [[(x, -w * 0.94, z), (x, -w * 0.8, low), (x, w * 0.8, low), (x, w * 0.94, z)]
             for (x, w, z), low in zip(rim, floor)]
    plants.skin(m, inner, "oak", lm=12)
    for s in (-1, 1) if rail else ():
        m.tube([(x, s * w, z) for x, w, z in rim], 1.8 * size, "white", sides=4)
