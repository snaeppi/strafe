"""The ramps: thin tiled shells with a line of cold light on the crest, carried from below. Inside they are
warm: frames, a walkway for whoever changes the lamps, and light."""

import math

import course
from geom import lerp
from monoliths import AMBER, FOOT, PEARL, arch, mast

PLATE = 26  # thickness of a shell
GAP = 7  # between a shell and the frames under it, so that light gets in and no seam stays black


def heading(p):
    return math.degrees(p.heading)


def sections(ramp):
    """Points of the line at which the ramp has turned by 2 degrees or run for 512 units. Long pieces ride
    smoother than short ones, and at 2 degrees a joint costs less than a thousandth of the speed."""
    kept, since, run = [ramp.points[0]], 0.0, 0.0
    for a, b in zip(ramp.points, ramp.points[1:]):
        since += math.degrees(math.hypot(b.heading - a.heading, b.pitch - a.pitch))
        run += math.dist(a.position, b.position)
        if since >= 2 or run >= 512:
            kept.append(b)
            since = run = 0.0
    if kept[-1] is not ramp.points[-1]:
        kept[-1 if since < 1 and run < 160 and len(kept) > 1 else len(kept):] = [ramp.points[-1]]
    return kept


def spread(ramp, spacing):
    """Points of the ramp about `spacing` apart, half of that from its ends."""
    count = max(1, round(len(ramp.points) * course.STEP / spacing))
    return [ramp.points[round((i + 0.5) / count * (len(ramp.points) - 1))] for i in range(count)]


class Section:
    """Cross-section of a face, as (away from the crest, up)."""
    def __init__(self, r):
        a = math.radians(r.angle)
        self.height, self.run = r.height, r.height / math.tan(a)
        self.under_crest, self.under_lip = PLATE / math.cos(a), PLATE / math.sin(a)

    def shell(self, side):
        """The profile to sweep, and the numbers of its tiled and its inner edge."""
        h, run = self.height, self.run
        if side > 0:
            return [(0, 0), (0, -self.under_crest), (run - self.under_lip, -h), (run, -h)], 3, 1
        return [(0, 0), (-run, -h), (self.under_lip - run, -h), (0, -self.under_crest)], 0, 2

    def inside(self, deep, z):
        """How far from the middle a surface lies that is `deep` under the inner face, at height z."""
        tangent = self.height / self.run
        return (-z - self.under_crest - deep * math.hypot(1, tangent)) / tangent


