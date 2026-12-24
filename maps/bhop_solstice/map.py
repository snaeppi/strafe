"""Solstice: a sanctuary of travertine and board-formed concrete around a sea cove, in low golden sun.

plan.py holds the route. The sanctuary is one ring of buildings: the start terrace in the south-west, a
viaduct across the mouth of the cove, a hemicycle, a terrace on the north cliff, a hypostyle hall in the
east, a gallery back west and a round tower with the light well. All of them stand on arches or walls
that rise from the sea to DECK, a floor below the hop blocks. The causeway crosses the cove along the
axis of the sun and ends at the sun gate, whose two fins leave a line of sunlight along the whole route.

pieces.py holds the parts that this file puts together, land.py the coast. What stands on a platform keeps 96
units away from the route, and everything else that is new to the eye has no collision.
"""

import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import land  # noqa: E402
from mapkit import Map, arc  # noqa: E402
from pieces import (agave, arcade, bar, beam, bench, border, brazier, circle, door, hop, inlay,  # noqa: E402
                    joints, landing, materials, pier, rail, rest, ring, sconce, sun, top, unseen)
from plan import (BALCONY, BEND, BENDS, CAUSEWAY, CORNER_Y, CURVE, FINISH, GALLERY, GALLERY_Y,  # noqa: E402
                  GATE, HALL, HEMICYCLE, HYPOSTYLE, LOW, ORCHESTRA, ORCHESTRA_R, POOL, POOL_X, R, RIM, SEA,
                  SPIRAL, SUN, TERRACE, TERRACE_Y, TURN, UP, VIADUCT, WAVE, WELL, polar, slope)
from rhythm import along, spaced  # noqa: E402

DECK = 752       # floor under the upper ring
BED = -160       # foot of everything that stands in the sea
BEAM = 1392      # underside of the beams on the upper ring
WX, WY = WELL
TOWER, TOWER_TOP = (1000, 1070), 1700  # inner and outer radius
DRUM = (430, 460)

m = Map("bhop_solstice", title="Solstice", preset="bhop", lightmap=10, exposure=0.5)
m.sky("golden", sun_azimuth=SUN)
m.fog(density=1.6e-5, falloff=5e-4)
m.water(SEA, (-40000, -40000), (40000, 40000), color="#0b3c45", density=0.9, waves=0.45)
materials(m)


# ---- 0 Start terrace and viaduct ----


def start_terrace():
    rest(m, 0, (-320, -640), (320, 256), UP, BED, (0, -400), 90, [(0, -400), (0, -100), (0, 150)])
    m.start((-320, -640, UP), (320, 256, UP + 128))
    m.wall((-320, -704, UP), (320, -640, BEAM), "boards", courses=(152,), bay=128, sides=("+y",))
    for x in (-276, 276):
        for y in (-330, -580):
            pier(m, x, y, UP, BEAM)
    m.box((-340, -720, BEAM), (340, -290, BEAM + 48), "cast")
    m.box((-346, -726, BEAM + 48), (346, -284, BEAM + 58), "stone")
    border(m, (-320, -640), (320, 256), UP)
    sun(m, (0, -110), UP, 120)
    inlay(m, [(0, 20), (0, 254)], UP)
    door(m, 0, -640, UP, 90)
    for side in (-1, 1):
        sconce(m, 150 * side, -640, UP + 170, 90)
        bench(m, 288 * side, -455, UP, 90 + 90 * side, 130)
        agave(m, 284 * side, -230, UP, seed=side + 1)
        brazier(m, 280 * side, 190, UP)
        rail(m, (313 * side, -286), (313 * side, 240), UP)


