"""How each part of the way is furnished. Nothing here changes the course: the pieces stand along the walls and the
edges of the platforms, and whatever a player can walk into has a solid of its own."""

import math

import coast
import furniture
import plants
from mapkit import arc

WEST = (-1.0, 0.0, 0.0)
COLUMNS = (478, 592)  # radii of the two rows on the round terrace


def pink_room(m, floor, roof):
    """The room the player starts in, with the colours of all rooms in its rug."""
    furniture.rug(m, (-608, -88), (-320, 88), floor, (
        (3, "pink"), (2, "yellow"), (2, "orange"), (2, "blue"), (2, "lilac"), (3, "scarlet"), (1, "white"),
        (3, "pink"), (1, "yellow"), (1, "orange"), (1, "blue"), (1, "lilac"), (2, "scarlet")))
    m.detail_box((-330, -288.5, floor + 66), (-206, -284, floor + 190), "gold", bevel=0.4)
    m.box((-420, -288, floor + 30), (-116, -254, floor + 36), "oak")
    for x in (-396, -146):
        m.box((x - 3, -288, floor), (x + 3, -260, floor + 30), "dark")
    for x, height, material in ((-394, 46, "clay"), (-368, 30, "white"), (-160, 40, "blue")):
        plants.jar(m, (x, -272, floor + 36), height, material, clip=False)
    furniture.bowl(m, (-262, -271, floor + 36), 15, "clay", "orange")
    for x, y, up, radius in ((-600, 176, 168, 19), (-586, 226, 142, 14), (-658, 214, 154, 11)):
        furniture.globe(m, (x, y, floor + up), radius, roof - floor - up - radius, sides=22, rows=9)
    for x, material in ((-642, "yellow"), (-536, "orange")):  # over the whole bench, clear of the wall for the light
        furniture.cushion(m, (x, 233, floor + 20), (x + 106, 284.5, floor + 25.5), material)
    plants.ball(m, (-714, 34, floor + 98), 3.4, "gold", sides=8, rows=5)
    plants.jar(m, (-668, -236, floor), 88, "clay")
    for y in (-104, 104):
        furniture.wall_lamp(m, (0, y, floor + 158), WEST)


def patio(m, floor, wall_top):
    plants.jar(m, (92, -246, floor), 82, "clay")
    plants.pot(m, (150, -252, floor), 34, "clay")
    plants.agave(m, (150, -252, floor + 33), 32, seed=80)
    plants.pot(m, (98, 244, floor), 46, "clay")
    plants.citrus(m, (98, 244, floor + 42), 104, 40, seed=1, fruit="orange")
    furniture.bench(m, (400, 250), (610, 286), floor + 32)
    # A trough under a spout, black and still.
    m.box((776, 238, floor + 32), (936, 288, floor + 64), "white")
    m.detail_box((784, 246, floor + 60), (928, 281, floor + 64.5), "still", bevel=0)
    m.tube([(856, 288, floor + 128), (856, 262, floor + 124)], 4, "clay", sides=10)
    plants.bougainvillea(m, (610, 288, wall_top), (870, 288, wall_top), (0.0, -1.0, 0.0), 172, seed=2,
                         bracts=1700, size=(5.5, 9.5), fallen=(floor + 32, 0.52, 0.98))
    # A door to the garden.
    m.detail_box((1160, -288.5, floor), (1264, -285, floor + 146), "pink", bevel=0.4)
    m.detail_box((1170, -285.5, floor + 0.5), (1254, -283, floor + 136), "oak", turn=("side",), bevel=0.4)
    plants.ball(m, (1242, -281, floor + 66), 3.2, "gold", sides=8, rows=5)
    plants.pot(m, (1130, -256, floor), 38, "clay")
    plants.agave(m, (1130, -256, floor + 36), 36, seed=81)
    for y in (-118, 118):
        furniture.wall_lamp(m, (1360, y, floor + 170), WEST)


def gallery_screens(m, lo, hi, base, openings):
    """The south wall of the gallery: thin, with screens of blocks that let squares of sun through. The solid stays
    the plain thick wall. openings: [(x0, x1, z0, z1)] from west to east."""
    m.box(lo, hi, "yellow", kind="clip")
    skin = dict(kind="detail", bevel=0, lm=5)
    back, face, x = hi[1] - 34, hi[1], lo[0]
    m.box((lo[0] + 1, lo[1], lo[2] - 2), (hi[0], back, 78), "white", kind="detail", bevel=0, lm=20)  # a ledge outside
    m.box((lo[0], back, lo[2]), (hi[0], face - 2, base), "tile", kind="detail", bevel=0, lm=20)
    for x0, x1, z0, z1 in openings + [(hi[0], hi[0], 0, 0)]:
        m.box((x, back, base), (x0, face, hi[2]), "yellow", **skin)
        if x1 > x0:
            m.box((x0, back, base), (x1, face, z0), "yellow", faces={"top": "white"}, **skin)
            m.box((x0, back, z1), (x1, face, hi[2]), "yellow", faces={"bottom": "white"}, **skin)
            furniture.lattice(m, x0, x1, face - 20, face - 12, z0, z1)
        x = x1


