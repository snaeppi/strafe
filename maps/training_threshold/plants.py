"""Plants, built from lofted stems and single leaves: cacti, agaves, prickly pears, fan palms, citrus trees,
bougainvillea on the walls, and the low trees and bushes of the hills."""

import math
import random

from geom import add, cross, dot, lerp, mul, sub, unit
from mapkit import Face

UP = (0.0, 0.0, 1.0)


# ---- Building blocks ----

def circle(at, radius, sides, up=0.0, turn=0.0):
    """Points around a place, `up` above it."""
    angles = [turn + 2 * math.pi * k / sides for k in range(sides)]
    return [add(at, (radius * math.cos(a), radius * math.sin(a), up)) for a in angles]


def turned(m, at, profile, material, sides, lm=6, turn=0.0):
    """A shape from the lathe. profile: [(radius, height above `at`)] from its foot to its top."""
    m.loft([circle(at, radius, sides, up, turn) for radius, up in profile], material, lm=lm)


def ball(m, at, radius, material, sides=8, rows=5, squash=1.0, lm=6):
    angles = [math.pi * (0.06 + 0.88 * i / (rows - 1)) for i in range(rows)]
    turned(m, at, [(radius * math.sin(a), -radius * squash * math.cos(a)) for a in angles], material, sides, lm)


def leaves(m, some, material, lm=6):
    """Loose leaves as one solid. some: [(points, normal)], each seen from the side its normal looks to.
    All of them share one piece of the lightmap, in rows."""
    if not some:
        return
    m._groups += 1
    row, cell = math.ceil(math.sqrt(len(some))), 3 * lm
    corners = ((0, 0), (2 * lm, 0), (2 * lm, 2 * lm), (0, 2 * lm))
    faces = []
    for i, (points, normal) in enumerate(some):
        x, y = i % row * cell, i // row * cell
        side = unit(cross(normal, UP) if abs(normal[2]) < 0.95 else (1.0, 0.0, 0.0))
        side = unit(sub(side, mul(normal, dot(side, normal))))
        faces.append(Face(list(points), material, lm, m._groups, [(x + u, y + v) for u, v in corners[:len(points)]],
                          [normal] * len(points), [side] * len(points), rough=True))
    m._add(faces, [], [p for f in faces for p in f.points], "detail", None, 0.0)


def skin(m, grid, material, lm=8):
    """An open smooth surface through rows of points, seen from the side where a row and the way to the
    next one turn counter-clockwise. Returns the normals."""
    rows, count = len(grid), len(grid[0])
    normals = [[unit(cross(sub(grid[i][min(k + 1, count - 1)], grid[i][max(k - 1, 0)]),
                           sub(grid[min(i + 1, rows - 1)][k], grid[max(i - 1, 0)][k]))) for k in range(count)]
               for i in range(rows)]
    m._groups += 1
    across = [0.0]
    for k in range(count - 1):
        across.append(across[-1] + max(math.dist(row[k], row[k + 1]) for row in grid))
    along = [0.0]
    for a, b in zip(grid, grid[1:]):
        along.append(along[-1] + max(math.dist(p, q) for p, q in zip(a, b)))
    faces = []
    for i in range(rows - 1):
        for k in range(count - 1):
            spots = ((i, k), (i, k + 1), (i + 1, k + 1), (i + 1, k))
            faces.append(Face([grid[r][c] for r, c in spots], material, lm, m._groups,
                              [(across[c], along[r]) for r, c in spots], [normals[r][c] for r, c in spots],
                              [unit(sub(grid[i][k + 1], grid[i][k]))] * 4, rough=True))
    m._add(faces, [], [p for f in faces for p in f.points], "detail", None, 0.0)
    return normals


def _any_direction(dice):
    z, angle = dice.uniform(-1, 1), dice.uniform(0, 2 * math.pi)
    r = math.sqrt(1 - z * z)
    return (r * math.cos(angle), r * math.sin(angle), z)


def _leaf(dice, at, outward, size, long=1.5):
    """A pointed leaf of random turn that looks more or less outward."""
    normal = unit(add(outward, mul(_any_direction(dice), 0.75)))
    if dot(normal, outward) < 0.2:
        normal = outward
    ahead = _any_direction(dice)
    ahead = unit(sub(ahead, mul(normal, dot(ahead, normal))))
    side = cross(normal, ahead)
    tip, wide = size * long / 2, size / 2
    left, right = (add(at, add(mul(side, wide * s), mul(ahead, -0.1 * tip))) for s in (-1, 1))
    return (add(at, mul(ahead, -tip)), left, add(at, mul(ahead, tip)), right), unit(add(normal, mul(outward, 0.6)))


