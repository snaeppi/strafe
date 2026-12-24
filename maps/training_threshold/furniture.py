"""What stands and hangs beside the way: lamps, benches, a pergola, parasols, boats' moorings. Everything a player
can reach has a simple solid of its own."""

import math

import plants
from geom import add


def globe(m, at, radius, drop=0.0, sides=14, rows=6):
    """A paper lamp on a cord. drop: length of the cord up to the ceiling."""
    plants.ball(m, at, radius, "lamp", sides, rows)
    if drop:
        m.tube([add(at, (0, 0, radius * 0.96)), add(at, (0, 0, radius + drop))], 0.7, "dark", sides=5)


def wall_lamp(m, at, out, size=1.0):
    """A lantern on a short arm. out: level direction away from the wall."""
    x, y, z = at
    end = add(at, (out[0] * 20 * size, out[1] * 20 * size, 0))
    m.tube([at, end], 1.3 * size, "dark", sides=5)
    a, b = 7 * size, 5.5 * size
    m.detail_box((end[0] - a, end[1] - a, z - 6 * size), (end[0] + a, end[1] + a, z - 3 * size), "dark", bevel=0)
    m.detail_box((end[0] - b, end[1] - b, z - 26 * size), (end[0] + b, end[1] + b, z - 6 * size), "lamp", bevel=0)
    m.detail_box((end[0] - a, end[1] - a, z - 28.5 * size), (end[0] + a, end[1] + a, z - 26 * size), "dark", bevel=0)


def niche_lamp(m, at, out, wide=22, tall=7):
    """A lit slot near the floor of a wall."""
    x, y, z = at
    side = (-out[1], out[0])
    a, b = ((x + side[0] * wide * s, y + side[1] * wide * s, z) for s in (-0.5, 0.5))
    m.strip(a, b, "lamp", width=tall, depth=0.5, facing=(*out, 0))


def bench(m, lo, hi, z):
    """An oak slab on a dark foot, from corner to corner on the floor at height z."""
    m.box((lo[0], lo[1], z + 6), (hi[0], hi[1], z + 20), "oak")
    m.box((lo[0] + 8, lo[1] + 6, z), (hi[0] - 8, hi[1] - 6, z + 6), "dark")


def cushion(m, lo, hi, material):
    """A soft block without collision."""
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    rings = []
    for z, inset in ((z0, 3.0), (z0 + 1.6, 0.4), (z1 - 2.2, 0.0), (z1 - 0.4, 2.2)):
        a, b, c, d, r = x0 + inset, y0 + inset, x1 - inset, y1 - inset, 4.0
        rings.append([(c - r, b, z), (c, b + r, z), (c, d - r, z), (c - r, d, z),
                      (a + r, d, z), (a, d - r, z), (a, b + r, z), (a + r, b, z)])
    m.loft(rings, material, lm=6)


def lounger(m, at, yaw, material="white"):
    """A sun bed, its head towards -x."""
    with m.at(at, yaw):
        for y in (-22, 18):
            m.detail_box((-62, y, 9), (66, y + 4, 13), "oak", bevel=0)
        for x in (-52, 52):
            for y in (-21.5, 17.5):
                m.detail_box((x, y, 0), (x + 4, y + 5, 9), "oak", bevel=0)
        cushion(m, (-22, -20, 13), (66, 20, 20), material)
        rings = []
        for t, tall in ((0.0, 6.0), (0.06, 7.0), (0.94, 7.0), (1.0, 5.0)):
            x, z = -27 - 38 * t, 13 + 30 * t
            rings.append([(x + 0.5 * h, y, z + 0.85 * h) for y, h in ((-20, 0), (-20, tall), (20, tall), (20, 0))])
        m.loft(rings, material, lm=6)
        m.clip_box((-66, -22, 0), (66, 22, 20))
        m.clip_box((-66, -22, 20), (-30, 22, 44))


def parasol(m, at, radius=78, height=128, colors=("white", "scarlet")):
    """A sunshade of eight sails in two colours, on a pole in a round foot."""
    x, y, z = at
    m.column(at, 17, 4, "dark", sides=12, bevel=0, kind="detail")
    m.tube([add(at, (0, 0, 2)), add(at, (0, 0, height + 9))], 1.8, "oak", sides=6)
    m.clip_box((x - 5, y - 5, z), (x + 5, y + 5, z + height))
    top, count = add(at, (0, 0, height)), 8
    def spot(k, r, low):
        a = 2 * math.pi * k / count
        return add(top, (radius * r * math.cos(a), radius * r * math.sin(a), -low))
    for k in range(count):
        grid = [[spot(k + t, r, low) for r, low in ((0.03, 0), (0.55, 13), (1.0, 32), (1.0, 40))] for t in (0, 1)]
        plants.skin(m, [row[::-1] for row in grid], colors[k % 2], lm=10)
        plants.skin(m, grid, colors[k % 2], lm=10)


