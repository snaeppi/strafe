"""Threshold: a house by the sea that teaches one thing per room, each with one colour.

0 pink rooms: walk and jump. 1 yellow gallery: hold jump. 2 orange court: strafe around a curve.
3 blue pool: gain speed over widening gaps. 4 violet ramp: surf. 5 red ramp: surf a curve and land.

The water is one surface at height 0, from the first room to the horizon. In the pools it lies over pale
tiles, outside over the deep sea. Hop lines run along the middle of their rooms. In rooms 1 and 2 blocks
begin PITCH apart, which is one hop at walking speed, and then become twice as long. Whoever holds forward
and jump lands on each of them in step, and whoever strafes and gets faster has few gaps to fall into. In
room 3 they follow the speed that strafing gives.

This file holds the course and the walls around it. rooms.py furnishes them, coast.py is the land.
"""

import math
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import coast  # noqa: E402
import plants  # noqa: E402
import rooms  # noqa: E402
from mapkit import Map, arc, line  # noqa: E402
from rhythm import rhythm, spaced  # noqa: E402

m = Map("training_threshold", title="Threshold", preset="bhop", lightmap=8, exposure=0.40)
SUN = 215
m.sky("summer", sun_azimuth=SUN, sun_color=(1.12, 1.0, 0.80))
m.fog(density=1.9e-5, falloff=5e-4)
m.water(0, (-40000, -40000), (40000, 40000), color="#075d74", waves=0.6)

# A material that is spread over the map is drawn in pieces of up to 1000 triangles, one that has no more than
# that in one piece. So there are few materials, and what is far away or small is made of few triangles.
m.material("white", "plaster")
m.material("stone", "travertine", color=(1.30, 1.27, 1.20), roughness=1.25)
m.material("tile", "glazed_tile", color=(2.6, 2.1, 1.7), scale=2)
m.material("oak", "oak", color=(1.9, 1.85, 1.75))
m.material("pink", "plaster", color="#f594b0")
m.material("yellow", "plaster", color="#ffcb52")
m.material("orange", "plaster", color="#f5864a")
m.material("blue", "plaster", color="#4b7cdc")
m.material("violet", "ramp_tile", color="#b487dd")
m.material("red", "ramp_tile", color="#e0453a")
m.material("earth", "plaster", color="#d9bd94", normal=2.0, scale=2)
m.material("scrub", "plaster", color="#a0965f", normal=2.0, scale=13)
m.material("meadow", "plaster", color="#b8a264", normal=2.0, scale=17)
m.material("cliff", "rock", color=(1.30, 1.02, 0.74), scale=3.2)
m.material("clay", "plaster", color="#c5643c")
m.plain("green", "#4f7a4d", roughness=0.55)
m.plain("leaf", "#688848", roughness=0.55)
m.plain("leaf2", "#3f5c35", roughness=0.7)
m.plain("bark", "#8d7355", roughness=0.9)
m.plain("bract", "#d01f78", roughness=0.75)
m.plain("bract2", "#f0569f", roughness=0.75)
m.plain("gold", (0.98, 0.74, 0.36), roughness=0.32, metallic=1)
m.glow("lamp", "#ffd9a0", 3.2)
m.plain("still", (0.004, 0.012, 0.012), roughness=0.04)  # water in a trough
m.material("lilac", "plaster", color="#b487dd")
m.material("scarlet", "plaster", color="#e0453a")
m.plain("dark", (0.012, 0.020, 0.022), roughness=0.5)  # shadow gaps
m.plain("seabed", (0.010, 0.042, 0.050), roughness=0.9)

F, T, P = 48, 496, 272          # floors: rooms, belvedere, landing
BED, SEABED = -170, -220        # feet of what stands in a pool, and in the sea
POOL_FLOOR = -84                # its tiles, which nobody touches: the reset is higher
PITCH, GAP = 188, 56
ANGLE, ASIDE = 52, 112          # surf faces, and how far beside the crest a player rides
STEEP = math.tan(math.radians(ANGLE))
RISE = (ASIDE - 32) * STEEP     # a crest this far above a floor meets it 80 beside the crest
SUN_X = -math.cos(math.radians(SUN)) / math.tan(math.asin(0.682))  # how far sunlight moves per unit it falls
SUN_Y = -math.sin(math.radians(SUN)) / math.tan(math.asin(0.682))


# ---- Pieces ----

def floor(x0, y0, x1, y1, z=F, top="stone", foot=BED - 4):
    m.box((x0, y0, foot), (x1, y1, z), "stone", faces={"top": top})


def wall(lo, hi, material="white", sides=None, base=3.0, **options):
    """A sheer wall that seems to float on a thin shadow."""
    m.wall(lo, hi, material, base=base, accent="dark", sides=sides, lm=options.pop("lm", 5), **options)


def pool_wall(lo, hi, material="white", sides=None, **options):
    """The same for walls that stand in water, over a band of tiles that ends just above the surface."""
    m.wall((*lo[:2], BED), hi, material, base=10 - BED, accent="tile", sides=sides, lm=5, **options)