def viaduct():
    arcade(m, (0, 256), (0, 3440), 5, 512, 480, BED, DECK)
    for n, h in enumerate(VIADUCT):
        hop(m, h, DECK, n)
    rest(m, 1, (-256, 3904), (256, 4608), UP, DECK, (0, 4020), 90, [(0, 4000), (0, 4260), (0, 4520)])
    # The gate: half a circle over the water, which mirrors the other half.
    a, b = GATE[1] - 848, GATE[1] + 848
    m.arched_wall((0, a, BED), (0, b, BED), 512, DECK - 14 - BED, 1408, -BED, "boards", intrados="cast",
                  trim=28, accent="stone")
    bar(m, [(0, a, DECK - 14), (0, b, DECK - 14)], 528, 14, "stone")
    for y in (a + 72, b - 72):
        m.box((-268, y - 80, BED), (268, y + 80, 34), "dark")
    for k in range(17):
        pier(m, -214, 340 + 256 * k, DECK, BEAM)
    m.box((238, 256, DECK), (254, 3914, DECK + 38), "stone", kind="detail")
    border(m, (-256, 3904), (256, 4608), UP)
    inlay(m, [(0, 3950), (0, 4606)], UP)
    rail(m, (249, 4080), (249, 4500), UP)
    for y in (4300, 4570):
        agave(m, 215, y, UP, seed=y)
    brazier(m, -214, 4570, UP)


def hemicycle():
    # The walls behind the seats are divided at the height of the seat in front, so that the dark behind it
    # stays out of the light above it.
    ring(m, CURVE, R - 250, R + 250, BED, 560, 90, 167.9, "boards")
    ring(m, CURVE, R - 250, R + 250, 560, DECK - 14.25, 90, 167.9, "boards")
    ring(m, CURVE, R - 262, R + 262, DECK - 14.25, DECK - 0.25, 90, 167.9, "stone")
    ring(m, CURVE, R - 256, R - 240, DECK - 0.25, DECK + 38, 90, 167.9, "stone", kind="detail")
    for n, h in enumerate(HEMICYCLE):
        hop(m, h, DECK - 0.25, n)
    for k in range(3):  # giant seats down to the orchestra
        r, z = R - 250 - 85 * k, 560 - 200 * k
        for low, high in ((BED, z - 200), (z - 200, z - 12)) if k < 2 else ((BED, z - 12),):
            ring(m, CURVE, r - 85, r, low, high, 88, 162 - 6 * k, "boards")
        ring(m, CURVE, r - 91, r, z - 12, z, 88, 162 - 6 * k, "stone")
    angles = [176 - 5.28 * k for k in range(16)]
    for a in angles:
        pier(m, *polar(CURVE, R + 216, a), DECK - 0.25, BEAM, yaw=a)
    beam(m, [(-216, 256, BEAM), (-216, CURVE[1], BEAM)] +
         [p for p in arc((*CURVE, BEAM), R + 216, 177.5, angles[-1] - 2)])


# ---- 2 Terrace on the north cliff ----


def terrace():
    y = TERRACE_Y
    m.box((2480, y - 250, BED), (2928, y + 250, DECK - 14), "boards")
    m.box((2480, y - 262, DECK - 14), (2928, y + 262, DECK), "stone")
    rest(m, 2, (2928, y - 256), (3440, y + 256), UP, BED, (3020, y), 0,
         [(3030, y), (3210, y), (3380, y)])
    for n, h in enumerate(TERRACE):
        hop(m, h, BED, n, inset=0.36)
        m.box((h.x - 20, y + 30, 560), (h.x + 20, y + 200, 600), "cast")
    m.wall((2484, y + 192.5, 206), (7756, y + 256.5, 1620), "boards", base=0, courses=(552, 888, 1192),
           bay=256, sides=("-y",), cap=14)
    for x in range(3584, 7700, 512):
        m.box((x - 20, y + 150, DECK), (x + 20, y + 193, 1504), "boards")
    m.box((3440, y + 64, 1504), (7752, y + 193, 1536), "cast")
    border(m, (2928, y - 256), (3440, y + 192), UP)
    inlay(m, [(2960, y), (3438, y)], UP)
    bench(m, 3280, y + 172, UP, -90)
    rail(m, (3140, y - 249), (3340, y - 249), UP)
    for x, seed in ((3150, 1), (3410, 2)):
        agave(m, x, y + 160, UP, seed=seed)
    brazier(m, 3400, y - 222, UP)
    calendar(y + 192.5)


