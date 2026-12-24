"""The platforms: calm decks on top of the towers, furnished along their edges and clear in the middle."""

import math

from monoliths import AMBER, lantern

LANE = 150  # half the width of the way across, which stays free
NUMERAL = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}
WIDTH = {"I": 0.30, "V": 0.72}  # of a letter that is 1 high


def strokes(number):
    """[((across, up), (across, up)), ...] of a Roman numeral, one unit high, centred on 0."""
    text = NUMERAL[number]
    x, out = -sum(WIDTH[c] for c in text) / 2, []
    for c in text:
        middle = x + WIDTH[c] / 2
        out += [((middle, 0), (middle, 1))] if c == "I" else \
            [((middle - 0.27, 1), (middle - 0.035, 0)), ((middle + 0.035, 0), (middle + 0.27, 1))]
        x += WIDTH[c]
    return out


def platform(m, d, door, number):
    """door: the side (-1 or 1) the house stands on. number: of the stage that begins here, from 1."""
    half = d.width / 2
    paving(m, d, half, number)
    for s in (-1, 1):
        x0, x1 = 90, d.length - 150
        for a, b in [(x0, x1)] if s != door else [(x0, 330), (650, x1)]:
            parapet(m, a, b, s, half)
        for x in (62, d.length - 62):
            lantern(m, x, s * (half - 22))
    bench(m, 420, -door, half)
    bench(m, d.length - 420, -door, half)
    bench(m, d.length - 420, door, half)
    telescope(m, d.length - 205, -door * (half - 62), d.turn - door * 24)
    house(m, 330, 650, door * (half - 6), door, number)
    signal(m, 236, door * (half - 58), number)


def paving(m, d, half, number):
    """Bronze let into the floor: a border, the lane with its lights, and the number at the way out."""
    end = d.length
    for s in (-1, 1):
        m.detail_box((26, s * (half - 50) - 1.5, -0.5), (end - 26, s * (half - 50) + 1.5, 0.3), "bronze", bevel=0)
        m.detail_box((30, s * LANE - 1, -0.5), (end - 40, s * LANE + 1, 0.3), "bronze", bevel=0)
        for i in range(1, round(end / 96)):
            x, y = i * 96, s * (LANE + 9)
            m.detail_box((x - 5, y - 1.6, -0.5), (x + 5, y + 1.6, 0.5), "warm", bevel=0)
    for x in (26, end - 32):
        m.detail_box((x, 60 - half, -0.5), (x + 3, half - 60, 0.35), "bronze", bevel=0)
    m.detail_box((end - 21, -LANE, -0.4), (end - 15, LANE, 0.6), "crest", bevel=0)
    with m.at((*d.leave, 0), d.turn):
        for (a0, u0), (a1, u1) in strokes(number):
            inlay(m, (-150 + 72 * u0, -72 * a0), (-150 + 72 * u1, -72 * a1), 5)


def inlay(m, a, b, width):
    """A bar of pale stone in the floor."""
    size = math.dist(a, b)
    x, y = (b[1] - a[1]) / size * width / 2, (a[0] - b[0]) / size * width / 2
    m.hull([(p[0] + s * x, p[1] + s * y, z) for p in (a, b) for s in (-1, 1) for z in (-0.5, 0.4)], "pearl",
           kind="detail", bevel=0, lm=3)


def parapet(m, a, b, s, half):
    y0, y1 = sorted((s * (half - 10), s * (half - 28)))
    m.box((a, y0, 0), (b, y1, 38), "basalt")
    m.box((a - 3, y0 - 3, 38), (b + 3, y1 + 3, 43), "deck")
    m.strip((a + 12, s * (half - 28), 9), (b - 12, s * (half - 28), 9), "warm", width=3, facing=(0, -s, 0))
    y, count = s * (half - 16), max(1, round((b - a - 24) / 118))
    for i in range(count + 1):
        x = a + 12 + (b - a - 24) * i / count
        m.detail_box((x - 1.2, y - 2.2, 42), (x + 1.2, y + 2.2, 64), "bronze", bevel=0)
    m.tube([(a + 6, y, 65), (b - 6, y, 65)], 2.0, "bronze", sides=7)


