"""The harbour of light at the end: a quay between two moles with boats, arcades, and a gate of two towers
that stands open towards the afterglow. In it hangs the sign of the map, a circle cut by its meridian."""

import math

from monoliths import AMBER, FOOT, PEARL, in_rock, lantern, outline, rectangle

# Boats: local (x, y) in the harbour, heading, size.
BOATS = ((-150, 690, 4, 1.0), (-700, 760, -9, 1.15), (-1450, 960, -14, 0.9), (-2150, 1090, -20, 1.2),
         (-420, -700, 176, 1.1), (-1150, -880, 13, 0.95), (-1900, -1060, 192, 1.1))


def harbour(m, d, dice, sea):
    """d: the platform. Local x runs along the arrival, 0 is the edge of the quay. sea: the clouds."""
    half, foot = d.width / 2, FOOT - d.edge[2]
    for x, y, yaw, size in BOATS:
        x, y, _ = d.place(x, y)
        with m.at((x, y, sea(x, y)[2] + 14), d.yaw + yaw):
            boat(m, size)
    with m.at(d.edge, d.yaw):
        quay(m, d.length, half, foot, dice)
        meridian(m, 3180, 1330)
        for s in (-1, 1):
            gate_tower(m, s, foot, dice)
            wing(m, s, half, foot, dice)
            mole(m, s, half, foot)


def quay(m, length, half, foot, dice):
    first = len(m.solids)
    m.box((60, 60 - half, foot), (length - 60, half - 60, -120), "basalt", lm=32)
    outline(m, rectangle(60, 60 - half, length - 60, half - 60), foot, -120, dice, lit=0.0, bay=260)
    in_rock(m, first)
    m.box((24, 24 - half, -120), (length - 5, half - 24, -40), "basalt")
    m.box((0, -half, -40), (length, half, 0), "deck", faces={"side": "basalt", "bottom": "basalt"}, lm=8)
    m.strip((-0.5, -half + 40, -14), (-0.5, half - 40, -14), "warm", width=7, facing=(-1, 0, 0))
    circle = [(1240 + 176 * math.cos(math.pi * k / 32), 176 * math.sin(math.pi * k / 32), 0) for k in range(65)]
    m.detail_sweep(circle, [(-5, -0.5), (5, -0.5), (5, 0.4), (-5, 0.4)], "pearl", bevel=0, lm=6)
    m.detail_box((800, -3, -0.5), (1680, 3, 0.45), "pearl", bevel=0, lm=6)
    for s in (-1, 1):  # lights that draw the way to the gate
        m.detail_box((30, s * 196 - 1.5, -0.5), (2420, s * 196 + 1.5, 0.3), "bronze", bevel=0)
        for i in range(1, 25):
            m.detail_box((i * 96 - 6, s * 208 - 2, -0.5), (i * 96 + 6, s * 208 + 2, 0.5), "warm", bevel=0)
    for s in (-1, 1):
        for x in range(60, 2300, 440):
            lantern(m, x, s * (half - 40), light=42)
        for x in range(280, 2100, 440):  # benches
            y0, y1 = sorted((s * (half - 60), s * (half - 22)))
            m.box((x - 70, y0 + 4, 0), (x + 70, y1 - 4, 16), "basalt")
            m.box((x - 80, y0, 16), (x + 80, y1, 22), "deck")
    m.stairs((2440, -520, 0), (2700, 520, 160), "deck", 16)
    for s in (-1, 1):
        y0, y1 = sorted((s * 520, s * half))
        m.box((2440, y0, 0), (2700, y1, 190), "basalt")
        m.box((2430, y0 - 4, 190), (2710, y1 + 4, 198), "deck")
        m.strip((2440, s * 540, 120), (2440, s * (half - 20), 120), "warm", width=5, facing=(-1, 0, 0))
    m.box((2700, -half, 0), (length, half, 160), "deck", faces={"side": "basalt"}, lm=8)


def meridian(m, x, z, radius=196):
    """The sign: a circle of light between the towers, cut by an upright line. The last ramps aim at it."""
    circle = [(radius * math.cos(math.pi * k / 32), z + radius * math.sin(math.pi * k / 32)) for k in range(65)]
    m.tube([(x + 12, y, w) for y, w in circle], 15, "basalt", sides=8)
    m.tube([(x - 5, y, w) for y, w in circle], 8, "white", sides=8)
    m.detail_box((x - 7, -3.5, z - 560), (x, 3.5, z + 560), "white", bevel=0)
    m.detail_box((x, -8, z - 580), (x + 16, 8, z + 580), "basalt", bevel=0)
    for w in (-560, 560):
        m.detail_box((x + 2, -236, z + w - 7), (x + 14, 236, z + w + 7), "basalt", bevel=0)
    for s in (-1, 1):
        y0, y1 = sorted((s * (radius + 10), s * 236))
        m.detail_box((x + 4, y0, z - 9), (x + 16, y1, z + 9), "basalt", bevel=0)
    m.lamp((x - 60, 0, z), PEARL, 60, radius=160)