def doorway(x, width, height, top, half, material, thick=48):
    """A wall across the way with an opening in its middle, for someone walking along x."""
    for y0, y1 in ((-half, -width / 2), (width / 2, half)):
        m.box((x, y0, F - 8), (x + thick, y1, top), material, lm=5)
    m.box((x, -width / 2, F + height), (x + thick, width / 2, top), material, lm=5)


def hop_block(x0, y0, x1, y1, color, seconds, along="x"):
    """A stepping stone with an inlaid line that shows the way. Standing still sends the player back."""
    m.box((x0, y0, BED), (x1, y1, F), "stone", faces={"side": color}, align="local")
    if along == "x":
        middle = (y0 + y1) / 2
        m.detail_box((x0 + 1, middle - 5, F - 1), (x1 - 1, middle + 5, F + 0.35), color, bevel=0)
    else:
        middle = (x0 + x1) / 2
        m.detail_box((middle - 5, y0 + 1, F - 1), (middle + 5, y1 - 1, F + 0.35), color, bevel=0)
    m.linger((x0, y0, F), (x1, y1, F + 40), seconds)


def parapet(x0, y0, x1, y1, z, height=36):
    m.box((x0, y0, z), (x1, y1, z + height), "white")


def ride(path, count):
    """Route points on the right-hand face of a ramp."""
    lengths = [0.0]
    for a, b in zip(path, path[1:]):
        lengths.append(lengths[-1] + math.dist(a, b))
    for n in range(count):
        at = lengths[-1] * (n + 0.35) / count
        k = max(i for i in range(len(path) - 1) if lengths[i] <= at)
        a, b, t = path[k], path[k + 1], (at - lengths[k]) / (lengths[k + 1] - lengths[k])
        x, y, z = (p + (q - p) * t for p, q in zip(a, b))
        turn = math.atan2(b[1] - a[1], b[0] - a[0])
        m.route([(x + ASIDE * math.sin(turn), y - ASIDE * math.cos(turn), z - (ASIDE - 16) * STEEP + 1)])


# ---- 0: the pink rooms. A door, a low step, two small gaps. ----

ROOF = F + 240
floor(-732, -340, 0, 340, top="oak")
wall((-736, 288, F), (-384, 344, ROOF), sides=("-y",))
wall((-224, 288, F), (0, 344, ROOF), sides=("-y",))
wall((-384, 288, F), (-224, 344, F + 56), sides=("-y",))                    # the window's sill and lintel
m.box((-384, 288, F + 200), (-224, 344, ROOF), "white", lm=5)
m.detail_box((-306, 310, F + 56), (-302, 318, F + 200), "oak")
m.detail_box((-384, 311, F + 126), (-224, 317, F + 130), "oak")
m.clip_box((-384, 306, F + 56), (-224, 322, F + 200))
wall((-736, -344, F), (0, -288, ROOF), sides=("+y",))
for y0, y1 in ((-288, -52), (52, 288)):
    wall((-736, y0, F), (-704, y1, ROOF), sides=("+x",))
m.box((-736, -52, F + 196), (-704, 52, ROOF), "white", lm=5)
m.box((-736, -52, F), (-722, 52, F + 196), "dark")
m.box((-722, -50, F + 1), (-717, 50, F + 194), "oak", turn=("side",))       # the door the player came in by
m.box((-736, -344, ROOF), (-480, 344, ROOF + 32), "white", lm=5)
m.box((-480, 64, ROOF), (0, 344, ROOF + 32), "white", lm=5)                 # the rest is open to the sky
m.box((-480, -344, ROOF), (0, -240, ROOF + 32), "white", lm=5)
plants.pot(m, (-84, 212, F), 44, "orange")
plants.agave(m, (-84, 212, F + 44), 40, seed=40)
for x in range(-696, -480, 64):
    m.detail_box((x, -288, ROOF - 20), (x + 14, 288, ROOF), "oak", turn=("side", "bottom"))
m.box((-640, 236, F + 6), (-432, 288, F + 20), "oak")
m.box((-632, 244, F), (-440, 288, F + 6), "dark")
doorway(0, 128, 192, ROOF + 32, 344, "pink")
rooms.pink_room(m, F, ROOF)

m.start((-704, -288, F), (0, 288, F + 200))
m.spawn(0, (-448, 0, F + 1), 0)

PATIO = F + 288
floor(48, -340, 352, 340)
m.box((352, -340, BED - 4), (640, 340, F + 32), "stone", faces={"-x": "pink"})
m.box((736, -340, BED - 4), (960, 340, F + 32), "stone", faces={"side": "pink"})
floor(1088, -340, 1728, 340)
m.box((48, -344, PATIO), (352, 344, PATIO + 32), "white", lm=5)
for x0, x1, z in ((48, 352, F), (352, 1088, BED), (1088, 1360, F)):
    m.box((x0, 288, z), (x1, 344, PATIO if x0 == 48 else PATIO + 32), "white", lm=5)
    m.box((x0, -344, z), (x1, -288, PATIO if x0 == 48 else F + 160), "white", lm=5)
