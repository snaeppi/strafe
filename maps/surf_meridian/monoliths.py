"""What stands in the clouds: towers under the platforms, gates, masts, arches, the eye, the monolith in the
spiral and free stacks. Natural columns below, cut stone above, warm light in the slots and windows."""

import math
import random

AMBER, PEARL = "#ffa95c", "#fff0df"
FOOT = -1000  # below the lowest cloud
FLOOR = 112.0


def in_rock(m, first):
    """Marks what was added since `first` as standing in rough rock, whose crevices may be black."""
    for s in m.solids[first:]:
        for f in s.faces:
            f.rough = True


def facade(m, a, b, z0, z1, dice, bay=190.0, slot=40.0, depth=44.0, lit=0.3, reach=(500, 1500),
           shift=0.0, floors=0):
    """Pilasters on a wall that runs from a to b (x, y) with the outside on the right hand. The slots
    between them are open, and a share `lit` of them holds a line of light that ends below. People live
    behind the upper `floors` floors of the pilasters."""
    size = math.dist(a, b)
    count = max(1, round((size + slot) / bay))
    pitch = (size + slot) / count
    with m.at((*a, 0), math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))):
        for i in range(count):
            x0, x1 = i * pitch, (i + 1) * pitch - slot
            step, front = z0 + (z1 - z0) * dice.uniform(0.30, 0.72), depth + dice.uniform(-4, 4)
            sunk = 2 + shift + 0.7 * (i % 13)  # so that no two neighbours end in one plane
            m.box((x0, -front, step - 20), (x1, sunk, z1 + sunk), "basalt", lm=24)
            windows(m, x0, x1, -front, z1 - 40, min(floors, int((z1 - 60 - step) / FLOOR)), dice)
            m.box((x0 - 9, -front - 22, z0 - sunk), (x1 + 9, sunk + 1, step), "basalt", lm=32)
            if i + 1 < count and dice.random() < lit:
                low = max(z1 - dice.uniform(*reach), z0 + 60)
                m.strip((x1 + slot / 2, 0, low), (x1 + slot / 2, 0, z1 - 40), "warm", width=5, facing=(0, -1, 0))


def toward(turn, height):
    """The direction with this azimuth and height, in radians."""
    return math.cos(turn) * math.cos(height), math.sin(turn) * math.cos(height), math.sin(height)


def windows(m, x0, x1, y, top, floors, dice):
    """Panes of light on a wall that faces -y: rows under `top`, three to a pilaster, not every one lit."""
    count = max(1, int((x1 - x0) / 44))
    panes = []
    for floor in range(floors):
        alive = dice.random() < 0.62  # somebody is at home on this floor
        for k in range(count):
            if alive and dice.random() < 0.6:
                x, z = x0 + (x1 - x0) * (k + 0.5) / count, top - 58 - floor * FLOOR
                panes.append([(x + u, y - 0.4, z + v) for u, v in ((-6, 0), (6, 0), (6, 34), (-6, 34))])
    if panes:
        m.mesh([p for pane in panes for p in pane], [range(4 * k, 4 * k + 4) for k in range(len(panes))], "window")


def outline(m, points, z0, z1, dice, **options):
    """A closed facade around a convex outline [(x, y), ...], counter-clockwise."""
    for k, (a, b) in enumerate(zip(points, points[1:] + points[:1])):
        facade(m, a, b, z0, z1, dice, shift=0.35 * (k % 2), **options)