def gate_tower(m, s, foot, dice):
    """One of two towers with the sky between them, stepped down to the outside."""
    first = len(m.solids)
    for (inner, outer), front, back, top in (((230, 520), 2980, 3520, 2500), ((526, 800), 3040, 3490, 1820)):
        y0, y1 = sorted((s * inner, s * outer))
        m.box((front, y0, 160), (back, y1, top - 20), "basalt", lm=24)
        outline(m, rectangle(front, y0, back, y1), 160, top - 70, dice, bay=145, slot=34, lit=0.7,
                reach=(700, 1900), floors=12)
        m.box((front - 56, y0 - 12, top - 70), (back + 56, y1 + 12, top), "basalt")
        m.strip((front - 56, y0 + 20, top - 35), (front - 56, y1 - 20, top - 35), "warm", width=6, facing=(-1, 0, 0))
        m.lamp((front - 190, (y0 + y1) / 2, 190), AMBER, 70, radius=40, target=(front + 40, (y0 + y1) / 2, 1100),
               cone=70)
        m.detail_box((front - 210, (y0 + y1) / 2 - 24, 160.5), (front - 170, (y0 + y1) / 2 + 24, 172), "warm", bevel=0)
    in_rock(m, first)
    for x in (3000, 3500):
        m.strip((x, s * 230, 170), (x, s * 230, 2420), "warm", width=9, facing=(0, -s, 0))
    m.lamp((3250, s * 120, 420), AMBER, 30, radius=30)


def wing(m, s, half, foot, dice):
    """Arcades beside the quay, with lamplight behind them, under stepped blocks."""
    low, front, bay, count = -40, 2360, 300, 6
    y_of = lambda i: s * (half + 30 + i * bay)
    first = len(m.solids)
    y0, y1 = sorted((y_of(0), y_of(count)))
    m.box((2060, y0, foot), (3560, y1, low), "deck", faces={"side": "basalt", "bottom": "basalt"}, lm=16)
    m.box((front + 190, y0, low), (3560, y1, 300), "lining", lm=16)
    m.box((front - 14, y0 - 10, 300), (3570, y1 + 10, 336), "deck", faces={"side": "basalt", "bottom": "basalt"})
    m.strip((2059.5, y0 + 30, low - 16), (2059.5, y1 - 30, low - 16), "warm", width=6, facing=(-1, 0, 0))
    for i in range(count):
        a, b = sorted((y_of(i), y_of(i + 1)))
        middle = (a + b) / 2
        m.arched_wall((front + 24, b, low), (front + 24, a, low), 48, 340, 176, 150, "basalt")
        m.lamp((front + 120, middle, 190), AMBER, 14, radius=14)
        m.detail_box((front + 110, middle - 11, 186), (front + 132, middle + 11, 214), "warm", bevel=0)
        m.tube([(front + 121, middle, 214), (front + 121, middle, 301)], 1.5, "bronze", sides=5)
        for y in (middle - 44, middle + 44):  # doors to the rooms behind
            m.strip((front + 190, y, low + 4), (front + 190, y, low + 150), "warm", width=9, facing=(-1, 0, 0))
        lantern(m, 2110, middle, 110, light=22)
    for i, (depth, top) in enumerate(((2640, 1180), (2760, 820), (2700, 560))):
        a, b = sorted((y_of(2 * i) + s * 72, y_of(2 * i + 2) - s * 72))
        m.box((depth, a, 336), (3500, b, top - 20), "basalt", lm=24)
        outline(m, rectangle(depth, a, 3500, b), 336, top - 50, dice, bay=150, slot=34, lit=0.6,
                reach=(200, 700), floors=7)
        m.box((depth - 54, a - 10, top - 50), (3554, b + 10, top), "basalt")
        m.lamp((depth - 150, (a + b) / 2, 360), AMBER, 26, radius=30, target=(depth + 60, (a + b) / 2, 800), cone=100)
    in_rock(m, first)


