"""A compact training space: a hop strip across a pool, a straight and a curved surf ramp, a gallery
lit only through a light well, and a room lit only by coloured strips.

Decks lie 64 units above the sea. Walls are multiples of 64 units, the panel size of the concrete.
"""

from mapkit import Map, arc, line
from rhythm import rhythm

m = Map("gym", title="Gym", preset="bhop", lightmap=6, exposure=0.42)
m.sky("cumulus", sun_azimuth=232)
m.fog(density=2.2e-5, falloff=8e-4)
m.water(0, (-40000, -40000), (40000, 40000), color="#0d4a52", waves=0.6)

DECK, UPPER = 64, 448
m.material("stone_deck", "travertine", variation=0.03)
m.material("wall", "concrete_panel")
m.material("ramp_white", "ramp_tile")
m.material("ramp_teal", "ramp_tile", color="#4fb5ac")
m.material("coral", "plaster", color="#f5a88c")
m.plain("polished_brass", (0.83, 0.60, 0.27), roughness=0.07, metallic=1, surface="metal")
m.glow("cyan", "#35d6ff", 7)
m.glow("rose", "#ff3d74", 7)
m.glow("amber", "#ff9a3d", 7)
m.glow("cyan_lamp", "#35d6ff", 30)  # strong enough to light a room
m.glow("rose_lamp", "#ff3d74", 30)


def deck(lo, hi, top=DECK, material="stone_deck", base="basalt"):
    """A floor slab that reaches 8 units over a recessed base standing in the sea."""
    m.box((*lo, top - 16), (*hi, top), material)
    m.box((lo[0] + 8, lo[1] + 8, -160), (hi[0] - 8, hi[1] - 8, top - 16), base)


# ---- Start terrace, under a roof with a round opening ----

deck((-1024, -512), (-128, 512))
m.slab_with_hole((-1024, -256, 384), (-448, 256, 416), (-704, 0), 120, "wall")
m.wall((-1024, -256, DECK), (-992, 256, 384), "basalt", courses=(192,), bay=128, accent="brass")
m.wall((-992, 224, DECK), (-448, 256, 384), "wall", courses=(192,), bay=128)
for x in (-896, -704, -512):
    m.column((x, -224, DECK), 14, 320, "plaster")
m.strip((-991.9, -192, 224), (-991.9, 192, 224), "amber", width=3, facing=(1, 0, 0))
m.box((-976, -128, DECK), (-944, 128, DECK + 18), "oak")
m.box((-640, 340, DECK), (-576, 404, DECK + 48), "basalt")
m.sphere((-608, 372, DECK + 48 + 34), 34, "polished_brass")

m.start((-1024, -512, DECK), (-128, 512, DECK + 128))
m.spawn(0, (-704, 0, DECK + 1), yaw=0)

# ---- Pool with the hop strip ----

m.box((-128, -264, -72), (1792, 264, -64), "glazed_tile")
m.box((-136, -256, -160), (-128, 256, DECK - 16), "glazed_tile")
m.box((1792, -256, -160), (1800, 256, DECK - 16), "glazed_tile")
STRIP = [(-128 + at, (0, 32, 0, -32)[i % 4], size) for i, (at, size) in enumerate(rhythm(1920, 420))]
for x, y, size in STRIP:
    m.bhop_block((x, y, DECK), size=(size, 160), foot=-64, glow="cyan", align="local")
    m.linger((x - size / 2, y - 80, DECK), (x + size / 2, y + 80, DECK + 32), seconds=1.5)

# South walk, open to the sea.
deck((-128, -384), (1792, -256))
m.balustrade([(-128, -376, DECK), (1792, -376, DECK)])

# ---- North arcade and gallery ----

m.box((-128, 256, DECK - 16), (1792, 1056, DECK), "concrete_floor")
m.box((-128, 264, -160), (1792, 1048, DECK - 16), "basalt", faces={"-y": "glazed_tile"})
for i in range(6):
    m.arched_wall((-128 + i * 320, 272, DECK), (192 + i * 320, 272, DECK), 32, 320, 224, 160, "wall",
                  trim=12, foot=16)
