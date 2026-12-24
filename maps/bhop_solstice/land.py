"""The coast around the sanctuary: a weathered headland behind it, rocks at its feet, stacks out at sea.

All rock is one kind of sheet. It follows an outline at sea level, rises from the bed in beds of stone that
break into blocks and step back towards the top, and closes with uneven ground.
"""

import functools
import math
from dataclasses import replace

from mapkit import spline
from plan import FINISH, ORCHESTRA, SUN

TINTS = (1.0, 0.86, 1.12)  # of the beds
WET = 34                         # height up to which the sea darkens the rock


def smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return a + (b - a) * t


@functools.cache
def chance(*key):
    """A fixed random value in -1..1 for some whole numbers."""
    h = 0
    for k in key:
        h = ((h ^ (k & 0xffffffff)) * 0x9E3779B1 + 0x7F4A7C15) & 0xffffffff
        h ^= h >> 15
    h = (h * 0x85EBCA6B) & 0xffffffff
    return ((h ^ (h >> 13)) & 0xffff) / 0x7fff - 1


def noise(x, y, z=0.0, seed=0):
    """Smooth random value in -1..1 with features of size 1."""
    i, j, k = math.floor(x), math.floor(y), math.floor(z)
    u, v, w = (t * t * (3 - 2 * t) for t in (x - i, y - j, z - k))
    flat = [mix(mix(chance(seed, i, j, n), chance(seed, i + 1, j, n), u),
                mix(chance(seed, i, j + 1, n), chance(seed, i + 1, j + 1, n), u), v) for n in (k, k + 1)]
    return mix(flat[0], flat[1], w)


def materials(m):
    for k, tint in enumerate(TINTS):
        m.material(f"rock{k}", "rock", color=(1.10 * tint, 0.95 * tint, 0.78 * tint), normal=1.5, variation=0)
    m.material("wet", "rock", color=(0.42, 0.40, 0.36), roughness=0.5, normal=1.5, variation=0)
    m.material("scrub", "rock", color=(0.62, 0.50, 0.30), normal=1.5, variation=0)


class Rock:
    """The shape of the stone. size: height of its beds, by which everything else scales. lean: how far it steps
    back per unit of height. around: length of a closed outline."""

    def __init__(self, size, seed, lean, around=0.0):
        self.size, self.seed, self.lean, self.around = size, seed, lean, around

    def bed(self, x, y, z):
        """Number of the bed at a point, and how far up in it."""
        s = self.size
        q = (z + 0.7 * s * noise(x / (6 * s), y / (6 * s), z / (4 * s), self.seed) +
             0.6 * s * noise(0.5, 0.5, z / (2.3 * s), self.seed + 6) + 0.04 * (x - y)) / s
        return math.floor(q), q - math.floor(q)

    def block(self, bed, s):
        """How far the block at distance s along the outline stands out of its bed."""
        width, wrap = self.size * (1.15 + 0.35 * chance(self.seed, bed, 7)), 1 << 30
        if self.around:
            wrap = max(3, round(self.around / width))
            width = self.around / wrap
        at = s / width + 0.5 * chance(self.seed, bed, 3)
        k, f = math.floor(at), at - math.floor(at)
        return mix(chance(self.seed, bed, k % wrap), chance(self.seed, bed, (k + 1) % wrap), smooth((f - 0.36) / 0.28))

    def out(self, x, y, z, s):
        """How far the rock reaches out over the point (x, y) of the outline at height z."""
        size, seed = self.size, self.seed
        bed, up = self.bed(x, y, z)
        ledge = smooth((up - 0.70) / 0.30)
        block = mix(self.block(bed, s), self.block(bed + 1, s), ledge)
        big = noise(x / (5 * size), y / (5 * size), z / (12 * size), seed + 1)
        cut = 1 - abs(noise(x / (3.1 * size), y / (3.1 * size), z / (9 * size), seed + 2))
        rough = noise(x / (0.6 * size), y / (0.6 * size), z / (0.45 * size), seed + 3)
        worn = 0.16 * smooth(1 - abs(up - 0.08) / 0.14)  # the soft foot of every bed
        return size * (2.1 * big - 1.5 * smooth((cut - 0.74) / 0.26) + 0.34 * block + 0.14 * rough - worn
                       - self.lean * (bed + ledge))