def calendar(y):
    """The height of the noon sun through the half year before the solstice, as brass discs on the wall."""
    for k in range(8):
        x, z = 3840 + 512 * k, 1316 - 92 * math.cos(math.pi * k / 7)
        for r, depth, material in ((58, 2, "dark"), (52, 3, "gilt"), (42, 3.4, "dark"), (38, 3.8, "gilt")):
            m.hull([(x + r * math.cos(math.pi * i / 16), h, z + r * math.sin(math.pi * i / 16))
                    for i in range(32) for h in (y + depth, y - depth)], material, kind="detail", bevel=0)


# ---- 3 Hypostyle hall ----

HALF = 584  # between the rows of columns


def vault(x, y0, y1):
    """A barrel vault with an open slot along its crown, over beams at x - HALF / 2 and x + HALF / 2. A line of
    light lies along both of its feet."""
    reach, rise, spring, slot = HALF / 2 - 36, 150, BEAM + 64, 48
    for side in (-1, 1):
        n = 14
        last = math.acos(slot / reach)
        profile = [(x + side * reach * math.cos(last * i / n), spring + rise * math.sin(last * i / n))
                   for i in range(n + 1)]
        points = [(px, y, z) for px, z in profile for y in (y0, y1)]
        quads = [[2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2] for i in range(n)]
        m.mesh(points, [q if side < 0 else q[::-1] for q in quads], "pale", smooth=40)
        for i in range(n):  # an arch closes both ends of the shell
            stone = [(x + side * (reach + d) * math.cos(a), spring + 0.5 + (rise + d) * math.sin(a))
                     for a in (last * i / n, last * (i + 1) / n) for d in (-3, 13)]
            for y in (y0 - 4, y1 - 20):
                m.hull([(px, h, z) for px, z in stone for h in (y, y + 24)], "cast", kind="detail", bevel=0)
        px, z = profile[-1]
        m.detail_box((px, y0, z), (px + side * 60, y1, z + 40), "cast")
        foot = x + side * (reach - 5)
        m.strip((foot, y0 + 20, spring + 15), (foot, y1 - 20, spring + 15), "cove", width=5, facing=(-side, 0, 0))


def hall():
    x, north, south = HALL[0], HALL[1] + 60, CORNER_Y
    west, east = x - HALF, x + HALF
    rest(m, 3, (7760, 6848), (8528, 7488), UP, BED, (HALL[0] + 310, 7360), -90,
         [(7860, TERRACE_Y), (8100, TERRACE_Y - 8), (HALL[0] + 310, 6930)])
    m.box((west - 40, south, BED), (east + 100, north, DECK - 14), "boards")
    m.box((west - 48, south, DECK - 14), (east + 92, north, DECK), "stone")
    for n, h in enumerate(HYPOSTYLE):
        hop(m, h, DECK, n)
    for s in range(BENDS + 1):
        y = HALL[1] - BEND * s
        m.column((x, y, DECK), 118, 14, "dark")
        m.column((x, y, DECK + 14), 112, BEAM - DECK - 20, "cast")
        m.column((x, y, BEAM - 6), 106, 6, "brass")
    for k in range(2 * BENDS + 1):
        pier(m, west, HALL[1] - BEND / 2 * k, DECK, BEAM, (64, 80))
    for bx in (west, x):
        beam(m, [(bx, south, BEAM), (bx, north, BEAM)], 72)
    m.wall((east - 36, south, DECK), (east + 60, north, 1660), "boards", base=14, courses=(336, 640, 702.5),
           bay=304, sides=("-x",))
    for vx in (x - HALF / 2, x + HALF / 2):
        vault(vx, south, north)
    m.box((east - 36.1, south + 10, BEAM + 63.5), (east - 30, north - 10, BEAM + 88), "cast", kind="detail", bevel=0)
    unseen(m)  # the wall behind the foot of the vault
    for k in range(2 * BENDS + 1):
        sconce(m, east - 36, HALL[1] - 60 - BEND / 2 * k, UP + 210, 180)
    for k in range(3):
        door(m, east - 36, 6080 - 1824 * k, DECK, 180)
    rest(m, 4, (7464, south - 640), (8104, south), UP, BED, (7904, GALLERY_Y), 180,
         [(HALL[0] - WAVE, south - 100), (7724, GALLERY_Y + 50), (7564, GALLERY_Y)])
    landings(south)


