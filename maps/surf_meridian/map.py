"""Meridian: ceramic ramps between basalt monoliths above a sea of clouds, at blue hour.

course.py holds the line of play. Everything else is built around it: ramps.py, monoliths.py, harbour.py
and clouds.py.
"""

import math
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import clouds  # noqa: E402
import course  # noqa: E402
import harbour  # noqa: E402
import monoliths  # noqa: E402
import platforms  # noqa: E402
import ramps as shells  # noqa: E402
from mapkit import Map  # noqa: E402

GLOW = -3  # azimuth of the afterglow, behind the harbour
DOORS = (1, -1, 1, 1, 1, -1)  # side of each platform on which its house stands

m = Map("surf_meridian", title="Meridian", preset="surf", lightmap=16, exposure=0.3)
m.sky("blue_hour", sun_azimuth=GLOW, sky_strength=0.15, sun_strength=0)
m.fog(density=8e-4, falloff=2.8e-3, color=(0.27, 0.28, 0.46))
m.material("tile", "ramp_tile")
m.material("stone", "rock", color=(0.36, 0.37, 0.41))
m.material("far stone", "rock", color=(0.24, 0.25, 0.31), normal=0.6)
m.materials["far stone"].haze = (0.022, 0.022, 0.038)  # which the low mist does not give to what is tall
m.material("deck", "concrete_floor", color=(0.62, 0.60, 0.58), variation=0)
m.material("lining", "concrete_floor", color=(0.70, 0.56, 0.44), variation=0)
m.plain("bronze", (0.52, 0.33, 0.17), roughness=0.38, metallic=1, surface="metal")
m.plain("pearl", (0.72, 0.71, 0.70), roughness=0.35)
m.plain("hull", (0.09, 0.13, 0.18), roughness=0.25)
clouds.material(m, "cloud")
# What is left of the sunset: a wide soft light from under the horizon, on every slope that faces the glow.
m.lamp((150000, -11000, 9500), "#ff9a62", 0.10 * 1500 ** 2, radius=6000)
# The moon stands over the Eye. It is a lamp for the light map, not the sun of the engine: its light is faint
# and soft, and shadows that are computed for every pixel cost a third of the frame.
MOON = monoliths.toward(math.radians(GLOW - 150), math.radians(24))
m.lamp([150000 * c for c in MOON], "#bcd6ff", 0.10 * 1500 ** 2, radius=9000)
m.glow("moon", "#dfeaff", 6)
m.sphere([60000 * c for c in MOON], 850, "moon", segments=40)
m.glow("crest", "#c4e8ff", 16)
m.glow("white", "#fff3e4", 20)
m.glow("warm", "#ffb060", 14)
m.glow("window", "#ffa550", 5)

line, decks = course.stages()
ramps = {r.name: r for r in line.ramps}
heading = shells.heading


def clearance(x, y, top):
    """Horizontal distance from a vertical thing to the nearest stretch of the line it could block."""
    near = [math.dist((x, y), p.position[:2]) for p in line.line if p.position[2] < top + 650]
    near += [math.dist((x, y), d.place(d.length * t, 0)[:2]) - d.width / 2 for d in decks for t in (0, 0.5, 1)
             if d.edge[2] < top + 650]
    return min(near, default=1e9)


for r in line.ramps:
    shells.build(m, r, clearance)

# ---- Platforms ----

dice = random.Random(11)
for number, d in enumerate(decks):
    half = d.width / 2
    with m.at(d.edge, d.yaw):
        if number < 6:
            monoliths.tower(m, d, dice)
            platforms.platform(m, d, DOORS[number], number + 1)
            x, y = d.leave
            a = math.radians(d.turn)
            m.spawn(number, (x - 260 * math.cos(a), y - 260 * math.sin(a), 1), yaw=d.turn)
        if number == 0:
            m.start((0, -half, 0), (d.length, half, 160))
        elif number < 6:
            m.checkpoint(number, (0, -half, 0), (d.length, half, 450))
        else:
            m.finish((0, -half, 0), (2300, half, 1100))

# ---- Monoliths ----

laps = [p.position for r in line.ramps if r.name in ("5b", "5c", "5d", "5e") for p in r.points]
HEART = tuple((min(p[k] for p in laps) + max(p[k] for p in laps)) / 2 for k in (0, 1))  # inside the spiral
monoliths.heart(m, HEART, dice)


def between(a, b, up=0.0):
    """Middle of the gap between two ramps, and the heading there."""
    p, q = ramps[a].points[-1], ramps[b].points[0]
    x, y, z = ((u + v) / 2 for u, v in zip(p.position, q.position))
    return (x, y, z + up), math.degrees((p.heading + q.heading) / 2)


monoliths.eye_slab(m, *between("4a", "4b", 130))
for a, b in (("1a", "1b"), ("1b", "1c"), ("1c", "1d"), ("2b", "2c"), ("2d", "2e"), ("3b", "3c")):
    (x, y, z), yaw = between(a, b)
    out = math.radians(yaw)
    if all(clearance(x - s * 705 * math.sin(out), y + s * 705 * math.cos(out), z - 1100) > 640 for s in (-1, 1)):
        monoliths.gate(m, (x, y, z), yaw)  # its blades stand in nobody's way farther down
