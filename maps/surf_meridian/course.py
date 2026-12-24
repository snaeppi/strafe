"""The line a surfer rides through Meridian, and the ramps that follow from it.

The course is one smooth curve, the path of the player's feet. On a ramp its slope and turn are
designed. In a gap it is the flight of a player with the intended speed. A crest lies beside the
curve, on its left (the player rides the right face) or on its right. The rider therefore changes
sides without swerving, and every ramp begins just below the flight of the careful rider. Faster players
land further along the same ramp.

Both the careful and the good rider start each stage from a standstill. The good one gains speed all the
way. The careful one steers cleanly but only loses speed, as a test player with an unsteady hand does, and
must still reach every platform. Someone who comes from the stage before keeps the speed of the platform:
that is the flowing run.

Run this file to print what every ramp asks of the careful rider, of the good one, of 125% of that speed,
and of the flowing run.
"""

import math
from dataclasses import dataclass, field

GRAVITY = 800.0
RUN = 250.0
FAST = 1.25
GAIN = 40000.0  # what good surfing adds to speed squared per second
LOSS = 30000.0  # what careful surfing takes from it
STEP = 16.0


@dataclass
class Point:
    position: tuple
    heading: float   # radians, 0 = +x, positive to the left
    pitch: float     # radians, positive climbs
    speed: float         # of the good rider
    slow: float = 0.0    # of the careful rider
    bend: float = 0.0    # turn per unit to the left
    lift: float = 0.0    # change of pitch per unit


@dataclass
class Ramp:
    name: str
    side: int            # +1: the right face, with the crest on the left. -1: the left face
    angle: float
    height: float
    depth: float         # sideways distance from the crest to the rider
    both: bool           # has a second face
    points: list = field(default_factory=list)
    entry: dict = field(default_factory=dict)   # who -> (distance flown, speed into the face, speed)

    def crest(self, point):
        return along_face(self, point, 0.0)


def direction(heading, pitch=0.0):
    return (math.cos(pitch) * math.cos(heading), math.cos(pitch) * math.sin(heading), math.sin(pitch))


def normal_of(ramp, point):
    """Of the ridden face, pointing up."""
    t = direction(point.heading, point.pitch)
    a = math.radians(ramp.angle)
    left = (-math.sin(point.heading), math.cos(point.heading))
    e = (left[0] * ramp.side * math.cos(a), left[1] * ramp.side * math.cos(a), math.sin(a))  # to the crest
    n = (t[1] * e[2] - t[2] * e[1], t[2] * e[0] - t[0] * e[2], t[0] * e[1] - t[1] * e[0])
    size = math.copysign(math.sqrt(sum(c * c for c in n)), n[2])
    return tuple(c / size for c in n)


def along_face(ramp, point, across):
    """The point of the surface `across` units to the side of the crest, next to `point`."""
    n = normal_of(ramp, point)
    lifted = (16 * (abs(n[0]) + abs(n[1])) + 0.07) / n[2]  # the player's box rests on its lower corner
    slope = math.tan(math.radians(ramp.angle))
    left = (-math.sin(point.heading), math.cos(point.heading))
    x, y, z = point.position
    move = ramp.side * (ramp.depth - across)
    return (x + left[0] * move, y + left[1] * move, z - lifted + slope * (ramp.depth - across))