def landings(south):
    """The platforms before and after the hall, where the route turns. Brass lines in the floor take the turn."""
    border(m, (7760, 6848), (8528, 7488), UP)
    bend = [p[:2] for p in arc((8184, TERRACE_Y - 260, 0), 260, 90, 0, step=5)]
    inlay(m, [(7790, TERRACE_Y)] + bend + [(8444, 6850)], UP)
    rail(m, (7990, 6857), (8220, 6857), UP)
    rail(m, (7990, 7479), (8512, 7479), UP)
    bench(m, 8140, 7446, UP, -90)
    for px, seed in ((8010, 3), (8270, 4)):
        agave(m, px, 7446, UP, seed=seed)
    brazier(m, 8190, 6900, UP)
    border(m, (7464, south - 640), (8104, south), UP)
    x = HALL[0] - WAVE
    bend = [p[:2] for p in arc((x - 170, GALLERY_Y + 170, 0), 170, 0, -90, step=5)]
    inlay(m, [(x, south - 4)] + bend + [(7466, GALLERY_Y)], UP)
    rail(m, (7480, 909), (8096, 909), UP)
    rail(m, (8096, 912), (8096, 1320), UP)
    bench(m, 8064, 1110, UP, 180)
    for py, seed in ((975, 5), (1245, 6)):
        agave(m, 8064, py, UP, seed=seed)
    brazier(m, 7500, 946, UP)


# ---- 4 Gallery ----


def gallery():
    x0, x1, y = 3240, 7464, GALLERY_Y
    arcade(m, (x0, y), (x1, y), 7, 480, 460, BED, DECK)
    for n, h in enumerate(GALLERY):
        a, b = h.length / 2, h.width / 2
        hop(m, h, DECK, n, inset=0.62)
        for k in range(1, 3):  # the piers widen in steps towards the floor
            step = h.z - 44 - 56 * k
            m.box((h.x - a * 0.62 - 18 * k, y - b * 0.62 - 18 * k, DECK),
                  (h.x + a * 0.62 + 18 * k, y + b * 0.62 + 18 * k, step), "boards")
    for k in range(17):
        pier(m, x0 + 40 + 256 * k, y - 204, DECK, BEAM)
    beam(m, [(x0, y - 204, BEAM), (x1, y - 204, BEAM)])
    m.wall((x0, y + 180, DECK), (x1, y + 228, 1300), "boards", base=14, courses=(272,), bay=256, cap=14)
    for x in (3968, 5248, 6528):
        door(m, x, y + 180, DECK, -90)


# ---- 5 Tower with the light well ----