doorway(1360, 160, 224, F + 352, 344, "pink")
m.box((1128, 212, F), (1360, 288, F + 18), "white")
m.terrain([1136, 1248, 1360], [220, 254, 288], lambda x, y: F + 18.4, "earth", lm=8)
plants.organ_pipe(m, (1270, 252, F + 18), 230, seed=4)
plants.agave(m, (1176, 248, F + 18), 46, seed=1)
m.clip_box((1240, 222, F), (1300, 288, F + 300))
rooms.patio(m, F, PATIO + 32)
m.route([(-448, 0, F), (-200, 0, F), (100, 0, F), (270, 0, F), (420, 0, F + 32), (580, 0, F + 32),
         (850, 0, F + 32), (1180, 0, F), (1330, 0, F)])

# ---- 1: the yellow gallery. Light falls through the roof onto every stone. ----

HOPS = [PITCH] * 4 + [2 * PITCH] * 7                                        # from block to block
X2 = 1728
X3 = X2 + sum(HOPS) + GAP
GALLERY, SLAB = F + 288, 32
stones = [(x, x + pitch - GAP) for x, pitch in zip(spaced(X2 + GAP, HOPS), HOPS)]
for x0, x1 in stones:
    hop_block(x0, -128, x1, 128, "yellow", 1.0)
    m.route([((x0 + x1) / 2, 0, F)])
pool_wall((X2, 192, 0), (X3, 344, GALLERY), "yellow", sides=("-y",))
rooms.gallery_screens(m, (X2, -344, BED), (X3, -192, GALLERY), 10, [
    (x, x + 130, F + 78, F + 208) for x in ((stones[i][0] + stones[i][1]) / 2 - 65 for i in (2, 5, 7, 9))])
wall((1408, 192, F), (X2, 344, GALLERY), "yellow", sides=("-y",))
wall((1408, -344, F), (X2, -192, GALLERY), "yellow", sides=("+y",))
m.detail_box((X2 - 10, -200, BED - 10), (X3 + 10, 200, POOL_FLOOR), "tile", bevel=0, lm=32)
lit0, lit1 = SUN_X * (GALLERY + SLAB - F), SUN_X * (GALLERY - F)
start = 1408
for x0, x1 in stones:
    m.box((start, -338, GALLERY), (x0 + 18 - lit0, 338, GALLERY + SLAB), "white", bevel=0, lm=5)
    start = x1 - 18 - lit1
m.box((start, -338, GALLERY), (X3 + 48, 338, GALLERY + SLAB), "white", lm=5)
rooms.gallery_vines(m, [(x0 + x1 - lit0 - lit1) / 2 for x0, x1 in (stones[5], stones[8])], 192, GALLERY)
m.checkpoint(1, (1416, -192, F), (X2, 192, F + 128))
m.spawn(1, (1480, 0, F + 1), 0)

# ---- 2: the orange court. One long bend to the right around a cactus garden. ----

R = 1920
CENTER = (X3 + 384, -R)
BENDS = [PITCH] * 3 + [2 * PITCH] * 6
OUTER, INNER = R + 320, R - 288


def bend(along):
    """Angle on the circle after `along` units of the way."""
    return 90 - math.degrees(along / R)


def on_circle(angle, radius, z):
    a = math.radians(angle)
    return (CENTER[0] + radius * math.cos(a), CENTER[1] + radius * math.sin(a), z)


def ring_wall(inside, outside, z0, z1, material, lm=6, **options):
    path = arc((*CENTER, 0), (inside + outside) / 2, 90.4, -0.8, step=1.5)  # the ends reach into the next walls
    half = (outside - inside) / 2
    m.sweep(path, [(half, z0), (half, z1), (-half, z1), (-half, z0)], material, lm=lm, **options)


floor(X3, -300, X3 + 385, 224)
m.checkpoint(2, (X3 + 8, -288, F), (X3 + 384, 224, F + 128))
m.spawn(2, (X3 + 100, 0, F + 1), 0)
m.route([(X3 + 100, 0, F), (X3 + 310, 0, F)])
wall((X3, 224, F), (X3 + 384, 344, F + 352), sides=("-y",))
m.box((X3, -335, BED + 1), (X3 + 390, -289, F + 27.5), "white")
rooms.court(m, X3, F)
for s, pitch in zip(spaced(GAP, BENDS), BENDS):
    size = pitch - GAP
    m.sweep(arc((*CENTER, F), R, bend(s), bend(s + size), step=1),
            [(112, BED - F), (112, 0), (-112, 0), (-112, BED - F)],
            "stone", materials={0: "orange", 2: "orange"}, caps="orange")
    m.detail_sweep(arc((*CENTER, F), R, bend(s + 1), bend(s + size - 1), step=1.3),
                   [(5, -1), (5, 0.35), (-5, 0.35), (-5, -1)], "orange", bevel=0)
    m._volume("linger", None, None, param=(0.8, 0, 0),
              points=[on_circle(bend(s + d), r, z) for d in (0, size / 2, size) for r in (R - 112, R + 114)
                      for z in (F, F + 40)])
    m.route([on_circle(bend(s + size / 2), R, F)])