def build(m, r, clearance):
    path = [r.crest(p) for p in sections(r)]
    sides = (r.side, -r.side) if r.both else (r.side,)
    shape = Section(r)
    for side in sides:
        profile, face, inner = shape.shell(side)
        m.sweep(path, profile, "basalt", materials={face: "tile", inner: "lining"}, bevel=0, lm=12)
        for p in spread(r, 720):
            lamp_arm(m, r, p, side, shape)
    crest = [lerp(path[0], path[1], 0.02)] + path[1:-1] + [lerp(path[-1], path[-2], 0.02)]
    m.detail_sweep(crest, [(2.5, -3), (1.5, 1.5), (-1.5, 1.5), (-2.5, -3)], "crest", bevel=0)
    for p, out in ((r.points[0], -1), (r.points[-1], 1)):
        for side in sides:
            edge_light(m, r, p, side, shape, out)
    if r.both:
        hall(m, r, shape)
    else:
        for number, p in enumerate(spread(r, 360)):
            fin(m, r, p, shape, lit=number % 2 == 0)
    stands = [p for p in spread(r, 1700) if pylon(m, r, p, shape, clearance)]
    if r.name[0] == "2":
        mast(m, r, shape, clearance, course.STEP)
    if r.name[0] == "3":
        for a, b in zip(stands, stands[1:]):
            i, j = r.points.index(a), r.points.index(b)
            if (j - i) * course.STEP < 2000:  # no pylon is missing between them
                arch(m, [under(r, r.points[i + (j - i) * k // 14], shape) for k in range(15)])


def edge_light(m, r, p, side, shape, out):
    """A line of light on the end of a shell, so that the way on is drawn into the dusk."""
    with m.at(r.crest(p), heading(p)):
        m.strip((out, -side * 6, -shape.under_crest * 0.5 - 8),
                (out, -side * (shape.run - 14), -shape.height + 8), "crest", width=5, facing=(out, 0, 0))


def hall(m, r, shape):
    """What is under two shells: frames all along, close together and lit where one can look in, and there
    a walkway."""
    h = shape.height
    points = r.points
    size = (len(points) - 1) * course.STEP
    at = lambda s: points[min(max(round(s / course.STEP), 0), len(points) - 1)]
    near = [70, 230, 390, 550, 710, 870, 1030]
    for number, s in enumerate(near):
        frame(m, r, at(s), shape, -1 if number % 2 == 0 else 0)
    for s in (size - 70, size - 230):
        frame(m, r, at(s), shape, 1 if s == size - 70 else 0)
    middle = size - near[-1] - 230
    count = max(1, round(middle / 420))
    for i in range(1, count):
        p = at(near[-1] + middle * i / count)
        with m.at(r.crest(p), heading(p)):
            reach = shape.inside(2, -0.62 * h)
            m.tube([(0, -reach, -0.62 * h), (0, reach, -0.62 * h)], 9, "basalt", sides=6)
    for s in (150, 470, 790, size - 150):
        p = at(s)
        with m.at(r.crest(p), heading(p)):
            for side in (-1, 1):
                m.lamp((0, side * shape.inside(70, -0.72 * h), -0.72 * h), AMBER, 3.2 if s < 1000 else 2.4, radius=12)
    way = [r.crest(at(s)) for s in range(40, 1100, 120)]
    floor = 36 - h
    m.detail_sweep(way, [(-30, floor), (30, floor), (30, floor + 5), (-30, floor + 5)], "deck", bevel=0, lm=16)
    for side in (-1, 1):
        m.tube([(x, y, z + floor + 44) for x, y, z in _beside(way, side * 28)], 1.6, "bronze", sides=5)


def _beside(path, away):
    """The points of a path, moved to its left."""
    out = []
    for k, p in enumerate(path):
        a, b = path[max(k - 1, 0)], path[min(k + 1, len(path) - 1)]
        size = math.dist(a[:2], b[:2])
        out.append((p[0] - (b[1] - a[1]) / size * away, p[1] + (b[0] - a[0]) / size * away, p[2]))
    return out


def frame(m, r, p, shape, lit):
    """A triangle of basalt just under both shells. lit: the end (-1 or 1) towards which light shows, or 0."""
    top, low = -shape.under_crest - 22, 16 - shape.height
    with m.at(r.crest(p), heading(p)):
        for s in (-1, 1):
            m.hull([(x, s * shape.inside(deep, z), z) for x in (-6, 6)
                    for deep, z in ((GAP, top), (28, top - 30), (GAP, low), (28, low))],
                   "basalt", kind="detail", bevel=0, lm=20)
            if lit:
                y0, y1 = (s * shape.inside(18, z) for z in (top - 48, low + 30))
                m.strip((lit * 6, y0, top - 48), (lit * 6, y1, low + 30), "warm", width=5, facing=(lit, 0, 0))
        reach = shape.inside(GAP + 3, low + 12)
        m.detail_box((-8, -reach, low + 3), (8, reach, low + 25), "basalt", bevel=0, lm=20)


def fin(m, r, p, shape, lit):
    """What stiffens a single shell, with a lamp that shines on its back."""
    h, run = shape.height, shape.run
    with m.at(r.crest(p), heading(p)):
        s, a = -r.side, math.radians(r.angle)
        gap_y, gap_z = GAP * math.sin(a), GAP * math.cos(a)
        m.hull([(x, s * y, z) for x in (-6, 6) for y, z in
                ((3 - gap_y, -gap_z - shape.under_crest - 1), (run - shape.under_lip - 2 - gap_y, -gap_z - h + 1),
                 (run * 0.30, -h + 1), (-24, -h * 0.52), (-24, -shape.under_crest - 10))],
               "basalt", kind="detail", bevel=0, lm=24)
        if lit:
            m.detail_box((11, s * 10, -h * 0.80), (23, s * 22, -h * 0.62), "warm", bevel=0)
            m.lamp((60, -s * 40, -h * 0.72), AMBER, 3.0, radius=12)


def lamp_arm(m, r, p, side, shape):
    """An arm that reaches out from under the ramp and bends up beyond its lower lip, with a lamp that
    lights the face."""
    h, run = shape.height, shape.run
    s = -side
    lip = run + 112
    with m.at(r.crest(p), heading(p)):
        m.tube([(0, s * run * 0.45, -h - 16), (0, s * (run + 34), -h - 40), (0, s * (lip - 14), -h + 6),
                (0, s * lip, -h + 96), (0, s * lip, -h + 236)], 5, "basalt", sides=8)
        m.tube([(0, s * run * 0.45, -h - 16), (0, s * run * 0.45, -h * 0.62)], 5, "basalt", sides=8)
        m.detail_box((-46, s * lip - 5, -h + 234), (46, s * lip + 5, -h + 246), "basalt")
        m.strip((-42, s * (lip - 5), -h + 240), (42, s * (lip - 5), -h + 240), "white", width=8, facing=(0, -s, -0.3))
        m.lamp((0, s * (lip - 18), -h + 238), PEARL, 6, radius=10, target=(0, s * run * 0.5, -h * 0.5), cone=150)


def under(r, p, shape):
    """Where a ramp rests on what carries it."""
    across = 0.0 if r.both else r.side * 0.40 * shape.run
    x, y, z = r.crest(p)
    return (x + math.sin(p.heading) * across, y - math.cos(p.heading) * across,
            z - r.height * (0.66 if r.both else 0.97))


def pylon(m, r, p, shape, clearance):
    """A blade of basalt from the clouds to the ramp, with a head that takes the shell. False if it would
    stand in the way of a lower ramp."""
    x, y, top = under(r, p, shape)
    if clearance(x, y, top - 1100) < 640:
        return False
    with m.at((x, y, 0), heading(p)):
        m.hull([(u, v, FOOT) for u in (-150, 150) for v in (-34, 34)] +
               [(u, v, top - 60) for u in (-62, 62) for v in (-15, 15)], "basalt", lm=32)
        m.box((-78, -34, top - 60), (78, 34, top), "basalt")
    return True