def tower():
    gates = [(125, 154, BALCONY - 16, BALCONY + 320), (297, 324, UP - 16, UP + 304)]
    slits = [(a - 2, a + 2, 420, 1560) for a in (192, 204, 216, 228, 240, 252)]
    at = 0
    for a0, a1, low, high in sorted(gates + slits) + [(360, 360, 0, 0)]:
        if a0 > at:
            ring(m, WELL, *TOWER, BED, TOWER_TOP, at, a0, "boards", inner="cast", caps="cast")
        if a1 > a0:
            ring(m, WELL, *TOWER, BED, low, a0, a1, "boards", inner="cast")
            ring(m, WELL, *TOWER, high, TOWER_TOP, a0, a1, "boards", inner="cast")
        at = a1
    ring(m, WELL, TOWER[0] - 8, TOWER[1] + 8, TOWER_TOP, TOWER_TOP + 14, 0, 360, "stone")
    ring(m, WELL, TOWER[1], TOWER[1] + 10, BED, 32, 0, 360, "dark")
    ring(m, WELL, TOWER[1] - 2, TOWER[1] + 9.5, DECK - 13.5, DECK + 0.5, 0, 360, "stone", kind="detail")
    joints(m, WELL, TOWER[1], (384,), 155, 484)
    joints(m, WELL, TOWER[1], (1600,), 0, 360)
    drum()
    for k in range(24):
        with m.at((*WELL, 0), 15 * k + 7.5):
            m.box((DRUM[1] - 4, -14, 1580), (TOWER[0] + 4, 14, 1652), "cast")
    rest(m, 5, (WX - 60, WY - 960), (WX + 860, WY - 560), UP, UP - 60, (WX + 600, GALLERY_Y), 180,
         [(WX + 760, GALLERY_Y), (WX + 400, GALLERY_Y), (WX + 60, GALLERY_Y)])
    for n, step in enumerate(SPIRAL):
        tread(n, *step)
    rest(m, 6, (WX - 920, WY + 118), (WX - 600, WY + 960), BALCONY, BED, (POOL_X, WY + 220), 90,
         [(POOL_X, WY + 220), (POOL_X, WY + 530), (POOL_X, WY + 860)])
    rim()
    balcony()


def drum():
    """The light well: a tube open to the sky. Narrow windows of alabaster follow the spiral."""
    half = 1.9
    for k in range(24):
        a = 15 * k
        ring(m, WELL, *DRUM, BED, 1820, a + half, a + 15 - half, "pale", step=4)
        turns = [(RIM - a) % 360 + 360 * t for t in range(2)]
        lows = [slope(t) for t in turns if t <= TURN + 15]
        solid = [BED] + [z for low in sorted(lows) if low > 60 for z in (low + 40, low + 260)] + [1820]
        for z0, z1 in zip(solid[::2], solid[1::2]):
            ring(m, WELL, *DRUM, z0, z1, a - half, a + half, "pale", step=4)
        for z0, z1 in zip(solid[1::2], solid[2::2]):
            with m.at((*WELL, 0), a):
                m.box((438, -15.4, z0 - 1), (450, 15.4, z1 + 1), "alabaster", kind="detail", bevel=0)
                m.lamp((500, 0, (z0 + z1) / 2), "#ffd6a6", 0.45, radius=14)
    ring(m, WELL, DRUM[0] - 6, DRUM[1] + 6, 1820, 1832, 0, 360, "stone", step=4)


def tread(n, angle, z, length):
    """A block of the spiral, cantilevered from the wall of the tower. It lights up its near edge."""
    b = length / 2
    with m.at((*WELL, z), angle):
        m.box((640, -b, -10), (1006, b, 0), "slab", align=(823 - 240 * (n % 2), -120, 0))
        m.box((822, 1 - b, -0.4), (824, b - 1, 0.12), "gilt", kind="detail", bevel=0)
        m.box((643, 3 - b, -13), (1006, b - 3, -10), "brass", kind="detail", bevel=0)
        m.hull([(x, y, h) for y in (15 - b, b - 15) for x, h in ((656, -13), (1006, -13), (1006, -120), (656, -34))],
               "cast")
        m.strip((664, b - 15, -21), (992, b - 15, -21), "lamp", width=5, depth=0.8, facing=(0, 1, 0))
        m.linger((640, -b, 0), (1000, b, 32))
        m.route([(760, 0, 0)])
    wall_lamp(angle, z + 215)


def wall_lamp(angle, z):
    sconce(m, *polar(WELL, TOWER[0], angle), z, angle + 180, light=1.3)


def rim():
    """The platform above the spiral."""
    y = GALLERY_Y
    border(m, (WX - 60, WY - 960), (WX + 860, WY - 560), UP)
    sun(m, (WX + 340, y), UP, 130, turn=180)
    inlay(m, [(WX + 856, y), (WX + 480, y)], UP)
    inlay(m, [(WX + 200, y), (WX - 58, y)], UP)
    rail(m, (WX + 110, WY - 568), (WX + 610, WY - 568), UP)
    bench(m, WX + 170, WY - 928, UP, 90)
    agave(m, WX + 290, WY - 924, UP, seed=7)
    agave(m, WX + 50, WY - 928, UP, seed=8)
    brazier(m, WX + 560, WY - 600, UP)
    for a in (276, 290):
        wall_lamp(a, UP + 215)