def sheet(m, rock, outline, top, foot, cell, inland=0.0, rise=0.2, center=None, lm=24):
    """Rock from `foot` up along `outline` [(x, y), ...] with the land to the left, and then either `inland` units
    back over the top or, for a closed outline, to its center. top(s): height of the edge, s from 0 to 1."""
    marks = [0.0]
    for a, b in zip(outline, outline[1:]):
        marks.append(marks[-1] + math.dist(a, b))
    total, last = marks[-1], len(outline) - 1
    facing = []
    for i in range(last + 1):
        before, after = ((i - 1) % last, (i + 1) % last) if center else (max(i - 1, 0), min(i + 1, last))
        dx, dy = outline[after][0] - outline[before][0], outline[after][1] - outline[before][1]
        facing.append((dy / math.hypot(dx, dy), -dx / math.hypot(dx, dy)))
    if center:
        inland = math.dist(outline[0], center)
    highest = max(top(s / total) for s in marks)
    rows, over = max(4, round((highest - foot) / cell)), max(3, round(inland / (3.6 * cell)))
    index = {s: i for i, s in enumerate(marks)}
    lines = [foot + (highest - foot) * j / rows for j in range(rows + 1)] + \
        [highest + inland * (j / over) ** 1.6 for j in range(1, over + 1)]  # the ground is seen from far off
    beds = {}

    def spot(s, t):
        i = index[s]
        (x, y), (nx, ny), crown = outline[i], facing[i], top(s / total)
        z = min(foot + (t - foot) * (crown - foot) / (highest - foot), crown)
        beds[s, t] = rock.bed(x, y, z)[0]
        out, behind = rock.out(x, y, z, s % total), max(t - highest, 0.0)
        x, y = x + nx * out, y + ny * out
        if center:
            x, y = (mix(a, b, 0.98 * behind / inland) for a, b in zip((x, y), center))
        else:
            x, y = x - nx * behind, y - ny * behind
        near = rock.size * smooth(behind / rock.size)
        z += rise * behind + near * noise(x / (2.2 * rock.size), y / (2.2 * rock.size), 0, rock.seed + 5)
        return x, y, z + 0.2 * (rock.size - near) * rock.block(99, s % total) * smooth((t - foot) / (highest - foot))

    first = len(m.solids)
    m.terrain(marks, lines, spot, "rock0", lm=lm)
    for solid in m.solids[first:]:
        solid.faces = [replace(f, material="wet" if f.points[0][2] < WET else
                               "scrub" if f.uvs[0][1] > highest + cell and not center else
                               f"rock{beds[f.uvs[0]] % len(TINTS)}") for f in solid.faces]


def stack(m, center, radius, height, seed, size=None, cell=None, foot=-160):
    """A rock that stands alone in the sea."""
    size = size or min(radius / 2.2, height / 3.5)
    cell = cell or size / 4
    count = max(16, round(2 * math.pi * radius / cell))
    outline = []
    for i in range(count + 1):
        a = 2 * math.pi * (i % count) / count
        x, y = math.cos(a), math.sin(a)
        r = radius * (1 + 0.34 * noise(1.3 * x, 1.3 * y, 0.5, seed) + 0.14 * noise(3.1 * x, 3.1 * y, 0.5, seed + 1))
        outline.append((center[0] + r * x, center[1] + r * y))
    rock = Rock(size, seed, 0.6 * radius / height, sum(map(math.dist, outline, outline[1:])))
    sheet(m, rock, outline, lambda s: height * (0.86 + 0.25 * noise(5 * abs(s - 0.5), 0.5, 0, seed)), foot, cell,
          center=center, lm=max(12, cell / 1.6))