def gallery_vines(m, places, y, top):
    """Colour that falls through the gaps of the roof, where the sun reaches it."""
    for seed, x in enumerate(places):
        plants.bougainvillea(m, (x - 96, y, top), (x + 96, y, top), (0.0, -1.0, 0.0), 128, seed=50 + seed, bracts=560)


def court(m, x, floor):
    """The platform between gallery and bend, along its white wall. A hop out of the gallery that goes wide lands within
    256 units, so nothing stands there."""
    for ahead in (84, 212):
        furniture.wall_lamp(m, (x + ahead, 224, floor + 176), (0.0, -1.0), 1.5)
    plants.jar(m, (x + 290, 194, floor), 74, "orange")
    plants.pot(m, (x + 346, 186, floor), 48, "clay")
    plants.citrus(m, (x + 346, 186, floor + 44), 108, 42, seed=2, fruit="yellow")


def pool(m, x, top, bottom, floor, wall_top):
    """x: the middle. top, bottom: y where the water begins and ends."""
    plants.pot(m, (x - 268, top + 130, floor), 50, "clay")
    plants.citrus(m, (x - 268, top + 130, floor + 46), 112, 44, seed=3, fruit="orange")
    plants.jar(m, (x - 276, top + 62, floor), 66, "orange")
    for y in range(int(top) - 420, int(bottom), -620):
        furniture.wall_lamp(m, (x + 320, y, floor + 176), WEST, 1.5)
    for seed, (y, half, hang) in enumerate(((top - 560, 130, 96), (top - 1500, 170, 112), (bottom + 560, 120, 90))):
        ends = (x - 320, y - half, wall_top), (x - 320, y + half, wall_top)
        plants.bougainvillea(m, *ends, (1.0, 0.0, 0.0), hang, seed=20 + seed, bracts=500)
    for y in (top - 1010, bottom + 190):  # ladders into the water
        for s in (-13, 13):
            m.tube([(x - 319, y + s, floor + 24), (x - 300, y + s, floor + 28), (x - 291, y + s, floor + 14),
                    (x - 290, y + s, -76)], 1.7, "gold", sides=7)
        for z in (-60, -36, -12):
            m.detail_box((x - 293, y - 13, z), (x - 287, y + 13, z + 2.5), "gold", bevel=0)


def stairs(m, x, foot, head, low, high):
    """x: the middle. The white cheek on the right carries agaves, the wall on the left a brass rail."""
    plants.pot(m, (x - 270, foot + 74, low), 52, "clay")
    plants.citrus(m, (x - 270, foot + 74, low + 48), 116, 44, seed=4, fruit="yellow")
    climb = (high - 4 - low) / (foot - head)
    for i in range(4):
        y = foot - 78 - i * 180
        z = low + 40 + (foot - y) * climb
        m.box((x - 306, y - 34, z - 30), (x - 238, y + 34, z + 34), "white", bevel=0)
        plants.agave(m, (x - 272, y, z + 34), 46, seed=90 + i)
    points = [(x + 311, foot + 26, low + 22), (x + 311, head + 10, high + 14)]
    furniture.rail(m, points, height=26, posts=0)
    for i in range(7):
        t = (i + 0.5) / 7
        p = [a + (b - a) * t for a, b in zip(*points)]
        m.tube([(p[0], p[1], p[2] + 26), (x + 320, p[1], p[2] + 20)], 1.0, "gold", sides=5)
        furniture.niche_lamp(m, (x - 224, p[1] - 6, p[2] - 10 if i else p[2] + 2), (1.0, 0.0))
    plants.bougainvillea(m, (x + 320, head + 46, high + 112), (x + 320, head + 250, high + 112), WEST, 150, seed=30,
                         bracts=1200, size=(6.0, 10.0))


def belvedere(m, x, south, edge, z):
    """South of the way: shade with a table, then sun beds. x: the middle of the pool, south: y of the parapet."""
    ys = (south + 92, south + 266)
    furniture.pergola(m, (x - 266, x - 40, x + 186), ys, z)
    furniture.table(m, (x + 70, south + 176, z), 34)
    furniture.bowl(m, (x + 70, south + 176, z + 30), 14, "scarlet", "yellow")
    for a, b in ((x - 6, 0), (x + 146, 180)):
        furniture.lounger(m, (a - 34 if b == 0 else a + 34, south + 176, z), b, "white")
    for lamp in (x - 153, x + 73):
        furniture.globe(m, (lamp, south + 174, z + 176), 15, 65)
    furniture.parasol(m, (x + 470, south + 150, z), 84, 132, ("white", "yellow"))
    for a, material in ((x + 410, "yellow"), (x + 530, "yellow")):
        furniture.lounger(m, (a, south + 130, z), 90, material)
    plants.pot(m, (edge - 62, south + 60, z), 58, "clay")
    plants.citrus(m, (edge - 62, south + 60, z + 54), 118, 46, seed=5, fruit="orange")
    plants.jar(m, (x - 296, south + 150, z), 90, "clay")
    plants.jar(m, (x - 302, south + 206, z), 60, "yellow")


