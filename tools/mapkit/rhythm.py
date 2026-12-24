"""Where hop blocks go, so that they fit the speed of a player who gains some with every hop."""

import math

RUN, GAIN = 250, 20  # speed at the edge of a platform, and what a hop adds. Recorded players gain 30
JUMP = 302           # upward speed of a jump, gravity is 800


def flight(speed, rise=0.0):
    """How far a hop carries to a surface that lies `rise` higher."""
    return speed * (JUMP + math.sqrt(JUMP * JUMP - 1600 * rise)) / 800


def rhythm(length, top, height=lambda s: 0.0, gain=GAIN, arrive=70):
    """Hop blocks over a gap: [(distance of the centre from the near edge, length of the block)].
    top: the speed at which the spacing stops to grow. height(s): of the surface, s from 0 to 1."""
    def steps(scale):
        at, k = 140 * scale, 0
        while True:
            yield at
            k += 1
            rise = 0.0
            for _ in range(3):  # the height difference depends on the distance and the other way round
                step = scale * flight(min(RUN + GAIN / 2 + gain * k, top), rise)
                rise = height(min((at + step) / length, 1)) - height(min(at / length, 1))
            at += step

    def landing(scale, count):
        """Where the hop after `count` blocks comes down."""
        walk = steps(scale)
        return [next(walk) for _ in range(count + 1)][-1]

    count = next(n for n in range(1, 99) if landing(1, n) >= length + arrive)
    low, high = 0.5, 1.0
    for _ in range(40):
        middle = (low + high) / 2
        low, high = (low, middle) if landing(middle, count) > length + arrive else (middle, high)
    walk = steps(low)
    centres = [next(walk) for _ in range(count + 1)]
    return [(a, min(max(0.6 * (b - a), 144), 232)) for a, b in zip(centres, centres[1:])]


def spaced(first, steps):
    """Running total: first, first + steps[0], ..."""
    out = [first]
    for step in steps:
        out.append(out[-1] + step)
    return out


def along(points):
    """(length, f) of a line of points. f(s) is (x, y, yaw) at s units from its start."""
    marks = spaced(0.0, [math.dist(a, b) for a, b in zip(points, points[1:])])

    def at(s):
        i = next((i for i, m in enumerate(marks[1:]) if m >= s), len(points) - 2)
        (x0, y0), (x1, y1) = points[i], points[i + 1]
        t = (s - marks[i]) / (marks[i + 1] - marks[i])
        return x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, math.degrees(math.atan2(y1 - y0, x1 - x0))
    return marks[-1], at