def headland(s):
    """Height of the edge of the cliff."""
    ends = smooth(s / 0.16) * smooth((1 - s) / 0.14)
    return 260 + ends * (1750 + 420 * noise(s * 7, 0.5, 0, 3) + 190 * noise(s * 23, 0.5, 0, 4))


def ledge(s):
    """Height of the rocks at the foot of the terrace and the hall."""
    return 20 + 260 * smooth(noise(s * 13, 0.5, 0, 6) + 0.45) * smooth(s / 0.05) * smooth((1 - s) / 0.05)


def seabed(x, y):
    """Shallow around the buildings, and falling off towards the open sea."""
    away = max(-1300 - x, -2200 - y, x - 9400, y - 7900, 0.0)
    ahead = min(max(0.687 * (1620 - x) + 0.727 * (6000 - y), 0.0), 8200.0)  # along the causeway
    away = min(away, max(math.hypot(1620 - 0.687 * ahead - x, 6000 - 0.727 * ahead - y) - 1000, 0.0))
    return -146 + 10 * noise(x / 500, y / 500, 0, 9) - 620 * smooth(away / 4200)


def build(m, foot):
    materials(m)
    m.box((-1200, -2000, foot - 32), (9200, 7700, foot), "dark", lm=128)  # what the buildings stand on
    with m.at((*ORCHESTRA, 0), SUN):
        m.box((2560, -760, foot - 48), (FINISH + 1100, 760, foot - 32), "dark", lm=128)
    path = spline([(x, y, 0.0) for x, y in (
        (-300, 12300), (500, 10000), (1700, 8650), (3300, 7900), (5400, 7760), (7600, 7820), (8900, 7720),
        (9330, 7000), (9240, 4800), (9200, 2600), (9500, 700), (10600, -1300), (12600, -2500))], step=38)
    sheet(m, Rock(230, 4, 0.22), [p[:2] for p in path], headland, foot, 38, inland=1500, rise=0.5)
    path = spline([(x, y, 0.0) for x, y in (
        (2900, 7100), (3600, 6990), (5200, 7060), (6700, 6960), (7330, 6500), (7290, 4600), (7350, 2700),
        (7300, 1900), (7560, 1500))], step=27)
    sheet(m, Rock(84, 11, 0.3), [p[:2] for p in path], ledge, foot, 26, inland=420, rise=0.35, lm=16)
    for i, (x, y, radius, high) in enumerate((  # around the feet of the buildings
            (-420, -620, 190, 150), (-350, 60, 120, 60), (460, -760, 150, 90), (180, -900, 110, 46),
            (3560, 820, 170, 120), (5350, 860, 130, 70), (3250, 3000, 130, 80), (1150, 3650, 90, 36))):
        stack(m, (x, y), radius, high, seed=60 + i, size=70, cell=24, foot=foot)
    for i, (x, y, radius, high) in enumerate((  # near enough to have details
            (-3100, 6900, 420, 1150), (-2350, 7750, 250, 560), (-5400, 1900, 460, 1350), (-6300, 2700, 280, 600),
            (-1300, 9700, 470, 1000), (3700, -1500, 330, 760), (6100, -2300, 520, 1300), (4400, -2300, 190, 330))):
        stack(m, (x, y), radius, high, seed=20 + i, foot=foot, cell=42)
    for i, (x, y, radius, high) in enumerate((  # silhouettes
            (-9800, 4600, 900, 1900), (-12500, -3000, 1250, 2500), (-5600, -9600, 1000, 2100),
            (3000, -10500, 1200, 1900), (10500, -9000, 1500, 2600), (-15000, 8500, 1800, 2700), (-17500, -11500, 1700, 2900))):
        stack(m, (x, y), radius, high, seed=40 + i, foot=foot, cell=140)
    lines = [-15000, -11000, -8000, -6200, *range(-5000, 10001, 500), 11500, 14000]
    m.terrain(lines, lines, seabed, "wet", lm=200)