def bench(m, x, s, half):
    y0, y1 = sorted((s * (half - 78), s * (half - 48)))
    for a in (x - 60, x + 48):
        m.box((a, y0 + 5, 0), (a + 12, y1 - 5, 15), "basalt")
    m.box((x - 70, y0, 15), (x + 70, y1, 20), "deck")
    m.strip((x - 44, s * (half - 54), 14.8), (x + 44, s * (half - 54), 14.8), "warm", width=3, facing=(0, 0, -1))


def telescope(m, x, y, yaw):
    """For looking at the way ahead."""
    m.column((x, y, 0), 11, 4, "bronze", sides=16)
    m.column((x, y, 4), 4, 42, "basalt", sides=12, taper=0.7)
    with m.at((x, y, 52), yaw):
        m.detail_box((-3, -5, -7), (3, 5, 3), "bronze", bevel=0)
        m.tube([(-17, 0, -2), (22, 0, 4)], 4.2, "bronze", sides=10)
        m.tube([(-25, 0, -3.2), (-17, 0, -2)], 2.6, "basalt", sides=8)


def signal(m, x, y, number):
    """A mast with as many lights as the number of the stage."""
    m.column((x, y, 0), 13, 10, "basalt", sides=12)
    m.tube([(x, y, 10), (x, y, 250), (x, y, 430)], 3.4, "bronze", sides=7)
    for i in range(number):
        z = 414 - 25 * i
        m.detail_box((x - 6, y - 6, z), (x + 6, y + 6, z + 13), "warm", bevel=0)
        m.detail_box((x - 7.5, y - 7.5, z + 13), (x + 7.5, y + 7.5, z + 15), "bronze", bevel=0)
    for a in (0.5, 2.6, 4.7):
        c, s = math.cos(a), math.sin(a)
        m.tube([(x + 3 * c, y + 3 * s, 236), (x + 40 * c, y + 40 * s, 0)], 0.7, "bronze", sides=4)


def house(m, x0, x1, y, s, number):
    """A stair head that grows out of the tower's side: a doorway with light behind it."""
    middle, back = (x0 + x1) / 2, y + s * 230
    def block(xa, xb, ya, yb, z0, z1, material="basalt", **options):
        (ya, yb) = sorted((ya, yb))
        m.box((xa, ya, z0), (xb, yb, z1), material, **options)
    block(x0, middle - 40, y, back, -60, 196)
    block(middle + 40, x1, y, back, -60, 196)
    block(middle - 40, middle + 40, y, back, 118, 196)
    block(middle - 40, middle + 40, y + s * 150, back, -60, 118)
    block(middle - 40, middle + 40, y, y + s * 150, -26, 0.5, "deck")
    block(middle - 40, middle + 40, y - s * 60, y + s * 150, -60, -26, "deck")  # ends inside the tower
    block(x0 - 10, x1 + 10, y - s * 8, back + s * 10, 196, 208, "deck")
    block(x0 + 24, x1 - 24, y + s * 30, back - s * 24, -330, -60)
    block(middle - 56, middle + 56, y - s * 34, y + s * 6, 121, 127, "bronze", bevel=0)  # canopy
    m.detail_box((middle - 26, min(y + s * 146, y + s * 151), 0.5), (middle + 26, max(y + s * 146, y + s * 151), 104),
                 "stone")
    for side in (-1, 1):
        x = middle + side * 33
        m.strip((x, y + s * 150, 6), (x, y + s * 150, 108), "warm", width=4, facing=(0, -s, 0))
    m.lamp((middle, y + s * 80, 100), AMBER, 1.6, radius=8)
    for x in (x0 + 34, x0 + 62, x1 - 62, x1 - 34):  # tall windows with a bar across
        m.strip((x, y, 58), (x, y, 160), "warm", width=9, facing=(0, -s, 0))
        block(x - 7, x + 7, y - s * 1.5, y + s * 1, 120, 123, "bronze", kind="detail", bevel=0)
    for (a0, u0), (a1, u1) in strokes(number):
        m.strip((middle + s * 34 * a0, y, 144 + 36 * u0), (middle + s * 34 * a1, y, 144 + 36 * u1), "crest",
                width=3.5, facing=(0, -s, 0))
    top, y_top = 208, y + s * 150
    block(x0 + 40, x0 + 110, y_top - s * 30, y_top + s * 40, top, top + 26)
    for k, tall in enumerate((150, 96)):
        m.tube([(x1 - 50 - 22 * k, y_top, top), (x1 - 50 - 22 * k, y_top, top + tall)], 1.4, "bronze", sides=5)