class Course:
    def __init__(self, position, heading, speed=RUN):
        self.at = Point(tuple(map(float, position)), math.radians(heading), 0.0, speed, speed)
        self.ramps, self.line = [], []
        self.exit = None
        self.carried = 0.0  # speed squared that the flowing run has on top

    def flowing(self, speed):
        """Speed of the flowing run, as a share of the intended speed."""
        return math.sqrt(speed * speed + self.carried) / speed

    def restart(self, position, heading, speed=RUN):
        """Continues from the edge of a platform."""
        level = self.at.speed * self.flowing(self.at.speed) * math.cos(self.at.pitch)  # a landing stops the fall
        self.carried = level * level - speed * speed
        self.at = Point(tuple(map(float, position)), math.radians(heading), 0.0, speed, speed)

    # ---- Flight ----

    def fly(self, distance, drop=24.0, turn=0.0):
        """A gap. The next ramp starts after `distance`, `drop` below the careful rider."""
        self.exit = self.at
        self.gap, self.drop, self.turn = distance, drop, math.radians(turn)

    def _height(self, speed, x):
        """Of a flight above its beginning after x units."""
        e = self.exit
        level = speed * math.cos(e.pitch)
        return x * math.tan(e.pitch) - GRAVITY * x * x / (2 * level * level)

    def land(self, distance, fall):
        """Flies on to a platform `fall` below the exit. Keeps where the careful rider, the
        good one, 125% of that speed and the flowing run land."""
        e, out = self.at, []
        for speed in (e.slow, e.speed, e.speed * FAST, e.speed * self.flowing(e.speed)):
            level, up = speed * math.cos(e.pitch), speed * math.sin(e.pitch)
            t = (up + math.sqrt(up * up + 2 * GRAVITY * fall)) / GRAVITY
            out.append(level * t)
        self.landing = out
        x, y, z = e.position
        d = direction(e.heading)
        for i in range(1, 9):
            s = out[1] * i / 8
            self.exit = e
            self.line.append(Point((x + d[0] * s, y + d[1] * s, z + self._height(e.speed, s)), e.heading,
                                   e.pitch, e.speed, e.slow))
        return (x + d[0] * distance, y + d[1] * distance, z - fall)

    # ---- Ramps ----

    @staticmethod
    def _ridden(points, i, step, first, squared, change):
        """Speed at point i after landing on point `first`. Surfing changes it by `change` a second."""
        down = 2 * GRAVITY * (points[first].position[2] - points[i].position[2])
        seconds = max(i - first, 0) * step / math.sqrt(squared)
        return math.sqrt(max(squared + down + change * seconds, 100.0))

    def ride(self, name, side, length, turn=0.0, pitch=(0.0, 0.0), angle=55.0, height=384.0, depth=None,
             both=True, ease=0.25):
        """side: "right" or "left" face. turn: degrees to the left over the whole ramp. pitch: degrees
        at equal steps along it."""
        ramp = Ramp(name, 1 if side == "right" else -1, angle, height,
                    depth or 0.46 * height / math.tan(math.radians(angle)), both)
        e = self.exit
        x, y, z = e.position
        middle = e.heading + self.turn / 2
        begin = (x + math.cos(middle) * self.gap, y + math.sin(middle) * self.gap,
                 z + self._height(e.slow, self.gap) - self.drop)
        slopes = [math.radians(p) for p in pitch]
        count = max(2, round(length / STEP))
        step = length / count
        p = Point(begin, e.heading + self.turn, slopes[0], 0.0)
        # Where the flight at the intended speed ends, and with it the speed on the ramp.
        turned = math.radians(turn) / length / (1 - ease)
        points = []
        for i in range(count + 1):
            t = i / count
            bend = turned * min(1.0, t / ease, (1 - t) / ease) if ease else turned
            points.append(Point(p.position, p.heading, _smooth(slopes, t), 0.0, 0.0, bend))
            q = points[-1]
            d = direction(q.heading + bend * step / 2, q.pitch)
            p = Point(tuple(a + b * step for a, b in zip(p.position, d)), q.heading + bend * step, 0, 0)
        for a, b in zip(points, points[1:]):
            a.lift = (b.pitch - a.pitch) / step
        points[-1].lift = points[-2].lift
        ramp.points = points
        landed = {}
        for who, speed in (("slow", e.slow), ("good", e.speed), ("fast", e.speed * FAST),
                           ("flow", e.speed * self.flowing(e.speed))):
            for i, q in enumerate(points):
                s = self.gap + i * step * math.cos(q.pitch)
                if z + self._height(speed, s) <= q.position[2]:
                    break
            level = speed * math.cos(e.pitch)
            fall = speed * math.sin(e.pitch) - GRAVITY * s / level
            v = direction(q.heading)
            v = (v[0] * level, v[1] * level, fall)
            into = -sum(a * b for a, b in zip(v, normal_of(ramp, q)))
            ramp.entry[who] = (s, into, math.sqrt(sum(c * c for c in v)))
            landed[who] = i, max(sum(c * c for c in v) - max(into, 0) ** 2, 1)
        self.carried -= max(ramp.entry["flow"][1], 0) ** 2 - max(ramp.entry["good"][1], 0) ** 2
        for i, q in enumerate(points):
            q.speed, q.slow = (self._ridden(points, i, step, *landed[who], change)
                               for who, change in (("good", GAIN), ("slow", -LOSS)))
        self.ramps.append(ramp)
        self.line += points
        self.at = points[-1]
        return ramp


def _smooth(knots, t):
    """Smooth values through equally spaced knots, level at each of them."""
    k = min(int(t * (len(knots) - 1)), len(knots) - 2)
    u = t * (len(knots) - 1) - k
    return knots[k] + (knots[k + 1] - knots[k]) * u * u * (3 - 2 * u)