m.box((-134, 248, 384), (1798, 864, 412), "wall", faces={"bottom": "plaster"})
m.box((-128, 480, DECK), (-32, 512, 384), "wall")
m.box((-32, 480, 256), (96, 512, 384), "wall")
m.wall((96, 480, DECK), (1792, 512, 384), "wall", faces={"+y": "plaster"}, courses=(192,))
m.wall((-127, 288, DECK), (-96, 480, 384), "wall", sides=("+x",))
# Shell. The light well between y = 880 and 1024 is open to the sky and higher than the roof. The
# sun only reaches the top of its coral wall, so the gallery itself gets nothing but bounced light.
m.box((-128, 512, DECK), (-96, 1024, 384), "concrete_board", faces={"+x": "plaster"})
m.box((-128, 864, 384), (-96, 1024, 512), "concrete_board", faces={"+x": "plaster"})
m.wall((-128, 1024, DECK), (1184, 1056, 512), "concrete_board", faces={"-y": "coral"}, sides=("-y",))
m.box((-96, 864, 320), (1152, 880, 512), "plaster")
m.box((1152, 864, 384), (1184, 1024, 512), "concrete_board", faces={"-x": "plaster"})
for i in range(5):
    m.column((64 + i * 256, 736, DECK), 16, 320, "plaster")
m.box((320, 584, DECK), (832, 608, DECK + 18), "oak")

# The strip room at the east end.
m.box((1152, 512, DECK), (1184, 672, 384), "plaster")
m.box((1152, 800, DECK), (1184, 1024, 384), "plaster")
m.box((1152, 672, 256), (1184, 800, 384), "plaster")
m.box((1184, 864, DECK), (1792, 896, 416), "wall")
m.box((1184, 896, DECK), (1792, 1056, 128), "concrete_board", faces={"top": "stone_deck"})
m.box((1760, 512, DECK), (1792, 672, 384), "wall")
m.box((1760, 800, DECK), (1792, 864, 384), "wall")
m.box((1760, 672, 256), (1792, 800, 384), "wall")
for i in range(5):
    x = 1248 + i * 112
    glow = ("cyan_lamp", "rose_lamp")[i % 2]
    m.strip((x, 512.1, DECK + 16), (x, 512.1, 384), glow, width=5, facing=(0, 1, 0))
    m.strip((x, 512, 383.9), (x, 864, 383.9), glow, width=5, facing=(0, 0, -1))

# ---- East terrace and the great stair ----

deck((1792, -512), (2112, 1056))
m.box((2112, -192, -160), (2752, 192, DECK), "basalt")
m.stairs((2112, -192, DECK), (2752, 192, UPPER), "stone_deck", steps=24, rise="+x")
for y0, y1 in ((-224, -192), (192, 224)):
    m.hull([(2112, y, z) for y in (y0, y1) for z in (-160, DECK + 48)] +
           [(2752, y, z) for y in (y0, y1) for z in (-160, UPPER + 48)], "wall")
    middle = (y0 + y1) / 2
    m.tube([(2116, middle, DECK + 58), (2748, middle, UPPER + 57)], 2, "brass", sides=16)
deck((2752, -512), (3264, 512), top=UPPER, base="concrete_board")
m.arched_wall((3216, 512, UPPER), (3216, -512, UPPER), 32, 512, 448, 192, "wall",
              trim=16, foot=20, cap=14)
m.balustrade([(2760, 224, UPPER), (2760, 504, UPPER), (3200, 504, UPPER)])
m.balustrade([(2760, -224, UPPER), (2760, -504, UPPER), (2864, -504, UPPER)])
m.balustrade([(3152, -504, UPPER), (3200, -504, UPPER)])
m.checkpoint(1, (2752, -512, UPPER), (3200, 512, UPPER + 128))
m.spawn(1, (3008, -128, UPPER + 1), yaw=-90)

# ---- Surf ramps ----