def table(m, at, radius=30, height=30):
    x, y, z = at
    m.column(at, radius * 0.5, 2, "dark", sides=12, bevel=0, kind="detail")
    m.column(add(at, (0, 0, 2)), 3, height - 5, "dark", sides=8, bevel=0, kind="detail")
    m.column(add(at, (0, 0, height - 3)), radius, 3, "white", sides=20, bevel=0, kind="detail")
    m.clip_box((x - radius * 0.7, y - radius * 0.7, z), (x + radius * 0.7, y + radius * 0.7, z + height))


def bowl(m, at, radius, material, fruit=None):
    x, y, z = at
    profile = ((0.35, 0.0), (0.5, 0.06), (0.86, 0.34), (1.0, 0.62), (0.94, 0.62), (0.7, 0.3), (0.2, 0.2))
    plants.turned(m, at, [(radius * r, radius * up) for r, up in profile], material, 14, lm=4)
    for k in range(5 if fruit else 0):
        a = 2 * math.pi * k / 4
        r, up = (0.42, 0.5) if k < 4 else (0, 0.8)
        spot = (x + radius * r * math.cos(a), y + radius * r * math.sin(a), z + radius * up)
        plants.ball(m, spot, 0.30 * radius, fruit, sides=8, rows=5)


def pergola(m, xs, ys, z, height=236):
    """White round columns at the crossings of xs and ys, two beams along x, and laths across that throw stripes."""
    for x in xs:
        for y in ys:
            m.column((x, y, z), 11, height, "white", sides=12, bevel=0)
    for y in ys:
        m.box((xs[0] - 40, y - 7, z + height), (xs[-1] + 40, y + 7, z + height + 20), "oak")
    x = xs[0] - 34
    while x < xs[-1] + 34:
        m.detail_box((x, ys[0] - 44, z + height + 20.3), (x + 7, ys[-1] + 44, z + height + 36), "oak", bevel=0)
        x += 34


def rug(m, lo, hi, z, stripes):
    """Stripes across x, with a pale border."""
    m.detail_box((lo[0], lo[1], z - 0.5), (hi[0], hi[1], z + 0.35), "white", bevel=0)
    x, share = lo[0] + 8, (hi[0] - lo[0] - 16) / sum(w for w, _ in stripes)
    for width, material in stripes:
        m.detail_box((x, lo[1] + 6, z - 0.4), (x + width * share, hi[1] - 6, z + 0.6), material, bevel=0)
        x += width * share


def lattice(m, x0, x1, y0, y1, z0, z1, pitch=32, bar=6):
    """A screen of white bars in a wall along x, thin enough for the sun to pass."""
    count, rows = round((x1 - x0) / pitch), round((z1 - z0) / pitch)
    for i in range(1, count):
        x = x0 + (x1 - x0) * i / count
        m.detail_box((x - bar / 2, y0, z0 - 1), (x + bar / 2, y1, z1 + 1), "white", bevel=0, lm=8)
    for k in range(1, rows):
        z = z0 + (z1 - z0) * k / rows
        m.detail_box((x0 - 1, y0 + 1, z - bar / 2), (x1 + 1, y1 - 1, z + bar / 2), "white", bevel=0, lm=8)


def rail(m, points, height=38, posts=1):
    """A thin brass handrail over points on the floor."""
    m.tube([add(p, (0, 0, height)) for p in points], 1.5, "gold", sides=7)
    for a, b in zip(points, points[1:]):
        for k in range(posts):
            p = tuple(u + (v - u) * (k + 0.5) / posts for u, v in zip(a, b))
            m.tube([p, add(p, (0, 0, height))], 1.0, "gold", sides=5)


def bollard(m, at):
    m.column(at, 7, 16, "dark", sides=8, kind="detail", bevel=0)
    m.column(add(at, (0, 0, 16)), 10, 5, "dark", sides=8, kind="detail", bevel=0)