ring_wall(OUTER, OUTER + 40, 10, 150, "orange", bevel=0)
ring_wall(OUTER + 2.5, OUTER + 40, 150, 152, "dark", bevel=0)
ring_wall(OUTER, OUTER + 40, 152, F + 356, "orange", bevel=0)
ring_wall(OUTER + 2.5, OUTER + 40, BED - 3, 10, "tile", bevel=0)
ring_wall(INNER - 48, INNER, 10, F + 28, "white")
ring_wall(INNER - 48, INNER - 2.5, BED - 3, 10, "tile", bevel=0)

X4 = CENTER[0] + R
Y3 = -R + round(math.pi / 2 * R - GAP - sum(BENDS))
m.detail_sweep(arc((*CENTER, 0), (INNER + OUTER) / 2, 90.4, -0.8, step=9),
               [(330, BED - 9), (330, POOL_FLOOR), (-330, POOL_FLOOR), (-330, BED - 9)], "tile", bevel=0, lm=32)
GATE = -R - 48                                                              # the wall between court and pool
wall((X3 - 48, GATE, BED), (X3, -344, GALLERY - 2), sides=("+x",), base=F - BED)
wall((X3, GATE, BED), (X4 - 200, -R, F + 288), sides=("+y",), base=F - BED)
m.box((X4 - 200, GATE, F - 8), (X4 - 160, -R, F + 352), "white", lm=5)
m.box((X4 - 160, GATE, F + 240), (X4 + 280, -R, F + 352), "white", lm=5)
m.box((X4 + 280, GATE, F - 8), (X4 + 380, -R, F + 352), "white", lm=5)

# ---- 3: the blue pool. Gaps that widen with the speed in the middle, even ones along the wall. ----

POOL = 3472
Y4 = Y3 - 400
floor(X4 - 330, Y4, X4 + 330, Y3)
m.checkpoint(3, (X4 - 320, Y4, F), (X4 + 320, Y3 - 8, F + 128))
m.spawn(3, (X4, Y3 - 92, F + 1), -90)
m.route([(X4, Y3 - 92, F), (X4 - 30, Y3 - 330, F)])
MAIN, EASY = X4 - 64, X4 + 208
main_line, easy_line = [], []
for at, size in rhythm(POOL, 420):
    hop_block(MAIN - 88, Y4 - at - size / 2, MAIN + 88, Y4 - at + size / 2, "blue", 0.5, along="y")
    main_line.append((MAIN, Y4 - at, F))
Y5 = Y4 - POOL
m.route(main_line)
count = round((Y4 - Y5 - GAP) / PITCH)
pitch = (Y4 - Y5 - GAP) / count
for i in range(count):
    y = Y4 - pitch * (i + 1)
    hop_block(EASY - 56, y, EASY + 56, y + pitch - GAP, "blue", 1.0, along="y")
    easy_line.append((EASY, y + (pitch - GAP) / 2, F))

m.detail_box((X4 - 324, Y5 - 324, BED - 8), (X4 + 324, Y3 - 16, POOL_FLOOR + 0.5), "tile", bevel=0, lm=32)
PORTAL = (main_line[5][1] + main_line[6][1]) // 2                            # a frame halfway down the pool
m.box((X4 - 320, PORTAL - 24, BED), (X4 - 232, PORTAL + 24, F + 344), "white", lm=5)
m.box((X4 - 232, PORTAL - 24, F + 248), (X4 + 320, PORTAL + 24, F + 344), "white", lm=5)

rooms.pool(m, X4, Y4, Y5, F, F + 128)

FOOT = Y5 - 320
STEPS = (T - F) // 16
HEAD = FOOT - 26 * STEPS                                                    # top of the stairs
RISERS = [m.material(f"riser{i}", "ramp_tile", color=color, scale=0.25) for i, color in enumerate(
    ("#8db4fa", "#b3b4f6", "#d6bcf0"))]