straight = [(3008, -640, 384), (3008, -1920, 320)]
m.surf_ramp(straight, "ramp_white", angle=54, height=288, under="concrete_board")
curve = arc((2240, -2112, 336), 832, 0, -90, rise=-64)
m.surf_ramp(curve, "ramp_teal", angle=54, height=288, side="right", under="concrete_board")
for path, glow in ((straight, "rose"), (curve, "amber")):
    m.detail_sweep(path, [(0.9, -0.9), (0, 0.7), (-0.9, -0.9)], glow, bevel=0)
for y, z in ((-900, 90), (-1280, 70), (-1660, 50)):
    m.box((2976, y - 24, -160), (3040, y + 24, z), "wall")
for x, y, z in ((3000, -2380, 40), (2800, -2660, 20), (2500, -2860, 10)):
    m.box((x - 28, y - 28, -160), (x + 28, y + 28, z), "wall")

deck((1184, -3104), (2016, -2560))
m.arched_wall((1248, -2592, DECK), (1248, -3072, DECK), 32, 384, 288, 160, "wall",
              trim=14, foot=20, cap=14)
m.balustrade([(1192, -2568, DECK), (2008, -2568, DECK)])
m.finish((1184, -3104, DECK), (1700, -2560, DECK + 160))

# Basalt stacks out at sea.
for i, (x, y, radius, height) in enumerate((
        (5200, 1900, 420, 1500), (6100, 1000, 300, 900), (4700, -4700, 520, 1250),
        (-900, -6200, 620, 1000), (-5200, -2600, 480, 1700), (900, 5600, 700, 1350),
        (2300, 6400, 380, 2000), (-4300, 4200, 540, 1150))):
    m.sea_stack((x, y, 0), radius, height, seed=i, fine=False)
m.sea_stack((2760, 1500, 0), 230, 560, seed=11, column=62)
m.sea_stack((3140, 1330, 0), 130, 210, seed=12, column=52)

# ---- The intended line, for the bot ----

m.route([(-704, 0, DECK), (-400, 0, DECK), (-180, 0, DECK)])
m.route([(x, y, DECK) for x, y, _ in STRIP])
m.route([(1860, 0, DECK), (2060, 0, DECK), (2300, 0, 204), (2540, 0, 348), (2740, 0, UPPER),
         (2960, -60, UPPER), (3008, -300, UPPER), (3010, -480, UPPER)])
# Along the right-hand faces, about 100 units below their crests.
m.route([(2916, y, 284 - (-640 - y) * 0.05) for y in (-740, -940, -1180, -1420, -1660, -1860)])
m.route([(p[0], p[1], p[2] - 88) for p in arc((2240, -2112, 336), 832 - 92, 0, -90, rise=-64, step=11.25)])
m.route([(2060, -2840, 180), (1860, -2830, DECK), (1600, -2830, DECK)])

m.reset((-6000, -6000, -400), (6000, 6000, -30))

# ---- Reflections and viewpoints ----

m.probe((-704, 0, 180), (-1024, -256, 64), (-448, 256, 384))
m.probe((832, 0, 160), (-128, -256, 0), (1792, 256, 640))
m.probe((512, 384, 200), (-96, 288, 64), (1792, 480, 384))
m.probe((512, 660, 200), (-96, 512, 64), (1152, 1024, 384))
m.probe((1472, 700, 200), (1184, 512, 64), (1760, 864, 384))
m.probe((1952, 0, 200), (1792, -512, 64), (2112, 512, 700))
m.probe((2980, 0, 600), (2752, -512, 448), (3200, 512, 1100))
m.probe((2700, -1600, 420), (1000, -3200, 0), (3500, -512, 900))

m.camera("start", (-860, -60, 128), 4, 2)
m.camera("strip", (-60, -150, 150), 14, 8)
m.camera("arcade", (-40, 330, 128), 6, -2)
m.camera("gallery", (-60, 560, 128), 24, -3)
m.camera("strips", (1230, 850, 128), -32, -2)
m.camera("stair", (1840, -420, 128), 40, -10)
m.camera("surf", (2900, -470, 540), -84, 14)
m.camera("curve", (2700, -1900, 330), -55, 8)
m.camera("overview", (-900, -1500, 900), 32, 16)
m.camera("stacks", (2050, 900, 128), 32, -8)