def balcony():
    """The platform below the spiral, and the gate that leads out to the pool."""
    x, y, z = POOL_X, WY, BALCONY
    border(m, (WX - 920, WY + 118), (WX - 600, WY + 960), z)
    sun(m, (x, y + 440), z, 100, turn=90)
    inlay(m, [(x, y + 560), (x, y + 958)], z)
    for side in (-1, 1):
        rail(m, (x + 153 * side, y + 400), (x + 153 * side, y + 900), z)
    for a, yaw in ((125, 215), (154, 64)):
        for r in (1018, 1052):
            sconce(m, *polar(WELL, r, a), z + 190, yaw, light=0.7)


# ---- 6 Pool and orchestra ----


def pool():
    for n, h in enumerate(POOL):
        hop(m, h, BED, n, "dark", 0.62)
        with m.at((h.x, h.y, h.z), h.yaw):
            front_light(-h.length / 2, h.width / 2)
    m.column((*ORCHESTRA, LOW - 14), ORCHESTRA_R, 14, "stone", sides=96)
    m.column((*ORCHESTRA, BED), ORCHESTRA_R - 14, LOW - 14 - BED, "dark", sides=96)
    x, y = ORCHESTRA
    edge = [polar(ORCHESTRA, ORCHESTRA_R - 4, 15 * k) for k in range(24)]
    m._volume("checkpoint", None, None, 7, points=[(*p, z) for p in edge for z in (LOW, LOW + 400)])
    signs()
    for r0, r1, material in ((332, 342, "dark"), (324, 326, "gilt"), (210, 212, "gilt")):
        circle(m, ORCHESTRA, LOW, r0, r1, material)
    m.spawn(7, (*polar(ORCHESTRA, 260, SUN - 180), LOW + 1), SUN)
    m.route([(x, y - 260, LOW), (x - 50, y - 120, LOW), (x - 160, y - 110, LOW)])


def signs():
    """Glowing chevrons in the floor. The way on lies behind the shoulder of whoever comes from the pool."""
    x, r = POOL_X, 80
    turn = SUN - 90
    y = ORCHESTRA[1] - 2.514 * r  # where the turn has to begin to come out on the axis of the causeway
    path = [(x, ORCHESTRA[1] - ORCHESTRA_R + 30)]
    path += [polar((x - r, y), r, turn * k / 24) for k in range(25)]
    path.append(polar(ORCHESTRA, ORCHESTRA_R - 24, SUN))
    total, at = along(path)
    count = round(total / 62)
    for k in range(count + 1):
        px, py, yaw = at(min(total * k / count, total - 0.01))
        with m.at((px, py, LOW), yaw):
            for side in (-1, 1):
                m.strip((-16, 22 * side, 0), (0, 1.5 * side, 0), "lamp", width=4, depth=0.25)


# ---- 7 Causeway ----


def portal():
    """The gate to the causeway, lit from inside."""
    for side in (-1, 1):
        y0, y1 = sorted((138 * side, 206 * side))
        m.box((392, y0 - 4, BED), (468, y1 + 4, 34), "dark")
        m.box((396, y0, 34), (464, y1, 455), "boards")
        m.strip((396, 150 * side, 72), (396, 150 * side, 440), "lamp", width=7, depth=0.8, facing=(-1, 0, 0))
    m.box((390, -216, 455), (470, 216, 463), "brass", bevel=0)
    m.box((386, -220, 463), (474, 220, 540), "cast")
    m.strip((396, -132, 455), (396, 132, 455), "lamp", width=7, depth=0.8, facing=(0, 0, -1))


