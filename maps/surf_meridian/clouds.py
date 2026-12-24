"""The sea of clouds: a grid of heights for everything players come close to, and banks of cumulus in rings
around it, one behind the other in the haze. They have no texture: clouds have no skin.

Heights are around 0. Along the last run the clouds lie low and flat in the mist. Hills with an outline would
read as snow there. The rings are low in front of the afterglow and tower over the horizon everywhere else.
"""

import bisect
import math

import numpy as np

CENTER = (0, -4000)  # of the course
FINE = (3400, 22900), (-15800, -8300)     # where players skim the clouds
MEDIUM = (-20000, 25000), (-21000, 12500)
REACH = (-90000, 100000), (-90000, 90000)
STEPS = (85, 225, 9000)  # between grid lines: fine, medium, widest
GLOW = math.radians(-3)
COLOR, DEPTH = (0.86, 0.85, 0.90), (0.02, 0.02, 0.036)  # what the light finds, and what shines through
SEAM = math.radians(230)  # where the rings begin and end
# Rings of cumulus: distance from CENTER, height in front of the glow and opposite it, seed, share of their
# light that gets through the haze, light of the haze itself.
RINGS = ((31000, 900, 3000, 21, 0.55, (0.05, 0.05, 0.085)),
         (46000, 1500, 7200, 34, 0.40, (0.07, 0.067, 0.11)),
         (68000, 2600, 12500, 47, 0.28, (0.088, 0.082, 0.13)))


def _hash(i, j, seed):
    h = (i * 374761393 + j * 668265263 + seed * 2246822519) & 0xffffffff
    h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
    return h ^ (h >> 16)


def domes(points, size, seed, steep=0.5):
    """0 between the domes, up to 1 on top of them. points: (x, y) for domes on a plane, (x, y, z) for
    balls in space."""
    scaled = [p / size for p in points]
    cells = [np.floor(p).astype(np.int64) for p in scaled]
    best = np.zeros_like(scaled[0])
    for step in np.ndindex(*(3,) * len(points)):
        cell = [c + s - 1 for c, s in zip(cells, step)]
        h = _hash(cell[0], cell[1] + 7919 * (cell[2] if len(cell) > 2 else 0), seed)
        away = sum((p - c - 0.12 - 0.76 * (h >> 6 * k & 63) / 63) ** 2
                   for k, (p, c) in enumerate(zip(scaled, cell)))
        reach = 0.62 + 0.40 * (h >> 18 & 63) / 63
        inside = np.maximum(1 - away / (reach * reach), 0)
        best = np.maximum(best, inside ** steep * (0.4 + 0.6 * (h >> 24 & 255) / 255))
    return best