# ---- Cacti and agaves ----

def _ring(center, direction, radius, turn, ribs):
    """A ribbed cross-section at right angles to `direction`."""
    side = unit(cross((0.0, 1.0, 0.0), direction))
    front = cross(direction, side)
    points = []
    for k in range(2 * ribs):
        angle = turn + math.pi * k / ribs
        reach = radius * (1.0 if k % 2 == 0 else 0.76)
        points.append(add(center, add(mul(side, reach * math.cos(angle)), mul(front, reach * math.sin(angle)))))
    return points


def _stem(m, foot, lean, height, radius, turn, material, ribs):
    """One stem: it leaves the ground sideways, bends upright and ends in a dome."""
    bend = 0.32 * height
    path = []
    for t in (0.0, 0.5, 1.0):
        out = math.sin(t * math.pi / 2)
        path.append((add(foot, (lean[0] * out, lean[1] * out, bend * t)), 0.82 + 0.18 * t))
    path.append((add(foot, (lean[0], lean[1], bend + (height - bend) * 0.985)), 1.0))
    top = path[-1][0]
    path += [(add(top, (0, 0, radius * h)), size) for h, size in ((0.6, 0.82), (1.05, 0.36))]
    rings = []
    for i, (center, size) in enumerate(path):
        before, after = path[max(i - 1, 0)][0], path[min(i + 1, len(path) - 1)][0]
        rings.append(_ring(center, unit(sub(after, before)), radius * size, turn, ribs))
    m.loft(rings, material, lm=6)
    return add(top, (0, 0, radius * 1.1))


def organ_pipe(m, at, height=240, stems=7, seed=0, ribs=7, flowers=0):
    """A candelabra of upright ribbed stems, highest in the middle."""
    dice = random.Random(seed)
    for i in range(stems):
        angle, out = i * 2.4 + dice.uniform(-0.3, 0.3), math.sqrt((i + 0.3) / stems)
        reach = 0.30 * height * out
        lean = (reach * math.cos(angle), reach * math.sin(angle))
        size = height * (1.0 - 0.45 * out) * dice.uniform(0.82, 1.08)
        foot = add(at, (lean[0] * 0.12, lean[1] * 0.12, -4))
        radius = 0.036 * height * dice.uniform(0.9, 1.1)
        top = _stem(m, foot, lean, size, radius, dice.uniform(0, 1), ("green", "leaf")[(i * 7 + seed) % 3 == 0], ribs)
        if i < flowers:
            for k in range(2):
                angle = 2.6 * k + i
                spot = (0.7 * radius * math.cos(angle), 0.7 * radius * math.sin(angle), -0.25 * radius)
                ball(m, add(top, spot), 0.34 * radius, "bract", sides=5, rows=3)


def agave(m, at, size=60, leaves=18, seed=0, material="green"):
    """A rosette of thick pointed leaves, upright in the middle and spread out below."""
    dice = random.Random(seed)
    for i in range(leaves):
        share = (i + 0.5) / leaves
        angle = i * 2.39996 + dice.uniform(-0.12, 0.12)
        rise = math.radians(82 - 74 * share ** 0.8 + dice.uniform(-4, 4))
        long = size * (0.72 + 0.4 * math.sin(math.pi * (0.25 + 0.6 * share))) * dice.uniform(0.92, 1.06)
        flat = (math.cos(angle), math.sin(angle), 0.0)
        side = (flat[1], -flat[0], 0.0)
        center, rings = add(at, mul(flat, 0.05 * size)), []
        for k, width in enumerate((0.55, 1.0, 0.72, 0.05)):
            pitch = rise + 0.15 * k * (1 if share < 0.7 else -0.4)
            ahead = add(mul(flat, math.cos(pitch)), (0, 0, math.sin(pitch)))
            up = cross(side, ahead)
            w = 0.14 * size * width
            section = ((1, 0.30), (0, -0.28), (-1, 0.30))
            rings.append([add(center, add(mul(side, x * w), mul(up, y * w))) for x, y in section])
            center = add(center, mul(ahead, long / 3))
        m.loft(rings, material, lm=6)