def push(ramp, point, speed):
    """Acceleration up the face, from the strafe key, that keeps a rider at one height. Holding the key
    straight into the ramp gives about 2000 * cos(angle), and less than nothing means flying up."""
    a = math.radians(ramp.angle)
    weight = GRAVITY * math.cos(point.pitch) + speed * speed * point.lift
    inward = -ramp.side * speed * speed * point.bend  # towards where the face pushes
    return weight * math.sin(a) - inward * math.cos(a), weight * math.cos(a) + inward * math.sin(a)


def report(course):
    print(f"{'ramp':8}{'length':>7}{'careful':>13}{'good':>13}{'height':>13}   flown and speed into the "
          "face: careful, good, 125%      flowing: flown, into, speed   push needed: least, most   hold")
    for r in course.ramps:
        size = sum(math.dist(a.position, b.position) for a, b in zip(r.points, r.points[1:]))
        needs = [push(r, p, s) for p in r.points for s in (p.slow, p.speed, p.speed * FAST)]
        entry = "  ".join(f"{s:5.0f} {into:5.0f}" for s, into, _ in
                          (r.entry[k] for k in ("slow", "good", "fast")))
        flow = "{:5.0f} {:5.0f} {:5.0f}".format(*r.entry["flow"])
        z = [p.position[2] for p in r.points]
        print(f"{r.name:8}{size:7.0f}{r.points[0].slow:7.0f}{r.points[-1].slow:6.0f}"
              f"{r.points[0].speed:7.0f}{r.points[-1].speed:6.0f}{z[0]:7.0f}{z[-1]:6.0f}   "
              f"{entry}      {flow}   {min(n[0] for n in needs):8.0f}{max(n[0] for n in needs):6.0f}"
              f"   {min(n[1] for n in needs):6.0f}")


@dataclass
class Deck:
    """A calm platform. Local x runs along `yaw`, the direction a player arrives in, from the edge they
    cross first. The next stage starts at `leave`, a local point on another edge."""
    edge: tuple          # middle of the near edge
    yaw: float
    length: float
    width: float
    leave: tuple = (0.0, 0.0)
    turn: float = 0.0    # of the way out, against yaw
    landings: tuple = ()  # local x where the careful rider, the good one, 125% and the flowing run land

    def place(self, x, y, z=0.0):
        a = math.radians(self.yaw)
        return (self.edge[0] + x * math.cos(a) - y * math.sin(a),
                self.edge[1] + x * math.sin(a) + y * math.cos(a), self.edge[2] + z)

    @property
    def out(self):
        return self.yaw + self.turn