def boat(m, size):
    """A slender boat with a cabin and a lamp on the mast, bow towards +x."""
    rings = []
    for k in range(9):
        t = k / 8
        x = (t - 0.5) * 420 * size
        wide = (4 + 44 * math.sin(math.pi * min(1, 0.14 + 0.92 * t) ** 1.25) ** 0.8) * size
        rail, keel = (30 + 26 * (2 * t - 1) ** 2 + 10 * t) * size, (-26 + 30 * abs(2 * t - 1) ** 3) * size
        rings.append([(x, wide * u, keel + (rail - keel) * v) for u, v in
                      ((-1, 1), (-0.94, 0.55), (-0.62, 0.18), (0, 0), (0.62, 0.18), (0.94, 0.55), (1, 1))])
    m.loft(rings, "hull", lm=10)
    def block(x0, y0, z0, x1, y1, z1, material):
        m.detail_box([v * size for v in (x0, y0, z0)], [v * size for v in (x1, y1, z1)], material, bevel=0, lm=48)
    block(-120, -26, 28, 10, 26, 62, "pearl")
    block(-126, -30, 62, 18, 30, 66, "bronze")
    for y in (-26.4, 26.4):
        for x in (-104, -70, -36):
            block(x, min(y, y * 0.98), 42, x + 22, max(y, y * 0.98), 55, "warm")
    m.tube([(48 * size, 0, 20 * size), (48 * size, 0, 330 * size)], 3.2 * size, "bronze", sides=7)
    m.tube([(46 * size, 0, 84 * size), (-150 * size, 0, 92 * size)], 7 * size, "pearl", sides=8)  # the furled sail
    for x, z in ((205, 64), (-205, 58)):
        m.tube([(x * size, 0, z * size), (48 * size, 0, 322 * size)], 0.9, "bronze", sides=4)
    block(43, -5, 330, 53, 5, 344, "warm")
    m.lamp((-55 * size, 0, 110 * size), AMBER, 2.6, radius=10)
    m.lamp((0, 78 * size, 40 * size), AMBER, 1.6, radius=10)


def mole(m, s, half, foot):
    """A breakwater that reaches out beside the last ramp, with a lighthouse at its head."""
    path = [(300, half + 60), (-300, half + 120), (-1000, half + 330), (-1800, half + 620), (-2600, half + 800)]
    path = [(x, s * y, -70) for x, y in path]
    m.sweep(path, [(-90, foot + 70), (90, foot + 70), (70, -14), (-70, -14)], "basalt", lm=24)
    m.sweep(path, [(-78, -14), (78, -14), (78, 0), (-78, 0)], "deck", lm=16)
    for (xa, ya, z), (xb, yb, _) in zip(path, path[1:]):
        for t in (0.25, 0.75):
            lantern_at(m, xa + (xb - xa) * t, ya + (yb - ya) * t, z)
            bollard(m, xa + (xb - xa) * (t + 0.12), ya + (yb - ya) * (t + 0.12) - s * 58, z)
    x, y, z = path[-1]
    lighthouse(m, x - 60, y, z, foot, 1500 if s > 0 else 900)


def bollard(m, x, y, z):
    m.column((x, y, z), 9, 22, "bronze", sides=10, kind="detail", bevel=0)
    m.column((x, y, z + 22), 13, 5, "bronze", sides=10, kind="detail", bevel=0)


def lantern_at(m, x, y, z):
    with m.at((x, y, z)):
        lantern(m, 0, 0, 90)


def lighthouse(m, x, y, z, foot, height):
    m.column((x, y, foot - 5), 270, z - foot + 31, "basalt", lm=32)
    m.column((x, y, z + 26), 130, height - 26, "basalt", lm=20, taper=0.72)
    top = z + height
    m.column((x, y, top), 134, 18, "deck")
    m.column((x, y, top + 18), 52, 120, "warm", kind="detail")
    for k in range(8):
        a = 2 * math.pi * k / 8
        m.tube([(x + 66 * math.cos(a), y + 66 * math.sin(a), top + 18),
                (x + 66 * math.cos(a), y + 66 * math.sin(a), top + 138)], 4, "basalt", sides=6)
        b = a + math.pi / 8
        m.tube([(x + 122 * math.cos(b), y + 122 * math.sin(b), top + 18),
                (x + 122 * math.cos(b), y + 122 * math.sin(b), top + 60)], 2.5, "basalt", sides=6)
    circle = [(x + 122 * math.cos(2 * math.pi * k / 24), y + 122 * math.sin(2 * math.pi * k / 24), top + 60)
              for k in range(25)]
    m.tube(circle, 3, "basalt", sides=6)
    m.column((x, y, top + 138), 84, 22, "basalt", taper=0.9)
    m.column((x, y, top + 160), 60, 70, "basalt", taper=0.1)
    m.lamp((x, y, top + 78), PEARL, 60, radius=52)


def beacons(m, line, sea, spacing=850.0, aside=1150.0):
    """Lights on short posts in the clouds on both sides of the last run. line: its points in order."""
    run = spacing
    for a, b in zip(line, line[1:]):
        run += math.dist(a.position, b.position)
        if run < spacing:
            continue
        run = 0.0
        for s in (-1, 1):
            x, y = a.position[0] - s * aside * math.sin(a.heading), a.position[1] + s * aside * math.cos(a.heading)
            top = sea(x, y)[2] + 90
            m.box((x - 14, y - 14, FOOT - 9), (x + 14, y + 14, top), "basalt")
            m.detail_box((x - 11, y - 11, top), (x + 11, y + 11, top + 34), "warm")
            m.box((x - 17, y - 17, top + 34), (x + 17, y + 17, top + 42), "basalt")
            m.lamp((x, y, top + 20), AMBER, 9, radius=18)