def barrel(m, at, radius, seed=0):
    """A golden barrel cactus."""
    turn, rings = random.Random(seed).uniform(0, 1), []
    for t in (0.12, 0.3, 0.52, 0.74, 0.9):
        up = radius * (0.8 - 0.92 * math.cos(math.pi * t))
        rings.append(_ring(add(at, (0, 0, up)), UP, radius * math.sin(math.pi * t), turn, 9))
    m.loft(rings, "leaf", lm=6)
    ball(m, add(at, (0, 0, radius * 1.62)), 0.3 * radius, "yellow", sides=8, rows=4, squash=0.6)


def prickly_pear(m, at, size=120, seed=0, fruits=True):
    """Flat pads that grow out of each other, with red fruits along the upper ones."""
    dice = random.Random(seed)
    todo = [(at, dice.uniform(-0.2, 0.2), dice.uniform(0, 3), size * 0.34, 0) for _ in range(3)]
    for foot, tilt, turn, long, depth in todo:
        side = (math.cos(turn), math.sin(turn), 0.0)
        ahead = unit(add(mul(side, math.sin(tilt)), mul(UP, math.cos(tilt))))
        across = unit(sub(side, mul(ahead, dot(side, ahead))))
        flat = cross(across, ahead)
        rings = []
        for t, wide in ((0.0, 0.10), (0.40, 0.36), (0.80, 0.32), (1.0, 0.08)):
            center, thick = add(foot, mul(ahead, long * t)), long * 0.075 * min(1, wide * 4)
            rings.append([add(center, add(mul(across, long * wide * math.cos(a)), mul(flat, -thick * math.sin(a))))
                          for a in (k * math.pi / 3 for k in range(6))])
        m.loft(rings, ("green", "leaf")[depth % 2], lm=6)
        def edge(a, out):
            """A place on the pad's rim, `a` away from its tip."""
            up, side = 0.6 + 0.42 * math.cos(a) * out, 0.40 * math.sin(a) * out
            return add(foot, add(mul(ahead, long * up), mul(across, long * side)))
        if depth < 2:
            for a in dice.sample((-1.1, -0.3, 0.45, 1.15), 2):
                todo.append((edge(a, 0.94), tilt + a * 0.75, turn + dice.uniform(-0.7, 0.7),
                             long * dice.uniform(0.74, 0.92), depth + 1))
        elif fruits:
            for a in (dice.uniform(-0.6, -0.2), dice.uniform(0.3, 0.7))[depth + len(todo) & 1:]:
                ball(m, edge(a, 1.1), 0.10 * long, "bract", sides=4, rows=3, squash=1.4)


# ---- Trees ----

def fan_palm(m, at, height, crown=180, seed=0, fans=17, blades=8, skirt=5):
    """A tall palm with a slightly bent trunk, a round crown of fans and a skirt of dry ones."""
    dice = random.Random(seed)
    lean, bearing = dice.uniform(0.03, 0.08) * height, dice.uniform(0, 2 * math.pi)
    def trunk(t):
        return add(at, (lean * t * t * math.cos(bearing), lean * t * t * math.sin(bearing), height * t))
    width = 0.022 * height ** 0.75 + 4
    sizes = ((-0.02, 1.7), (0.03, 1.15), (0.4, 0.86), (0.96, 0.78), (1.0, 0.5))
    m.loft([circle(trunk(t), width * size, 6) for t, size in sizes], "bark", lm=8)
    top = trunk(1.0)
    green, dry = [], []
    for i in range(fans + skirt):
        alive = i < fans
        angle = i * 2.39996 + dice.uniform(-0.15, 0.15)
        share = (i + 0.5) / fans
        rise = 78 - 118 * share ** 0.85 if alive else dice.uniform(-82, -66)
        rise = math.radians(rise + dice.uniform(-6, 6))
        flat = (math.cos(angle), math.sin(angle), 0.0)
        ahead = add(mul(flat, math.cos(rise)), (0, 0, math.sin(rise)))
        side = (-flat[1], flat[0], 0.0)
        over = cross(ahead, side)
        reach = crown * (0.42 if alive else 0.22) * dice.uniform(0.9, 1.1)
        foot = add(top, (0, 0, -6 if alive else dice.uniform(-0.75, -0.25) * crown))
        hub = add(foot, mul(ahead, reach))
        put = green if alive else dry
        for s in (-1, 1):  # the stalk, seen from both sides
            stalk = (foot, add(foot, mul(side, 2.2 * s)), add(hub, mul(side, 1.6 * s)), hub)
            put.append((stalk, unit(add(mul(over, s), (0, 0, 0.3)))))
        size = crown * (0.60 if alive else 0.42) * dice.uniform(0.92, 1.08)
        count = blades if alive else blades // 2 + 1
        for k in range(count):
            a = math.radians(-105 + 210 * k / (count - 1))
            out = add(mul(ahead, math.cos(a)), mul(side, math.sin(a)))
            wide = add(mul(side, math.cos(a)), mul(ahead, -math.sin(a)))
            long = size * (0.72 + 0.28 * math.cos(a))
            middle = add(add(hub, mul(out, long * 0.55)), mul(over, long * 0.05))
            tip = add(add(hub, mul(out, long)), (0, 0, -long * (0.20 if alive else 0.05)))
            half = long * 0.55 * math.tan(math.radians(210 / (count - 1) / 2)) * 0.86
            fold = mul(over, (0.35 if k % 2 else -0.35) * half)
            left, right = add(add(middle, mul(wide, -half)), fold), add(sub(middle, mul(wide, -half)), mul(fold, -1))
            normal = unit(cross(sub(right, left), sub(tip, hub)))
            if dot(normal, over) < 0:
                normal = mul(normal, -1)
            soft = unit(add(normal, mul(UP, 0.35)))
            under = unit(add(mul(normal, -1), mul(flat, 0.35)))
            blade = (hub, right, tip, left)
            if dot(cross(sub(right, hub), sub(tip, hub)), normal) < 0:
                blade = (hub, left, tip, right)
            put += [(blade, soft), (blade[::-1], under)]
    leaves(m, green, "leaf", lm=8)
    leaves(m, dry, "bark", lm=8)