def causeway():
    with m.at((*ORCHESTRA, 0), SUN):
        m.route([(280, 0, LOW)])
        portal()
        for n, (d, length) in enumerate(CAUSEWAY):
            block(n, d, length)
        for side in (-300, 300):
            for d0, d1 in ((1280, 1920), (3240, FINISH)):
                count = round((d1 - d0) / 320)
                for d in spaced(d0, [(d1 - d0) / count] * count):
                    pier(m, d, side, BED, 470, (72, 48))
                beam(m, [(d0 - 60, side, 470), (d1 + 60, side, 470)], 60, 48)
        m.box((FINISH, -400, LOW - 16), (FINISH + 900, 400, LOW), "stone")
        m.box((FINISH + 10, -390, BED - 8), (FINISH + 890, 390, LOW - 16), "dark")
        m.finish((FINISH, -400, LOW), (FINISH + 900, 400, LOW + 200))
        m.route([(FINISH + 90, 0, LOW), (FINISH + 370, 0, LOW)])
        with m.at((FINISH, 0, LOW)):
            sun_gate()


def block(n, d, length):
    a, b = length / 2, 88
    with m.at((d, 0, LOW)):
        top(m, -a, -b, a, b, n)
        m.box((10 - a, 10 - b, -40), (a - 10, b - 10, -13), "cast")
        m.box((-56, -56, BED - LOW), (56, 56, -40), "dark")
        front_light(-a, b)
        landing(m, -a, -b, a, b)


def front_light(x, half):
    """A line of light under the edge of a block that faces the player."""
    m.strip((x + 10, 20 - half, -26), (x + 10, half - 20, -26), "lamp", width=5, depth=0.8, facing=(-1, 0, 0))


def sun_gate():
    """The end of the route: a court between columns, and two fins that hold the sun in a brass ring."""
    border(m, (0, -400), (900, 400), 0)
    sun(m, (300, 0), 0, 190, rays=24)
    m.box((9.4, -389, BED - LOW - 1), (12, 389, -16.5), "cast", kind="detail", bevel=0)
    front_light(-0.8, 390)
    for x0, x1 in ((46, 90), (510, 854)):
        m.box((x0, -3, -0.4), (x1, 3, 0.2), "gilt", kind="detail", bevel=0)
    for side in (-1, 1):
        for y0, y1, high in ((112, 620, 1836), (628, 800, 1240), (808, 920, 760)):
            a, b = sorted((y0 * side, y1 * side))
            m.wall((640, a, BED - 16 - LOW), (736, b, high), "boards", base=0, bay=127,
                   courses=range(456, high + 100, 230), sides=("-x", "+x"))
            m.box((630, a - 6, high), (746, b + 6, high + 16), "stone")
            m.box((644, a + 6, high + 16), (732, b - 6, high + 22), "brass", kind="detail", bevel=0)
        y = 112 * side
        m.box((641, y - 1.5, 0.5), (735, y + 1.5, 1834), "brass", kind="detail", bevel=0)
        a, b = sorted((y, 148 * side))
        m.box((622, a, 0), (640, b, 1820), "stone")
        for x in (170, 330, 490):
            m.column((x, 300 * side, 0), 28, 10, "dark")
            m.column((x, 300 * side, 10), 24, 390, "cast")
            m.column((x, 300 * side, 400), 27, 6, "brass")
        beam(m, [(60, 300 * side, 406), (560, 300 * side, 406)], 60, 48)
        for x in (250, 410):
            bench(m, x, 300 * side, 0, -90 * side, 96)
        brazier(m, 60, 350 * side, 0)
        brazier(m, 590, 200 * side, 0, light=0.9)
        m.lamp((560, 330 * side, 30), "#ffe0c0", 1.8, radius=10, target=(640, 330 * side, 420), cone=120)
        for k in range(3):  # steps down into the sea
            a, b = sorted(((390 + 44 * k) * side, (434 + 44 * k) * side))
            m.box((90, a, BED - LOW), (560, b, -16 * (k + 1) - 0.25), "stone", kind="detail")
    rail(m, (891, -388), (891, 388), 0)
    halo((604, 0, 330), 214)