def stages():
    """(course, decks). Deck 0 is the start, deck 6 the harbour.

    The turns of the decks keep the stages apart: where one runs above another, they are 1600 units from
    each other, so that nobody falls into a later stage. Together they point the harbour at the glow."""
    decks = [Deck((-17000, -9500, 6120), 0, 1400, 1000, (1400, 0))]

    def leave(c, deck):
        c.restart(deck.place(*deck.leave), deck.out)
        c.fly(48, 28)

    def arrive(c, fall, length, width, **options):
        """A deck `fall` below the end of the last ramp, well before the careful rider comes down."""
        c.land(0, fall)
        e, d = c.at, direction(c.at.heading)
        x = max(120, c.landing[0] - 420)
        decks.append(Deck((e.position[0] + d[0] * x, e.position[1] + d[1] * x, e.position[2] - fall),
                          math.degrees(e.heading), length, width,
                          landings=tuple(round(s - x) for s in c.landing), **options))
        return decks[-1]

    c = Course(decks[0].edge, 0)
    leave(c, decks[0])
    c.ride("1a", "right", 2300, pitch=(-18, -11, -3), angle=53, height=448)
    c.fly(170)
    c.ride("1b", "right", 2100, pitch=(-5, -3, 1), angle=53, height=448)
    c.fly(190)
    c.ride("1c", "right", 2100, pitch=(-5, 0, 4), angle=53, height=448)
    c.fly(220)
    c.ride("1d", "right", 2700, pitch=(-5, -2, 3, 6, 4), angle=53, height=448)
    leave(c, arrive(c, 110, 1400, 1000, leave=(1400, 0)))

    c.ride("2a", "right", 2500, turn=-6, pitch=(-17, -11, -1), angle=54, height=448)
    c.fly(220, 60, turn=2)
    c.ride("2b", "left", 2100, turn=18, pitch=(-6, 0, 5), angle=54, height=448)
    c.fly(260, 60, turn=-2)
    c.ride("2c", "right", 2100, turn=-18, pitch=(-6, 0, 5), angle=54, height=448)
    c.fly(280, 60, turn=2)
    c.ride("2d", "left", 2100, turn=24, pitch=(-6, 1, 6), angle=54, height=448)
    c.fly(300, 60)
    c.ride("2e", "right", 2800, turn=-12, pitch=(-5, 1, 6, 8, 4), angle=54, height=448)
    leave(c, arrive(c, 110, 1500, 1000, leave=(1500, 0), turn=50))

    c.ride("3a", "left", 7000, turn=70, pitch=(-18, -11, -3, 2), angle=55, height=448, both=False)
    c.fly(320, 60)
    c.ride("3b", "right", 7000, turn=-52, pitch=(-5, 1, 5), angle=55, height=448, both=False)
    c.fly(340, 60)
    c.ride("3c", "left", 6000, turn=125, pitch=(-5, 1, 4, 5, 3), angle=55, height=448, both=False)
    leave(c, arrive(c, 110, 1500, 1000, leave=(1500, 0)))

    c.ride("4a", "left", 1500, pitch=(-20, -27, -10), angle=56, height=448)
    c.fly(420, 60)
    c.ride("4b", "left", 5200, turn=80, pitch=(-25, -8, 3, 9), angle=56, height=512, both=False)
    c.fly(360, 90)
    c.ride("4c", "right", 2600, turn=-20, pitch=(4, 11, 7), angle=55, height=448)
    c.fly(300, 60)
    c.ride("4d", "left", 2600, turn=14, pitch=(2, 7, 3), angle=55, height=448)
    leave(c, arrive(c, 110, 1700, 1000, leave=(1700, 0), turn=10))

    c.ride("5a", "left", 3400, turn=24, pitch=(-18, -13, 0), angle=55, height=448, both=False)
    c.fly(300)
    for name, radius in (("5b", 2150), ("5c", 2400), ("5d", 2700), ("5e", 3000)):
        c.ride(name, "left", radius * math.radians(98) * 1.08, turn=98, pitch=(-5, -2, 1), angle=57,
               height=448, both=False, ease=0.08)
        c.fly(300)
    c.ride("5f", "left", 5600, turn=22, pitch=(-3, 3, 7, 8, 3), angle=55, height=448, both=False)
    leave(c, arrive(c, 110, 1500, 1000, leave=(1500, 0)))

    c.ride("6a", "right", 5000, turn=-8, pitch=(-16, -18, -9, -3), angle=55, height=448)
    c.fly(300, 40)
    c.ride("6b", "left", 2600, turn=14, pitch=(-5, -1, 4), angle=55, height=448)
    c.fly(320, 40)
    c.ride("6c", "right", 2600, turn=-14, pitch=(-4, 0, 4), angle=55, height=448)
    c.fly(320, 40)
    c.ride("6d", "left", 2600, turn=6, pitch=(-4, 1, 6), angle=55, height=448)
    arrive(c, 100, 3600, 1600)
    return c, decks


def plot(course, decks, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    figure, (plan, side) = plt.subplots(2, 1, figsize=(13, 17), height_ratios=(3, 1))
    distance = 0.0
    for r in course.ramps:
        xs, ys = zip(*(p.position[:2] for p in r.points))
        plan.plot(xs, ys, lw=1, color="#888")
        cx, cy = zip(*(r.crest(p)[:2] for p in r.points))
        plan.plot(cx, cy, lw=3, color="#2563c9" if r.side > 0 else "#d9622b")
        plan.text(xs[len(xs) // 2], ys[len(ys) // 2], f"{r.name}\n{r.points[-1].speed:.0f}", fontsize=8)
        s = [distance + i * math.dist(r.points[0].position[:2], r.points[1].position[:2]) for i in range(len(xs))]
        side.plot(s, [p.position[2] for p in r.points], lw=2)
        distance = s[-1] + 300
    for number, d in enumerate(decks):
        outline = [d.place(x, y)[:2] for x, y in ((0, -d.width / 2), (d.length, -d.width / 2),
                                                  (d.length, d.width / 2), (0, d.width / 2), (0, -d.width / 2))]
        plan.plot(*zip(*outline), color="black")
        plan.text(*d.place(d.length / 2, 0)[:2], f"{number}: {d.edge[2]:.0f}")
    plan.set_aspect("equal")
    plan.grid(alpha=0.3)
    side.grid(alpha=0.3)
    figure.tight_layout()
    figure.savefig(path, dpi=70)


if __name__ == "__main__":
    import sys
    made, platforms = stages()
    report(made)
    for number, d in enumerate(platforms):
        print(number, tuple(round(v) for v in d.edge), f"heading {d.yaw:.0f}, out {d.out:.0f}")
    if len(sys.argv) > 1:
        plot(made, platforms, sys.argv[1])