def citrus(m, at, height=110, crown=44, seed=0, fruit="yellow"):
    """A round clipped tree on a thin trunk."""
    dice = random.Random(seed)
    turned(m, at, ((4, -2), (2.8, 8), (2.6, height - 0.5 * crown)), "bark", 6)
    middle = add(at, (0, 0, height))
    foliage(m, middle, (crown, crown, crown * 0.92), 190, seed, 12.5)
    for i in range(9):
        way = unit(add(_any_direction(dice), (0, 0, 0.1)))
        ball(m, add(middle, mul(way, crown * 1.02)), 4.6, fruit, sides=5, rows=3)


def foliage(m, middle, radii, count, seed, size=9.0):
    """A cloud of leaves around a dark core."""
    dice = random.Random(seed)
    rings = [circle((0, 0, 0), math.sin(a), 7, -math.cos(a)) for a in (0.38, 1.13, 2.01, 2.76)]
    m.loft([[tuple(c + 0.9 * r * w for c, r, w in zip(middle, radii, way)) for way in ring] for ring in rings],
           "leaf2", lm=10)
    shades = [], []
    for i in range(count):
        way = _any_direction(dice)
        at = add(middle, tuple(r * w * dice.uniform(0.86, 1.08) for r, w in zip(radii, way)))
        shades[i % 5 == 0].append(_leaf(dice, at, way, size * dice.uniform(0.7, 1.15)))
    leaves(m, shades[0], "leaf")
    leaves(m, shades[1], "leaf2")


# ---- Bougainvillea ----