def landing(m, x, middle, z, bed):
    """A chapel behind the parapet, which shows from afar where the violet ramp ends."""
    y = middle - 540
    m.box((x + 40, y - 116, bed - 2), (x + 400, middle - 420, z - 14), "white", lm=10)
    m.box((x + 34, y - 122, z - 14), (x + 406, middle - 426, z), "stone")
    coast.church(m, (x + 200, y, z), 180, 0.86, solid=True)
    plants.pot(m, (x + 368, y + 74, z), 50, "clay")
    plants.citrus(m, (x + 368, y + 74, z + 46), 110, 44, seed=6, fruit="yellow")
    plants.jar(m, (x + 60, middle - 372, z), 70, "clay")
    furniture.parasol(m, (x + 600, middle - 330, z), 74, 126, ("white", "scarlet"))


def finish(m, floor):
    """The round terrace, in its own directions: the player comes from -x and leaves the ramp at y = -100 to 100."""
    def ring(radius, width, material, lift, step):
        first = len(m.solids)
        half = width / 2
        m.detail_sweep(arc((0, 0, floor), radius, 0, 360, step=step),
                       [(half, -1), (half, lift), (-half, lift), (-half, -1)], material, ends=(90, 90), bevel=0, lm=16)
        m.solids[first].faces[0].hidden = m.solids[-1].faces[1].hidden = True  # where the ring closes
    ring(603, 26, "clay", 0.35, 7.5)
    ring(330, 10, "clay", 0.65, 9)
    ring(206, 6, "white", 0.65, 15)
    # Six petals, one for the colour of every room.
    for i, color in enumerate(("pink", "yellow", "orange", "blue", "lilac", "scarlet")):
        rim = [math.pi * k / 11 for k in range(22)]
        points = [(115 + 81 * math.cos(t), 47 * math.sin(t) * (1 + 0.28 * math.cos(t))) for t in rim]
        with m.at((0, 0, 0), 150 - 60 * i):
            m.hull([(px, py, z) for px, py in points for z in (floor - 0.5, floor + 0.7)], color, kind="detail",
                   bevel=0, lm=10)
    m.column((0, 0, floor - 1), 26, 1.8, "white", sides=32, kind="detail", bevel=0)
    # Two arcs of columns with a beam and laths, left and right of the gate.
    for s in (-1, 1):
        a, b = sorted((s * 44, s * 104))
        for k in range(5):
            angle = math.radians(a + (b - a) * k / 4)
            for r in COLUMNS:
                m.column((r * math.cos(angle), r * math.sin(angle), floor), 11, 200, "white", sides=12, bevel=0)
        for r in COLUMNS:
            m.detail_sweep(arc((0, 0, floor + 200), r, a - 2, b + 2, step=11), [(8, 0), (8, 18), (-8, 18), (-8, 0)],
                           "white", bevel=0, lm=10)
        for k in range(25):
            angle = a - 1 + (b - a + 2) * k / 24
            with m.at((0, 0, 0), angle):
                m.detail_box((438, -3.5, floor + 218.3), (628, 3.5, floor + 232), "oak", bevel=0)
        for k in range(4):  # curved benches between the outer columns
            c0, c1 = a + (b - a) * (k + 0.2) / 4, a + (b - a) * (k + 0.8) / 4
            path = arc((0, 0, floor), 560, c0, c1, step=5)
            m.sweep(path, [(17, 6), (17, 20), (-17, 20), (-17, 6)], "oak", bevel=0, lm=8)
            m.sweep(path, [(11, 0), (11, 6), (-11, 6), (-11, 0)], "dark", bevel=0, lm=16)
        spot = (590 * math.cos(math.radians(36)), s * 590 * math.sin(math.radians(36)))
        plants.fan_palm(m, (*spot, floor + 24), 590 + 50 * s, 170, seed=40 + s)
        m.column((*spot, floor), 42, 26, "white", sides=20, bevel=0, cap="earth")
        for k in range(3):
            angle = math.radians(s * (112 + 14 * k))
            furniture.bollard(m, (618 * math.cos(angle), 618 * math.sin(angle), floor))
    coast.rowboat(m, (150, 792, 3), 12, 0.66, "white")
    coast.rowboat(m, (-60, 812, 3), -5, 0.6, "scarlet")
    m.tube([(-231, 573, floor + 14), (-200, 700, 27), (-152, 808, 24)], 1.2, "bark", sides=5)