taken = [(*HEART, 1560)] + [(*d.place(d.length / 2, 0)[:2], 1000) for d in decks]
monoliths.stacks(m, dice, taken, clearance, 46)

# ---- Clouds ----

run = [p.position[:2] for r in line.ramps if r.name[0] == "6" for p in r.points[::20]]
grid = clouds.grid()
sea = clouds.surface(*grid, run + [decks[6].place(x, 0)[:2] for x in range(0, 3600, 300)])
m.terrain(*grid, sea, "cloud", lm=clouds.texel)
clouds.rings(m)
harbour.harbour(m, decks[6], dice, sea)
harbour.beacons(m, [p for r in line.ramps if r.name in ("6b", "6c", "6d") for p in r.points], sea)

# ---- Falls ----

BELOW = 850  # units under the line where a fall ends
ROOM = 340   # over the line of a lower lap: up to its crest, a player and a hop


def catch(points, half=800):
    """Resets under a stretch of the line, but over the next lap of the spiral."""
    a, b = points[0], points[-1]
    yaw = math.atan2(b.position[1] - a.position[1], b.position[0] - a.position[0])
    size = math.dist(a.position[:2], b.position[:2])
    line_at = min(p.position[2] for p in points)
    bottom, top = line_at - BELOW - 160, line_at - BELOW

    def beside(p):
        x, y = p.position[0] - a.position[0], p.position[1] - a.position[1]
        along, across = x * math.cos(yaw) + y * math.sin(yaw), y * math.cos(yaw) - x * math.sin(yaw)
        return -180 < along < size + 180 and abs(across) < half + 260

    lower = [p.position[2] + ROOM for r in line.ramps for p in r.points
             if bottom - ROOM < p.position[2] < line_at - ROOM - 260 and beside(p)]
    if lower:
        bottom, top = max(lower), max(lower) + 60
    with m.at((a.position[0], a.position[1], 0), math.degrees(yaw)):
        m.reset((-80, -half, bottom), (size + 80, half, top))


for r in line.ramps:
    count = max(1, round(len(r.points) * course.STEP / 900))
    for i in range(count):
        n = len(r.points) - 1
        catch(r.points[n * i // count:n * (i + 1) // count + 1])
for d in decks[1:]:
    with m.at(d.edge, d.yaw):
        m.reset((-1300, -900, -BELOW - 160), (d.length + 500, 900, -BELOW))
m.reset((-60000, -60000, -700), (60000, 60000, -260))

# ---- The intended line, for the bot ----

for number, d in enumerate(decks):
    out = math.radians(d.out)
    x, y, z = d.place(*d.leave)
    if number == 0:
        m.route([d.place(d.length - 260, 0, 0), d.place(d.length - 60, 0, 0)])
    elif number < 6:
        m.route([d.place(300, 0, 0), d.place(d.length / 2, 0, 0),
                 (x - 80 * math.cos(out), y - 80 * math.sin(out), z)])
    else:
        m.route([d.place(300, 0, 0)])
        break
    for r in line.ramps:
        if int(r.name[0]) == number + 1:
            step = max(1, len(r.points) // max(2, round(len(r.points) * course.STEP / 320)))
            stops = [*r.points[4:-step // 2:step], r.points[-1]]
            m.route([(*p.position[:2], p.position[2] + 1, 120) for p in stops])

# ---- Reflections and viewpoints ----

m.probe((-9000, -9000, 8700), (-30000, -20000, 6700), (30000, 20000, 10300))
m.probe((HEART[0] - 1900, HEART[1] - 3500, 3300), (-30000, -20000, -1000), (30000, 20000, 6700))


def eye(name, r, share, up=64, back=0, side=0, look=None, pitch=None, fov=74):
    """A camera on the line, `share` of the way along a ramp, at the height of a surfer's eyes."""
    p = ramps[r].points[round(share * (len(ramps[r].points) - 1))]
    x, y, z = p.position
    a = p.heading
    m.camera(name, (x - back * math.cos(a) - side * math.sin(a), y - back * math.sin(a) + side * math.cos(a), z + up),
             heading(p) + (look or 0), -math.degrees(p.pitch) if pitch is None else pitch, fov)


def drop_in(name, d, back=200, pitch=8, look=0):
    x, y = d.leave
    a = math.radians(d.turn)
    with m.at(d.edge, d.yaw):
        m.camera(name, (x - back * math.cos(a), y - back * math.sin(a), 64), d.turn + look, pitch)


for n in range(6):
    drop_in(f"{n + 1}-drop", decks[n])
eye("1-ride", "1b", 0.35)
eye("2-ride", "2b", 0.7)
eye("3-ride", "3a", 0.75)
eye("4-ride", "4a", 0.9)
eye("5-ride", "5b", 0.5)
eye("6-ride", "6b", 0.5)
m.camera("over-start", (-19800, -13200, 6500), 31, 14)
m.camera("over-east", (22400, -20300, 5200), 138, 13)
m.camera("over-spiral", (HEART[0] - 5200, HEART[1] - 6400, 5200), 51, 16)
m.camera("over-harbour", (17400, -14100, 1700), 26, 9)