def halo(center, radius):
    """The brass ring in front of the fins, with rays around it."""
    def point(r, degrees, aside=0.0, x=0.0):
        a = math.radians(degrees)
        return (center[0] + x, r * math.sin(a) + aside * math.cos(a), center[2] + r * math.cos(a) - aside * math.sin(a))
    m.tube([point(radius, a) for a in range(0, 361, 5)], 8, "gilt", sides=14)
    m.tube([point(radius - 26, a) for a in range(0, 361, 5)], 2.5, "gilt")
    for k in range(24):
        m.tube([point(radius - 26, 15 * k), point(radius, 15 * k)], 1.8, "gilt", sides=6)
        far, half = (112, 7) if k % 2 == 0 else (66, 5)
        m.hull([point(radius + r, 15 * k, aside, x) for x in (-1.5, 1.5)
                for r, aside in ((6, -half), (6, half), (far, 0))], "gilt", kind="detail", bevel=0)
    for a in (55, 125, 235, 305):
        m.tube([point(radius, a), (642, *point(radius, a)[1:])], 5, "gilt")


# ---- Falls ----


def falls():
    far, reach = 12000, TOWER[0] + 20
    for lo, hi in (((-far, -far), (WX - reach, far)), ((WX + reach, -far), (far, far)),
                   ((WX - reach, -far), (WX + reach, WY - reach)),
                   ((WX - reach, WY + reach), (WX + reach, far))):
        m.reset((*lo, 620), (*hi, DECK + 48))
    m.reset((-far, -far, -300), (far, far, 8))
    # A ceiling high over the last steps of the spiral and the balcony, so that nobody drops onto them
    # from the turn above.
    for a in range(0, 150, 15):
        z = slope(a + 360) + 190
        corners = [WELL] + [polar(WELL, reach, RIM - a - turn) for turn in (0, 7.5, 15)]
        m._volume("reset", None, None, points=[(*p, h) for p in corners for h in (z, z + 160)])


start_terrace()
viaduct()
hemicycle()
terrace()
hall()
gallery()
tower()
pool()
causeway()
falls()
land.build(m, BED)

m.probe((1500, 4000, 700), (-9000, -9000, 0), (9000, 9000, 3000))
m.probe((HALL[0] + 100, 4200, UP + 170), (HALL[0] - HALF, CORNER_Y, DECK), (HALL[0] + HALF - 36, HALL[1] + 60, 1600))
for low, high, eye in ((0, 640, 420), (640, TOWER_TOP, 1150)):  # the two turns of the spiral
    m.probe((WX - 700, WY - 200, eye), (WX - 1000, WY - 1000, low), (WX + 1000, WY + 1000, high))

m.camera("start", (0, -400, UP + 64), 90, 2)
m.camera("viaduct", (0, 1300, UP + 60), 84, 4)
m.camera("hemicycle", (30, 4560, UP + 64), 74, 8)
m.camera("terrace", (3200, TERRACE_Y, UP + 64), -6, 6)
m.camera("hall", (HALL[0] + 330, 6880, UP + 64), -100, 6)
m.camera("gallery", (7700, GALLERY_Y + 40, UP + 64), 180, 5)
m.camera("rim", (WX + 420, GALLERY_Y - 20, UP + 64), 160, 24)
m.camera("spiral", (*polar(WELL, 800, SPIRAL[5][0] + 6), SPIRAL[5][1] + 80), SPIRAL[5][0] - 110, 18)
m.camera("pool", (POOL_X, WY + 500, BALCONY + 64), 92, 8)
m.camera("orchestra", (*polar(ORCHESTRA, 250, SUN - 180), LOW + 64), SUN, -4)
m.camera("causeway", (*polar(ORCHESTRA, 3300, SUN), LOW + 90), SUN, -4)
m.camera("finish", (*polar(ORCHESTRA, FINISH - 400, SUN), LOW + 90), SUN, -8)
m.camera("overview", (-3600, -1500, 2600), 42, 18)
m.camera("cove", (5200, 3400, 1900), 172, 14)
m.camera("sea", (-3400, 3600, 260), -14, -4)