floor(X4 - 330, FOOT - 10, X4 + 330, Y5)
m.route([(X4 - 20, Y5 - 60, F), (X4, Y5 - 260, F)])
first = len(m.solids)
m.stairs((X4 - 224, HEAD, F), (X4 + 320, FOOT, T), "stone", STEPS, rise="-y")
for number, step in enumerate(m.solids[first:first + STEPS]):               # the risers turn from blue to violet
    for f in step.faces:
        if len({p[1] for p in f.points}) == 1 and f.points[0][1] == max(p[1] for p in step.corners):
            f.material = RISERS[number * len(RISERS) // STEPS]
m.route([(X4, FOOT + (HEAD - FOOT) * t, F + (T - F) * t + 24) for t in (0.15, 0.4, 0.65, 0.9)])
m.hull([(x, y, z) for x in (X4 - 320, X4 - 224) for y, z in ((FOOT, BED), (FOOT, F + 40), (HEAD, BED), (HEAD, T + 36))],
       "white")
pool_wall((X4 + 320, FOOT, 0), (X4 + 368, GATE, F + 352), "blue", sides=("-x",))
wall((X4 + 320, HEAD, F), (X4 + 368, FOOT, T + 112), "blue", sides=("-x",))
pool_wall((X4 - 368, HEAD, 0), (X4 - 320, GATE, F + 128), sides=("+x",))
rooms.stairs(m, X4, FOOT, HEAD, F, T)

# ---- 4: the violet ramp, straight out over the sea. ----

MIDDLE = HEAD - 136                                                         # y of the way from here on
CREST = MIDDLE + ASIDE
SOUTH = HEAD - 640
LEDGE = X4 + 768
RAMP5 = 3600
TILE = 256


def deck(x0, y0, x1, y1, z):
    m.box((x0 - 6, y0 - 6, z - 14), (x1, y1, z), "stone")


def base(x0, y0, x1, y1, z, windows=()):
    """The white block under a deck, with square windows (side, along, height above the sea)."""
    m.box((x0, y0, SEABED), (x1, y1, z - 14), "white", lm=8)
    for side, at, up in windows:
        lo, hi = {"-y": ((at - 28, y0 - 0.3, up), (at + 28, y0 + 4, up + 56)),
                  "-x": ((x0 - 0.3, at - 28, up), (x0 + 4, at + 28, up + 56))}[side]
        m.detail_box(lo, hi, "dark", bevel=0)
        for a, b in ((-34, -28), (28, 34)):
            lo, hi = {"-y": ((at + a, y0 - 14, up - 6), (at + b, y0 + 1, up + 62)),
                      "-x": ((x0 - 14, at + a, up - 6), (x0 + 1, at + b, up + 62))}[side]
            m.detail_box(lo, hi, "white", bevel=0, lm=8)
        for a, b in ((-6, 0), (56, 62)):
            lo, hi = {"-y": ((at - 28, y0 - 14, up + a), (at + 28, y0 + 1, up + b)),
                      "-x": ((x0 - 14, at - 28, up + a), (x0 + 1, at + 28, up + b))}[side]
            m.detail_box(lo, hi, "white", bevel=0, lm=8)


def prow(x1, z, top, slope, color, height):
    """The surf face grows out of the deck before it leaves it, so that a player can walk along it.
    top: height of the crest at x1, where the ramp takes over. Returns the height closest to `height` for
    a ramp whose tiles continue the ones here."""
    x0 = x1 - TILE
    def crest(x):
        return top - (x1 - x) * slope
    def foot(x):
        return CREST - (crest(x) - z) / STEEP
    back = x0 + 160
    m.hull([(x0, foot(x0), z), (x0, CREST, z), (back, CREST, crest(back)), (x1, foot(x1), z), (x1, CREST, z),
            (x1, CREST, crest(x1))], color, faces={"side": "white"}, align="local")
    angle = math.radians(ANGLE)
    here = (CREST - min(foot(x0), foot(x1))) * math.cos(angle) + (top - z) * math.sin(angle)
    around = 1 + 1 / STEEP + 1 / math.sin(angle)                            # way around the ramp's section per height
    return height - (height * around - here) % TILE / around


deck(X4 - 368, SOUTH, LEDGE, HEAD, T)
base(X4 - 368, SOUTH, LEDGE, HEAD, T,
     [("-y", X4 - 200, 300), ("-y", X4 - 60, 300), ("-y", X4 + 520, 180), ("-x", HEAD - 420, 300)])
m.detail_box((X4 - 290, SOUTH + 80, T - 2), (LEDGE - 90, HEAD - 330, T + 0.4), "oak", bevel=0)
for y0, y1 in ((SOUTH - 6, HEAD - 400), (HEAD - 210, HEAD)):
    m.box((X4 - 374, y0, T), (X4 - 334, y1, T + 300), "white", lm=5)
m.box((X4 - 374, HEAD - 400, T), (X4 - 334, HEAD - 210, T + 40), "white", lm=5)
m.box((X4 - 374, HEAD - 400, T + 190), (X4 - 334, HEAD - 210, T + 300), "white", lm=5)
m.detail_box((X4 - 5, MIDDLE - 5, T - 1), (X4 + 5, HEAD, T + 0.35), "lilac", bevel=0)
m.detail_box((X4 + 5, MIDDLE - 5, T - 1), (LEDGE - 1, MIDDLE + 5, T + 0.35), "lilac", bevel=0)
parapet(X4 - 334, SOUTH - 6, LEDGE - 24, SOUTH + 18, T)
parapet(LEDGE - 24, SOUTH - 6, LEDGE, MIDDLE - 112, T)
m.box((X4 - 200, SOUTH + 30, T + 6), (X4 + 200, SOUTH + 74, T + 20), "oak")
m.box((X4 - 192, SOUTH + 36, T), (X4 + 192, SOUTH + 68, T + 6), "dark")
rooms.belvedere(m, X4, SOUTH, LEDGE, T)
m.checkpoint(4, (X4 - 320, SOUTH, T), (LEDGE, HEAD - 8, T + 128))
m.spawn(4, (X4 + 330, MIDDLE, T + 1), 0)
m.route([(X4 + 30, HEAD - 180, T), (X4 + 330, HEAD - 200, T), (X4 + 700, MIDDLE, T)])
FALL = -130 / RAMP5
height = prow(LEDGE - 96, T, T + RISE - 96 * FALL, FALL, "violet", 640)
ramp5 = line((LEDGE - 96, CREST, T + RISE - 96 * FALL), (LEDGE + RAMP5, CREST, T + RISE + RAMP5 * FALL), step=512)
m.surf_ramp(ramp5, "violet", angle=ANGLE, height=height, side="right", under="white", lm=12)
ride(ramp5, 9)

# ---- 5: the red ramp, a bend above the sea, and the round terrace. ----

X6 = LEDGE + RAMP5 + 160
EDGE = X6 + 896
deck(X6, MIDDLE - 420, EDGE, MIDDLE + 136, P)
m.box((X6 - 6, MIDDLE + 136, P - 14), (X6 + 480, MIDDLE + 306, P), "stone")
base(X6, MIDDLE - 420, EDGE, MIDDLE + 136, P)
rooms.landing(m, X6, MIDDLE, P, SEABED)
m.box((X6, MIDDLE + 136, SEABED), (X6 + 474, MIDDLE + 300, P - 14), "white", lm=8)
parapet(X6 + 420, MIDDLE - 426, EDGE - 24, MIDDLE - 402, P)
parapet(EDGE - 24, MIDDLE - 426, EDGE, MIDDLE - 112, P)
parapet(X6 + 456, MIDDLE + 136, X6 + 480, MIDDLE + 306, P)
m._volume("checkpoint", None, None, 5, points=[(x, y, z) for z in (P, P + 200) for x, y in (
    (X6, MIDDLE - 420), (EDGE, MIDDLE - 420), (EDGE, MIDDLE + 136), (X6 + 480, MIDDLE + 136), (X6, MIDDLE + 136))])
m.detail_box((X6, MIDDLE - 5, P - 1), (EDGE - 1, MIDDLE + 5, P + 0.35), "scarlet", bevel=0)
m.box((X6 + 470, MIDDLE - 392, P + 6), (X6 + 730, MIDDLE - 348, P + 20), "oak")
m.box((X6 + 478, MIDDLE - 386, P), (X6 + 722, MIDDLE - 354, P + 6), "dark")
plants.pot(m, (EDGE - 74, MIDDLE - 352, P), 56, "white")
plants.agave(m, (EDGE - 74, MIDDLE - 352, P + 56), 56, seed=70)
m.spawn(5, (X6 + 430, MIDDLE, P + 1), 0)
m.route([(X6 + 160, MIDDLE, P), (X6 + 430, MIDDLE, P), (X6 + 830, MIDDLE, P)])
R6, TURN = 2100, 80
curve = arc((EDGE, CREST - R6, P + RISE), R6, 90, 90 - TURN, rise=-125, step=2.5)
slope = 125 / (R6 * math.radians(TURN))
height = prow(EDGE - 96, P, P + RISE + 96 * slope, -slope, "red", 460)
ramp6 = [(EDGE - 96, CREST, P + RISE + 96 * slope)] + curve
m.surf_ramp(ramp6, "red", angle=ANGLE, height=height, side="right", under="white", lm=12)
ride(curve, 8)
OUT = math.radians(-TURN)
end = curve[-1]
DISC = (end[0] + math.cos(OUT) * 760 + ASIDE * math.sin(OUT), end[1] + math.sin(OUT) * 760 - ASIDE * math.cos(OUT))
m.column((*DISC, SEABED), 640, F - SEABED, "white", sides=96, cap="stone")
m.column((*DISC, SEABED - 4), 720, 24 - SEABED, "white", sides=96, cap="stone")
m._volume("finish", None, None, points=[(*on_disc, z) for z in (F, F + 160) for on_disc in (
    (DISC[0] + 636 * math.cos(math.radians(15 * k)), DISC[1] + 636 * math.sin(math.radians(15 * k)))
    for k in range(24))])
m.route([(DISC[0] - math.cos(OUT) * 400, DISC[1] - math.sin(OUT) * 400, F), (*DISC, F)])
with m.at((*DISC, 0), -TURN):
    for y0, y1 in ((-300, -110), (110, 300)):
        m.box((420, y0, F - 8), (468, y1, F + 420), "red")
    m.box((420, -110, F + 260), (468, 110, F + 420), "red")
    m.detail_box((-520, -8, F - 1), (420, 8, F + 0.35), "scarlet", bevel=0)
    for side in (-1, 1):
        plants.pot(m, (380, side * 205, F), 56, "white")
        plants.agave(m, (380, side * 205, F + 56), 56, seed=50 + side)
    rooms.finish(m, F)

m.reset((-6000, -20000, -400), (24000, 6000, 8))

# ---- Towers on the axis of the pool: a landmark from the first courtyard to the finish. ----

for x, y, size, height, turn, color in ((-260, 0, 310, 2100, 14, "yellow"), (120, -420, 340, 2600, -20, "white"),
                                        (420, 160, 290, 1700, 30, "blue"), (60, 330, 260, 1350, 4, "orange"),
                                        (-520, -480, 310, 1550, -8, "pink")):
    with m.at((X4 + x, SOUTH - 3300 + y, 0), turn):
        m.prism([(-size / 2, -size * 0.55), (size / 2, -size * 0.55), (0, size * 0.75)], SEABED, height, color, lm=24)

# ---- Land ----

# One sea floor, so that no sheet of land ends in sight.
m.detail_box((-40000, -40000, -720), (40000, 40000, -700), "seabed", bevel=0, lm=512)


def garden(x, y):
    """Inside the bend: flat behind its low wall, rising a little towards the middle."""
    reach = INNER - 20 - math.dist((max(x, CENTER[0]), y), CENTER)
    mound = 22 * coast.smooth((reach - 180) / 700) * (1 + coast.noise(x / 260, y / 260, 2))
    return BED - 30 + (66 - BED) * coast.smooth(reach / 60) + mound


def between(a, b, count):
    return [a + (b - a) * i / count for i in range(count + 1)]


WEST = [-round(700 * 1.35 ** i) for i in range(8, 0, -1)] + between(-700, X3 - 24, 24)
EAST = [X3 + 324] + between(5900, 24000, 24) + between(24000, 36000, 6)[1:]
rows = between(-1968, -340, 18)
beach = [-1968 - 220 * i for i in range(19, 0, -1)]
coast.terrain(m, WEST, beach + rows, coast.south, "earth", 48)
coast.terrain(m, between(X3 - 24, X4 - 340, 12), beach + rows[:1], coast.south, "earth", 32)
coast.terrain(m, WEST + EAST, coast.steps(340, 14000, 27, 1.105), coast.north, "scrub", 72, coast.dry_hills)
m.terrain(between(X3, X3 + 1984, 22), between(-1920, -304, 18), garden, "earth", lm=16)
ISLANDS = [coast.Island(*island) for island in (
    ((25000, -3000), 5200, 1500, 2300, 70, 20), ((31000, -14000), 6500, 1800, 2900, 100, 21),
    ((21500, -23500), 3600, 1300, 1500, 150, 22), ((6000, -27000), 6000, 1700, 2200, 185, 23),
    ((-14000, -16000), 6500, 2000, 2600, 235, 24))]
for island in ISLANDS:
    island.build(m)

# ---- The village on its island, in sight from the ramps and from the finish ----

dice = random.Random(3)
ISLE = coast.Island((18600, -15400), 2700, 1250, 620, 118, 31, beach=0.5)
ISLE.build(m, cells=(36, 18), lm=80, layers=coast.dry_hills)
places = [(-900 + 215 * i + dice.uniform(-40, 40), 330 + 165 * k + dice.uniform(-25, 25) + 60 * math.sin(i))
          for k in range(4) for i in range(9) if dice.random() < 0.86]
coast.village(m, ISLE.spot, places, 118 + 90, dice)
coast.church(m, ISLE.spot(-150, 180), 118 + 90, 1.25)
coast.lighthouse(m, ISLE.spot(2050, 60))
around = [ISLE.spot(dice.uniform(-2400, 2300), dice.uniform(-900, 900)) for _ in range(76)]
coast.maquis(m, [p for p in around if p[2] > 45], dice)
hills = coast.scattered(coast.north, ((-2500, 15000), (900, 6000)), 460, dice)
dunes = coast.scattered(coast.south, ((-600, 6900), (-3600, -700)), 380, dice, low=30, share=0.3)
coast.maquis(m, hills, dice, (55, 125))
coast.maquis(m, dunes, dice, (24, 52))

# ---- Boats ----

for x, y, yaw, size, sail in ((11200, -9800, 128, 1.0, "white"), (16900, -11600, 112, 1.25, "scarlet"),
                              (9800, -12600, 306, 1.1, "white"), (19800, -8800, 292, 1.3, "white"),
                              (17300, -13100, 138, 1.0, "yellow")):
    coast.sailboat(m, (x, y, 4), yaw, size, sail)

# ---- Plants ----

def in_garden(*places):
    """[(number, place on the ground)] for (angle on the bend, distance from its white wall, ...)."""
    return [(seed, on_circle(angle, INNER - inwards, 39), *more) for seed, (angle, inwards, *more) in enumerate(places)]


def on_beach(*places):
    """The same for (distance from the pool's wall, y, ...)."""
    edge = X4 - 368
    return [(seed, (edge - away, y, coast.south(edge - away, y) - 2), *more)
            for seed, (away, y, *more) in enumerate(places)]


for seed, at, height, ribs in in_garden((78, 260, 330, 7), (55, 210, 280, 7), (40, 420, 400, 6), (22, 230, 300, 7),
                                        (64, 640, 380, 6)):
    plants.organ_pipe(m, at, height, stems=9, seed=seed, ribs=ribs, flowers=3)
for seed, at, size in in_garden(*((84 - 7.4 * i + 3 * math.sin(i * 5), 130 + 90 * (1 + math.sin(i * 2.6)),
                                   64 + 16 * math.sin(i * 1.7)) for i in range(11))):
    plants.agave(m, at, size, seed=seed)
for seed, at, height in in_garden((70, 150, 900), (47, 330, 1040), (13, 170, 860)):
    plants.fan_palm(m, at, height, 185, seed=seed)
for seed, at, size in in_garden((60, 120, 130), (33, 110, 150), (8, 330, 170), (85, 420, 150)):
    plants.prickly_pear(m, at, size, seed=seed)
for seed, at, size in in_garden((73, 96, 17), (71.6, 122, 13), (44, 92, 18), (42.7, 128, 14), (45, 140, 12),
                                (18, 96, 16)):
    plants.barrel(m, at, size, seed)

for seed, at, height in on_beach((330, -2500, 420), (620, -3000, 380), (420, -3500, 460)):
    plants.organ_pipe(m, at, height, seed=30 + seed, ribs=5)
for seed, at, height in on_beach((150, -2380, 1040), (240, -2960, 900), (120, -3420, 1120), (420, -3760, 980),
                                 (1900, -2300, 940)):
    plants.fan_palm(m, at, height, 185, seed=10 + seed)
for seed, (x, y, height) in enumerate(((-420, 620, 300), (-180, 800, 360))):  # behind the window of the first room
    plants.organ_pipe(m, (x, y, coast.north(x, y)), height, seed=60 + seed, ribs=5)

# ---- Reflections ----

m.probe((-400, 0, 170), (-704, -288, F), (0, 288, ROOF))
m.probe((700, 0, 220), (48, -288, 0), (1360, 288, 500))
m.probe((3300, 0, 200), (1408, -192, 0), (X3, 192, GALLERY))
m.probe((X3 + 1500, -700, 260), (X3 + 48, -1920, 0), (X4 + 320, 320, 900))
m.probe((X4, -3900, 260), (X4 - 320, FOOT, 0), (X4 + 320, GATE, 900))
m.probe((X4 + 300, MIDDLE, 700), (X4 - 400, SOUTH - 100, 0), (LEDGE, HEAD + 100, 1500))
m.probe((LEDGE + 1800, MIDDLE - 300, 500), (LEDGE, MIDDLE - 3000, 0), (X6, MIDDLE + 2000, 3000))
m.probe((X6 + 400, MIDDLE, 420), (X6, MIDDLE - 500, 0), (EDGE, MIDDLE + 400, 1500))
m.probe((DISC[0], DISC[1], 200), (DISC[0] - 800, DISC[1] - 800, 0), (DISC[0] + 800, DISC[1] + 800, 900))

# ---- Viewpoints ----

EYE = F + 64
m.camera("0_pink_room", (-560, -60, EYE), 4, 1)
m.camera("0_patio", (130, -40, EYE), 4, 0)
m.camera("1_gallery", (1500, -30, EYE), 3, 1)
m.camera("1_gallery_middle", (3000, -40, EYE + 30), 6, 4)
m.camera("2_court", (X3 + 70, -30, EYE), -10, 0)
m.camera("2_bend", (*on_circle(58, R + 20, F + 90)[:2], F + 90), -42, 3)
m.camera("3_pool", (X4 - 30, Y3 - 60, EYE), -90, 0)
m.camera("3_pool_middle", (X4 - 40, -3700, F + 100), -86, 2)
m.camera("3_stairs", (X4 - 20, Y5 - 30, EYE), -88, -8)
m.camera("4_belvedere", (X4 - 210, HEAD - 70, T + 64), -24, 4)
m.camera("4_ledge", (X4 + 470, MIDDLE - 10, T + 64), 0, 8)
m.camera("4_ramp", (LEDGE + 1300, MIDDLE - 10, T - 60), 0, 6)
m.camera("5_landing", (X6 + 330, MIDDLE - 20, P + 64), -6, 6)
m.camera("5_bend", (*curve[12][:2], P + 60), -58, 4)
m.camera("5_finish", (DISC[0] - math.cos(OUT) * 560, DISC[1] - math.sin(OUT) * 560, EYE), -TURN, 0)
m.camera("5_look_back", (DISC[0] + 200, DISC[1] - 300, EYE), 150, -2)
m.camera("overview_house", (4200, -7200, 2600), 62, 20)
m.camera("overview_sea", (15800, -10800, 1500), 150, 8)
