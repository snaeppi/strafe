"""The plan of Solstice: where the route runs. map.py builds the sanctuary around it.

Eight stages lead clockwise around a sea cove. The upper ring lies at UP: a viaduct (0), a hemicycle
(1), a terrace on the cliff (2), a hypostyle hall (3) and a gallery (4). A spiral around a light well
(5) leads down to the pool (6). Its last platform, the orchestra, starts a causeway (7) that runs
through the gate in the viaduct straight at the sun.

The blocks of a stage stand as far apart as a player flies who leaves the platform at a run and gains
speed with every hop, so the rhythm starts close and opens up. On the upper ring they hang like a
bridge between two platforms: every platform overlooks its stage, and nobody has to stop for stairs.
"""

import math
from dataclasses import dataclass

from rhythm import along, rhythm

UP, LOW, SEA = 1088, 64, 0
BALCONY = 272                         # height of the platform between spiral and pool

CURVE, R = (2560, 4608), 2560         # hemicycle: centre and radius of the route
TERRACE_Y = CURVE[1] + R
HALL = (8144, 6788)                   # first of the columns that the route weaves around
WAVE, BEND, BENDS = 300, 912, 5       # amplitude of the weave, length and number of its bends
CORNER_Y = HALL[1] - BEND * BENDS - 688  # north edge of the platform between hall and gallery
GALLERY_Y = 1220
WELL, RING = (2380, 1980), 760        # light well: centre, and radius of the spiral around it
ORCHESTRA, ORCHESTRA_R = (1620, 6000), 352
GATE = (0, 4288)                      # where the causeway crosses the viaduct
SUN = 180 + math.degrees(math.atan2(ORCHESTRA[1] - GATE[1], ORCHESTRA[0] - GATE[0]))


@dataclass(frozen=True)
class Hop:
    x: float
    y: float
    z: float     # of the surface that the player lands on
    yaw: float   # direction of travel
    length: float = 144
    width: float = 160


def polar(center, radius, angle):
    a = math.radians(angle)
    return center[0] + radius * math.cos(a), center[1] + radius * math.sin(a)


def sag(depth):
    """Hangs `depth` below both ends."""
    return lambda s: -depth * math.sin(math.pi * s)


def row(points, base, top, height, width):
    """The hop blocks along a line of points, from the edge of one platform to the edge of the next."""
    total, at = along(points)
    out = []
    for s, length in rhythm(total, top, height):
        x, y, yaw = at(s)
        out.append(Hop(x, y, round(base + height(s / total)), yaw, round(length), width))
    return out


# ---- 0 Viaduct: a straight start ----

VIADUCT = row([(0, 256), (0, 3904)], UP, 420, sag(72), 192)

# ---- 1 Hemicycle: a gentle curve ----

HEMICYCLE = row([polar(CURVE, R, 180 - a) for a in range(91)] + [(2928, TERRACE_Y)], UP, 420, sag(80), 176)

# ---- 2 Terrace: gaps that open up to a sprint ----

TERRACE = row([(3440, TERRACE_Y), (7760, TERRACE_Y)], UP, 450, sag(88), 176)

# ---- 3 Hall: around the columns ----


def wave(s):
    """The weave, s bends after its start."""
    return HALL[0] + WAVE * math.cos(math.pi * s), HALL[1] - BEND * s


HYPOSTYLE = row([(HALL[0] + WAVE, HALL[1] + 60)] + [wave(k / 40) for k in range(40 * BENDS + 1)] +
                [(HALL[0] - WAVE, CORNER_Y)], UP, 410, sag(72), 200)

# ---- 4 Gallery: up and down ----


def swell(s):
    """Three slow climbs, each with a quick way down."""
    t = s * 3 % 1
    return 72 * (t / 0.75 if t < 0.75 else (1 - t) / 0.25)


GALLERY = row([(7464, GALLERY_Y), (WELL[0] + 860, GALLERY_Y)], UP, 420, swell, 176)

# ---- 5 Spiral: down around the light well ----

RIM, TURN = -96, 444  # angle of the upper platform's edge, and degrees from there to the balcony
POOL_X = WELL[0] - RING


def slope(angle):
    """Height of the spiral after `angle` degrees."""
    return UP - (UP - BALCONY) * min(angle / TURN, 1)


SPIRAL_LENGTH = math.radians(TURN) * RING + 118
SPIRAL = [(RIM - math.degrees(s / RING), round(slope(math.degrees(s / RING))), length)
          for s, length in rhythm(SPIRAL_LENGTH, 390, lambda s: (BALCONY - UP) * s)]  # (angle, height, length)

# ---- 6 Pool: a line across the water ----

POOL = row([(POOL_X, WELL[1] + 960), (POOL_X, ORCHESTRA[1] - ORCHESTRA_R)], BALCONY, 400,
           lambda s: (LOW - BALCONY) * s, 160)

# ---- 7 Causeway: fast, into the sun. Distances from the middle of the orchestra ----

FINISH = 6890
CAUSEWAY = [(ORCHESTRA_R + s, max(length, 176)) for s, length in rhythm(FINISH - ORCHESTRA_R, 470)]