def bougainvillea(m, a, b, out, hang, seed=0, thick=22, bracts=600, size=(7.5, 12.0), fallen=None):
    """A cascade over the top edge of a wall from a to b. out: level direction away from the wall, towards the
    viewer. hang: how far it reaches down. size: of its coloured leaves. fallen: height of the ground and the part
    of the way from a to b, as fractions, where petals lie on it."""
    dice = random.Random(seed)
    phase = [dice.uniform(0, 6.28) for _ in range(6)]
    count = 12
    def wave(s, k):
        return 0.5 + 0.28 * math.sin(s * 9 + phase[k]) + 0.22 * math.sin(s * 21 + phase[k + 1])
    grid = []
    for i in range(count):
        s = i / (count - 1)
        top, swell = lerp(a, b, s), math.sin(math.pi * (0.04 + 0.92 * s)) ** 0.55
        drop, bulge = hang * swell * (0.42 + 0.58 * wave(s, 0)), thick * swell * (0.65 + 0.5 * wave(s, 2))
        lift = 24 * swell * (0.6 + 0.6 * wave(s, 4))
        row = ((-12 * swell, 0.4 * lift), (-7 * swell, 0.85 * lift), (0, lift), (0.7 * bulge, 0.45 * lift),
               (bulge, -0.1 * drop), (bulge, -0.4 * drop), (0.65 * bulge, -0.75 * drop), (1.0, -drop))
        grid.append([add(top, add(mul(out, o), (0, 0, z))) for o, z in row])
    if dot(cross(sub(b, a), UP), out) < 0:  # so that the skin looks towards `out`
        grid.reverse()
    normals = skin(m, grid, "leaf2", lm=10)
    shades = {"bract": [], "bract2": [], "leaf": []}
    names = ("bract", "bract2", "bract", "bract", "bract", "bract", "leaf", "bract", "bract", "bract", "bract")
    for i in range(bracts):
        r, c = dice.uniform(0, count - 1.001), 7 * dice.random() ** 0.85
        j, k = int(r), min(int(c), 6)
        u, v = r - j, c - k
        at, way = (lerp(lerp(of[j][k], of[j][k + 1], v), lerp(of[j + 1][k], of[j + 1][k + 1], v), u)
                   for of in (grid, normals))
        way = unit(way)
        if c > 6 and dice.random() < 0.7:  # loose ends below
            at = add(at, (0, 0, -dice.uniform(0, 0.16) * hang))
        shades[names[(i * 5 + int(3 * wave(r / count, 1))) % 11]].append(
            _leaf(dice, add(at, mul(way, dice.uniform(0.5, 7))), way, dice.uniform(*size), 1.25))
    if fallen:
        floor, start, end = fallen
        for _ in range(26):
            at = add(lerp(a, b, dice.uniform(start, end)), mul(out, dice.uniform(54, 130)))
            points, _ = _leaf(dice, (at[0], at[1], 0.0), UP, dice.uniform(4, 6.5), 1.2)
            flat = [(p[0], p[1], floor + 0.45) for p in points]
            upward = cross(sub(flat[1], flat[0]), sub(flat[2], flat[0]))[2] > 0
            shades["bract"].append((flat if upward else flat[::-1], UP))
    for material, some in shades.items():
        leaves(m, some, material)


# ---- For the hills, seen from far away ----

def bush(m, at, radius, height, material, dice, sides=6, lm=None):
    """A lumpy dome that sits in the ground."""
    turn = dice.uniform(0, 1)
    rings = [[(x * dice.uniform(0.84, 1.14), y * dice.uniform(0.84, 1.14), z) for x, y, z in ring]
             for ring in (circle((0, 0, 0), radius, sides, -0.25 * height, turn),
                          circle((0, 0, 0), 0.84 * radius, sides, 0.55 * height, turn))]
    top = (dice.uniform(-0.15, 0.15) * radius, dice.uniform(-0.15, 0.15) * radius, height)
    m._groups += 1
    def out(p):
        return unit((p[0] / radius ** 2, p[1] / radius ** 2, max(p[2], 0.05 * height) / height ** 2))
    def face(points):
        return Face([add(at, p) for p in points], material, lm or radius / 2, m._groups, [p[:2] for p in points],
                    [out(p) for p in points], [(1.0, 0.0, 0.0)] * len(points), rough=True)
    faces = []
    for k in range(sides):
        j = (k + 1) % sides
        faces += [face((rings[0][k], rings[0][j], rings[1][j], rings[1][k])), face((rings[1][k], rings[1][j], top))]
    m._add(faces, [], [p for f in faces for p in f.points], "detail", None, 0.0)


# ---- Vessels ----

def pot(m, at, height, material, clip=True):
    """A round vessel with a rim and earth inside, 0.7 as wide as high at its foot."""
    _vessel(m, at, height, material, 14, 0.5 if clip else None, (
        (0.34, 0.0), (0.47, 0.2), (0.56, 0.6), (0.52, 0.93), (0.57, 0.95), (0.57, 1.0), (0.50, 1.0), (0.49, 0.94)))


def jar(m, at, height, material, clip=True):
    """A tall storage jar with a narrow neck."""
    _vessel(m, at, height, material, 12, 0.3 if clip else None, (
        (0.16, 0.0), (0.28, 0.22), (0.345, 0.5), (0.30, 0.70), (0.15, 0.9), (0.20, 1.0), (0.13, 1.0), (0.12, 0.92)))


def _vessel(m, at, height, material, sides, half, profile):
    """profile in heights of the vessel. half: half the width of the box around it that players touch."""
    turned(m, at, [(height * r, height * up) for r, up in profile], material, sides, lm=4)
    if half:
        m.clip_box(add(at, (-half * height, -half * height, 0)), add(at, (half * height, half * height, height)))