def rectangle(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def tower(m, d, dice):
    """The monolith whose cut top is the platform `d`."""
    half, foot = d.width / 2, FOOT - d.edge[2]
    first = len(m.solids)
    m.box((112, 112 - half, foot), (d.length - 112, half - 112, -150), "basalt", lm=32)
    outline(m, rectangle(112, 112 - half, d.length - 112, half - 112), foot, -150, dice, floors=7)
    in_rock(m, first)
    m.box((34, 34 - half, -150), (d.length - 34, half - 34, -44), "basalt")
    m.box((58, 58 - half, -44), (d.length - 58, half - 58, -26), "basalt")
    m.box((0, -half, -26), (d.length, half, 0), "deck", faces={"side": "basalt", "bottom": "basalt"}, lm=8)
    m.sea_stack((d.length / 2, 0, foot), 0.66 * d.length, (0.34 + 0.2 * dice.random()) * -foot, material="stone",
                seed=dice.randrange(1000), column=210, below=0, fine=False, lm=40, clip=False)


def lantern(m, x, y, height=150.0, light=13):
    m.box((x - 11, y - 11, 0), (x + 11, y + 11, height), "basalt")
    m.detail_box((x - 8, y - 8, height), (x + 8, y + 8, height + 46), "warm")
    m.box((x - 13, y - 13, height + 46), (x + 13, y + 13, height + 54), "basalt")
    m.lamp((x, y, height + 24), AMBER, light, radius=16)


def heart(m, at, dice):
    """The monolith inside the spiral: three drums of cut stone between a natural foot and a broken crown."""
    first = len(m.solids)
    with m.at((*at, 0)):
        for radius, z0, z1, sides in ((1120, FOOT, 1560, 12), (1010, 1560, 2720, 12), (880, 2720, 3560, 10)):
            ring = [(radius * math.cos(2 * math.pi * k / sides), radius * math.sin(2 * math.pi * k / sides))
                    for k in range(sides)]
            m.prism(ring, z0, z1 - 60, "basalt", lm=32)
            outline(m, ring, z0, z1 - 60, dice, bay=170, lit=0.34, reach=(420, 1100), floors=6)
            wide = [(x * (1 + 96 / radius), y * (1 + 96 / radius)) for x, y in ring]
            m.prism(wide, z1 - 60, z1, "basalt")
            m.detail_sweep([(x * 0.995, y * 0.995, z1 - 66) for x, y in wide + wide[:1]],
                           [(3, -2), (3, 4), (-3, 4), (-3, -2)], "warm", bevel=0)
        m.sea_stack((0, 0, 3560), 900, 1250, material="stone", seed=3, column=210, below=80, fine=False, lm=40,
                    clip=False)
        m.sea_stack((0, 0, FOOT), 1560, 1750, material="stone", seed=8, column=250, below=0, fine=False, lm=40,
                    clip=False)
    in_rock(m, first)


def eye_slab(m, at, heading, radius=480.0, wide=950.0, thick=180.0, segments=64):
    """A standing slab with a round opening to fly through, its rim a line of light. Blades run from the rim
    to the edge like the folds of an iris. at: centre."""
    def piece(points):
        m.hull([(x, u, v) for x in (-thick / 2, thick / 2) for u, v in points], "basalt", lm=20)
    with m.at(at, heading):
        def rim(t, reach=wide):
            c, s = math.cos(t), math.sin(t)
            return (c * reach / max(abs(c), abs(s)), s * reach / max(abs(c), abs(s)))
        steps = [2 * math.pi * k / segments for k in range(segments + 1)]
        for a, b in zip(steps, steps[1:]):
            piece([(radius * math.cos(a), radius * math.sin(a)), rim(a), rim(b),
                   (radius * math.cos(b), radius * math.sin(b))])
        def ring(x, grown, width, material):
            m.tube([(x, radius * grown * math.cos(t), radius * grown * math.sin(t)) for t in steps], width, material,
                   sides=6)
        ring(0, 0.998, 4, "warm")
        for x, out in ((-thick / 2, -1), (thick / 2, 1)):
            ring(x + out, 1.012, 5, "crest")
            ring(x + out, 1.17, 4, "warm")
            for k in range(40):
                blade(m, x, out, 2 * math.pi * (k + 0.5) / 40, radius * 1.05, rim)
            for k in range(16):  # light that runs outward over the blades
                t = 2 * math.pi * k / 16
                c, s = math.cos(t), math.sin(t)
                m.lamp((x + out * 60, radius * 1.1 * c, radius * 1.1 * s), AMBER, 6, radius=20,
                       target=(x + out * 20, wide * c, wide * s), cone=125)
        foot = FOOT - at[2]
        for u0, u1 in ((-wide, -wide / 3), (-wide / 3 + 40, wide / 3 - 40), (wide / 3, wide)):
            m.box((-thick / 2, u0, foot), (thick / 2, u1, -wide), "basalt", lm=32)
        for u in (-wide / 3 + 20, wide / 3 - 20):
            for x, out in ((-thick / 2 + 40, -1), (thick / 2 - 40, 1)):
                m.strip((x, u, -wide - 900), (x, u, -wide - 30), "warm", width=5, facing=(out, 0, 0))
        m.box((-thick / 2 + 40, -wide + 20, foot + 5), (thick / 2 - 40, wide - 20, -wide), "basalt", lm=32)
        m.box((-thick / 2 - 14, -wide, wide), (thick / 2 + 14, wide, wide + 46), "basalt")
        for s in (-1, 1):  # shoulders that hold the slab
            u0, u1 = sorted((s * wide, s * (wide + 176)))
            m.box((-thick / 2 - 70, u0, foot), (thick / 2 + 70, u1, wide + 260), "basalt", lm=32)
            m.box((-thick / 2 - 84, u0 - 12, wide + 260), (thick / 2 + 84, u1 + 12, wide + 296), "basalt")
            for x, out in ((-thick / 2 - 70, -1), (thick / 2 + 70, 1)):
                m.strip((x, (u0 + u1) / 2, -wide), (x, (u0 + u1) / 2, wide + 200), "warm", width=6, facing=(out, 0, 0))
            m.detail_box((-8, (u0 + u1) / 2 - 8, wide + 296), (8, (u0 + u1) / 2 + 8, wide + 330), "warm", bevel=0)


def blade(m, x, out, t, inner, rim):
    """A fold on the face of the eye, deepest near the opening."""
    c, s = math.cos(t), math.sin(t)
    u1, v1 = rim(t, 936)
    a, b = (inner * c, inner * s), (u1, v1)
    points = []
    for (u, v), half, deep in ((a, 5, 34), (b, 13, 10)):
        points += [(x - out * 2, u - s * half, v + c * half), (x - out * 2, u + s * half, v - c * half),
                   (x + out * deep, u - s * 2, v + c * 2), (x + out * deep, u + s * 2, v - c * 2)]
    m.hull(points, "basalt", kind="detail", bevel=0, lm=20)


def gate(m, at, heading, wide=1240.0, up=640.0):
    """Two blades and a lintel over the line, with light on its underside. at: a point of the line."""
    foot = FOOT - at[2]
    with m.at(at, heading):
        for s in (-1, 1):
            y0, y1 = sorted((s * wide / 2, s * (wide / 2 + 170)))
            m.box((-44, y0, foot), (-9, y1, up), "basalt", lm=32)
            m.box((9, y0, foot), (44, y1, up), "basalt", lm=32)
            m.box((-9, y0 + 14, foot), (9, y1 - 14, up), "basalt", lm=32)
            inner = s * wide / 2
            m.strip((0, inner + s * 14, -500), (0, inner + s * 14, up - 20), "white", width=6, facing=(0, -s, 0))
        m.box((-56, -wide / 2 - 184, up), (56, wide / 2 + 184, up + 92), "basalt", lm=24)
        m.strip((0, -wide / 2 + 6, up), (0, wide / 2 - 6, up), "white", width=8, facing=(0, 0, -1))


def mast(m, r, shape, clearance, step):
    """A mast on the side of a ramp that nobody rides, with stays to its lower lip. step: between points."""
    s, middle = r.side, len(r.points) // 2
    def beside(p, away):
        x, y, z = r.crest(p)
        return x - s * math.sin(p.heading) * away, y + s * math.cos(p.heading) * away, z
    x, y, z = beside(r.points[middle], shape.run + 330)
    top = z + 1000
    if clearance(x, y, z - 300) < 640:
        return
    with m.at((x, y, 0), math.degrees(r.points[middle].heading)):
        m.hull([(u, v, FOOT) for u in (-70, 70) for v in (-40, 40)] + [(u, v, top) for u in (-13, 13) for v in (-9, 9)],
               "basalt", lm=32)
        m.detail_box((-9, -9, top - 1), (9, 9, top + 44), "warm", bevel=0)
        m.detail_box((-16, -12, top + 44), (16, 12, top + 50), "basalt", bevel=0)
        for v in (-1, 1):
            m.strip((0, v * 14, z + 420), (0, v * 9.4, top - 30), "white", width=4, facing=(0, v, 0))
    for k in range(6):
        for along in (-1, 1):
            u, v, w = beside(r.points[middle + along * round((980 - 150 * k) / step)], shape.run - 4)
            m.tube([(x, y, top - 40 - 95 * k), (u, v, w - shape.height + 4)], 2.4, "bronze", sides=4)


def arch(m, path):
    """A rib of stone that carries a long ramp from pylon to pylon. path: (x, y, z) under the ramp."""
    last, deep = len(path) - 1, 0.5 * math.dist(path[0][:2], path[-1][:2])
    rib = [(x, y, z - 44 - deep * (1 - math.sqrt(1 - 0.985 * (1 - 2 * k / last) ** 2)))
           for k, (x, y, z) in enumerate(path)]
    m.detail_sweep(rib, [(-26, -30), (26, -30), (26, 30), (-26, 30)], "basalt", bevel=0, lm=32)
    for (x, y, z), under in list(zip(rib, path))[2:-2:2]:  # posts from the rib to the ramp
        if under[2] - z > 90:
            m.tube([(x, y, z), (x, y, under[2] + 40)], 9, "basalt", sides=6, lm=32)


def stacks(m, dice, taken, clearance, count):
    """Free monoliths over the whole sea, larger and denser farther out."""
    tries = 0
    while len(taken) < count and tries < 6000:
        tries += 1
        x, y = dice.uniform(-26000, 38000), dice.uniform(-21000, 19000)
        radius = 420 * 2.6 ** dice.random()
        height = radius * dice.uniform(2.6, 5.2)
        if clearance(x, y, height) < radius + 800 or any(math.dist((x, y), p[:2]) < radius + p[2] + 800 for p in taken):
            continue
        taken.append((x, y, radius))
        away = clearance(x, y, 1e9)
        m.sea_stack((x, y, FOOT), radius, height - FOOT, material="stone" if away < 5000 else "far stone",
                    seed=100 + tries, column=radius / 3.6,
                    below=0, fine=False, lm=56, clip=False)