def smooth(v, lo, hi):
    t = np.clip((v - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def _lines(fine, medium, reach):
    out = list(np.linspace(*fine, round((fine[1] - fine[0]) / STEPS[0]) + 1))
    for limit, end, sign in ((medium, reach, 1), (medium, reach, -1)):
        at = 1 if sign > 0 else 0
        step, side = STEPS[1], out[-1] if sign > 0 else out[0]
        grown = []
        while sign * (end[at] - side) > 0:
            if sign * (limit[at] - side) <= 0:
                step = min(step * 1.2, STEPS[2])
            side += sign * step
            grown.append(side)
        out = out + grown if sign > 0 else grown[::-1] + out
    return [float(v) for v in out]


def grid():
    return _lines(FINE[0], MEDIUM[0], REACH[0]), _lines(FINE[1], MEDIUM[1], REACH[1])


def texel(x, y):
    """Size of a lightmap texel: small where players come close."""
    away = math.dist((x, y), CENTER)
    return 64 if away < 24000 else 64 * (away / 24000) ** 2


def surface(xs, ys, valley):
    """A function (x, y) -> (x, y, z), exact on the lines of the grid. valley: points (x, y) along the
    last run."""
    x, y = np.meshgrid(xs, ys, indexing="ij")
    # Bend the coordinates so that nothing lines up, and stretch them along the wind.
    u = x + 520 * np.sin(y / 1900 + 1.3) + 260 * np.sin(x / 1300 + y / 2100)
    v = y + 420 * np.sin(x / 2300 + 0.4) + 260 * np.sin(y / 1100 - x / 2700)
    u, v = 0.62 * (0.94 * u + 0.34 * v), 0.94 * v - 0.34 * u
    away = np.hypot(x - CENTER[0], y - CENTER[1])
    gap = np.min([np.hypot(x - p[0], y - p[1]) for p in valley], 0)
    low = 1 - smooth(gap, 1200, 7500)

    # The large shapes, as heights.
    swell = domes((u, v), 7600, 1, 0.9)
    big = domes((u, v), 3400, 2, 0.7)
    z = 420 * swell + 560 * big * (0.25 + 0.75 * swell)
    z = z * (1 - 0.88 * low)
    z -= 800 - 280 * low
    z = z * (1 - smooth(away, 26000, 34000)) - 700 * smooth(away, 26000, 34000)

    # Balls that swell out of them, larger ones first. They stand away from the surface, also sideways.
    points = [x, y, z]
    close = smooth(x, FINE[0][0] - 600, FINE[0][0] + 600) * (1 - smooth(x, FINE[0][1] - 600, FINE[0][1] + 600)) * \
        smooth(y, FINE[1][0] - 600, FINE[1][0] + 600) * (1 - smooth(y, FINE[1][1] - 600, FINE[1][1] + 600))
    for size, rise, steep, seed, share in ((1700, 460, 0.7, 3, 1 - smooth(away, 26000, 32000)),
                                           (800, 250, 0.85, 4, 1 - smooth(away, 20000, 27000)),
                                           (370, 110, 1.0, 5, close)):
        out = domes(points, size, seed, steep) * rise * share * (0.25 + 0.75 * smooth(z, -760, -300))
        points = _relaxed([p + n * out for p, n in zip(points, _normals(points))])
    grid = np.stack(points, -1).tolist()
    return lambda a, b: tuple(grid[_nearest(xs, a)][_nearest(ys, b)])


def _relaxed(points):
    """The same surface without the sharp grooves and folds between balls, which bake to black cracks."""
    for _ in range(3):
        normals = _normals(points)
        middle = [(q[:-2, 1:-1] + q[2:, 1:-1] + q[1:-1, :-2] + q[1:-1, 2:]) / 4
                  for q in (np.pad(p, 1, mode="edge") for p in points)]
        groove = (sum((c - p) * n for c, p, n in zip(middle, points, normals)) > 0) | (normals[2] < 0.3)
        points = [np.where(groove, c, p) for c, p in zip(middle, points)]
    return points


def material(m, name, color=COLOR, haze=DEPTH):
    m.plain(name, color, roughness=1.0)
    m.materials[name].haze = haze


def rings(m):
    """Banks of cumulus one behind the other."""
    for number, (radius, low, high, seed, clear, haze) in enumerate(RINGS):
        material(m, f"cloud{number}", [c * clear for c in COLOR], haze)
        columns, rows = round(2 * math.pi / 0.0055), 15
        along = np.linspace(0, 2 * math.pi * radius, columns + 1)
        up = np.linspace(0, 1.25, rows + 1)
        place = _ring(along, up, radius, low, high, seed)
        reach = high * 1.6
        m.terrain(along.tolist(), (up * reach).tolist(), lambda a, b: place(a, b / reach), f"cloud{number}",
                  lm=radius / 90, tile=24)


def _ring(along, up, radius, low, high, seed):
    """A bank of cumulus around the sea, from its foot (up = 0) over the crest (1) and down behind."""
    a, t = np.meshgrid(along, up, indexing="ij")
    turn = SEAM - a / radius
    facing = np.abs((np.degrees(turn - GLOW) + 180) % 360 - 180)
    tall = low + (high - low) * smooth(facing, 14, 75)
    east, north = np.cos(turn) * radius, np.sin(turn) * radius
    group = domes((east, north), 0.27 * radius, seed, 0.6)
    heads = 0.16 + 0.44 * group * domes((east, north), 0.105 * radius, seed + 1) + 0.10 * group
    heads += 0.20 * group * domes((east, north), 0.046 * radius, seed + 2)
    heads += 0.07 * domes((east, north), 0.02 * radius, seed + 3)
    crest = -500 + tall * heads
    over = np.maximum(t - 1, 0) / 0.25
    z = -900 + (crest + 900) * np.sin(np.minimum(t, 1) * math.pi / 2) ** 0.75 - 0.5 * (crest + 900) * over ** 2
    out = radius * (1 + 0.10 * (np.minimum(t, 1) - 1) + 0.03 * over)
    points = [np.cos(turn) * out + CENTER[0], np.sin(turn) * out + CENTER[1], z]
    scale = radius / 46000
    for size, rise, step in ((3400, 720, 2), (1650, 330, 3), (800, 150, 4)):
        lumps = domes(points, size * scale, seed + step, 0.8) * rise * scale * smooth(z, -900, 600)
        points = [p + n * lumps for p, n in zip(points, _normals(points))]
    grid = np.stack(points, -1)
    grid[-1] = grid[0]
    grid = grid.tolist()
    xs, ys = along.tolist(), up.tolist()
    return lambda p, q: tuple(grid[_nearest(xs, p)][_nearest(ys, q)])


def _nearest(lines, v):
    k = bisect.bisect_left(lines, v)
    return min((i for i in (k - 1, k) if 0 <= i < len(lines)), key=lambda i: abs(lines[i] - v))


def _normals(points):
    along, across = (np.stack([np.gradient(p, axis=k) for p in points], -1) for k in (0, 1))
    n = np.cross(along, across)
    return np.moveaxis(n / np.linalg.norm(n, axis=-1, keepdims=True), -1, 0)
