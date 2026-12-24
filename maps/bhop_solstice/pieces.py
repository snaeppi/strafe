"""The parts Solstice is put together from. Every one takes the map that it is added to first."""

import math
import random
from dataclasses import replace

from geom import add, cross, mul
from mapkit import arc

SLAB = 240  # size of the marble slabs, larger than any hop block


def materials(m):
    m.material("stone", "travertine")
    m.material("boards", "concrete_board", color="#f4ebdd")
    m.material("cast", "concrete_panel", color="#efe7da", variation=0)
    m.material("pale", "concrete_panel", color=(1.50, 1.42, 1.27), variation=0)  # limewashed, for rooms
    m.material("dark", "basalt")
    m.material("slab", "marble", color=(1.45, 1.38, 1.18), scale=SLAB / 128)
    m.plain("gilt", "#dcae60", roughness=0.28, metallic=0.65, surface="metal")  # inlays: shines in the shade too
    m.plain("bronze", "#8f6a3e", roughness=0.38, metallic=1, surface="metal")
    m.plain("leaf", "#6b7a62", roughness=0.8)
    m.plain("earth", "#4a3a2c", roughness=0.95)
    m.glow("lamp", "#ffb46e", 9)
    m.glow("ember", "#ff5210", 5)
    m.plain("coal", "#1d1917", roughness=0.85)
    m.glow("alabaster", "#ffdcb4", 2.4)
    m.glow("cove", "#ffe0bd", 14)


def unseen(m):
    """Turns the last solid into a mark for a place that nobody can see and no light reaches. It is not drawn, and
    what it covers of other surfaces stays out of the lightmap, where its black would bleed into what is lit."""
    m.solids[-1].faces = [replace(f, hidden=True) for f in m.solids[-1].faces]


# ---- The route ----


def landing(m, x0, y0, x1, y1):
    """The rules of a hop block whose surface is z = 0 here. It has to be left within a quarter of a second."""
    m.linger((x0, y0, 0), (x1, y1, 32))
    m.route([((x0 + x1) / 2, (y0 + y1) / 2, 0)])


def top(m, x0, y0, x1, y1, number):
    """One marble slab without joints, over a brass line. `number` picks its veins."""
    corner = ((x0 + x1 - SLAB) / 2 + SLAB * (number % 2), (y0 + y1 - SLAB) / 2 + SLAB * (number // 2 % 2), 0)
    m.box((x0, y0, -10), (x1, y1, 0), "slab", align=corner)
    m.box((x0 + 3, y0 + 3, -13), (x1 - 3, y1 - 3, -10), "brass", kind="detail", bevel=0)


def hop(m, h, foot, number, shaft="boards", inset=0.5):
    """A hop block on a pier that stands on `foot`. inset: width of the pier."""
    a, b = h.length / 2, h.width / 2
    with m.at((h.x, h.y, h.z), h.yaw):
        top(m, -a, -b, a, b, number)
        m.box((10 - a, 10 - b, -44), (a - 10, b - 10, -13), "cast", align="local")
        m.box((-a * inset, -b * inset, foot - h.z), (a * inset, b * inset, -44), shaft)
        landing(m, -a, -b, a, b)


def rest(m, stage, lo, hi, z, foot, spawn, yaw, route):
    """The calm platform at the start of a stage, with solid walls below it down to `foot`."""
    m.box((*lo, z - 16), (*hi, z), "stone")
    high = z - 16 - foot
    m.wall((lo[0] + 10, lo[1] + 10, foot), (hi[0] - 10, hi[1] - 10, z - 16), "boards", base=0,
           courses=range(high - 120, 40, -256) if high > 184 else (), sides=("-x", "+x", "-y", "+y"))
    if stage:
        m.checkpoint(stage, (*lo, z), (*hi, z + 400))
    m.spawn(stage, (*spawn, z + 1), yaw)
    m.route([(*p, z) for p in route])


# ---- Structure ----


def pier(m, x, y, foot, top, size=(56, 72), yaw=0.0):
    """A pier of the colonnades: basalt foot, board-formed shaft, a brass joint under the beam."""
    a, b = size[0] / 2, size[1] / 2
    with m.at((x, y, 0), yaw):
        m.box((-a - 3, -b - 3, foot), (a + 3, b + 3, foot + 14), "dark")
        m.box((-a, -b, foot + 14), (a, b, top - 5), "boards")
        m.box((4 - a, 4 - b, top - 5), (a - 4, b - 4, top), "brass", bevel=0)


def bar(m, path, width, height, material, **options):
    """A rectangular bar whose underside follows the path."""
    w = width / 2
    m.sweep(path, [(-w, 0), (w, 0), (w, height), (-w, height)], material, **options)


def beam(m, path, width=84, height=64):
    bar(m, path, width, height, "boards")
    bar(m, [(p[0], p[1], p[2] + height) for p in path], width + 10, 10, "stone")


def ring(m, center, r0, r1, z0, z1, a0, a1, material, step=2.5, inner=None, **options):
    """Part of a round wall, from angle a0 to a1. inner: another material for its inner face."""
    bar(m, arc((*center, z0), (r0 + r1) / 2, a0, a1, step=step), r1 - r0, z1 - z0, material,
        materials={3: inner or material}, ends=(a0 + 90, a1 + 90), **options)


def joints(m, center, radius, levels, a0, a1):
    """Shadow gaps between the pours of a round wall whose face has this radius."""
    for z in levels:
        ring(m, center, radius - 0.7, radius + 0.7, z - 1.25, z + 1.25, a0, a1, "dark", kind="detail", bevel=0, lm=64)


def arcade(m, start, end, count, width, opening, foot, deck, crown=640):
    """Round arches from the sea bed up to the deck."""
    along = math.degrees(math.atan2(end[1] - start[1], end[0] - start[0]))
    bay = math.dist(start, end) / count
    with m.at((*start, 0), along):
        for i in range(count):
            m.arched_wall((bay * i, 0, foot), (bay * (i + 1), 0, foot), width, deck - 14 - foot, opening,
                          crown - opening / 2 - foot, "boards", intrados="cast", trim=18, accent="stone")
        for i in range(count + 1):
            half = (bay - opening) / 2 + 8
            m.box((bay * i - half, -width / 2 - 8, foot), (bay * i + half, width / 2 + 8, 26), "dark")
        bar(m, [(0, 0, deck - 14), (bay * count, 0, deck - 14)], width + 16, 14, "stone")


# ---- Floors. Everything here lies a hair over the paving and has no collision ----

FLUSH = dict(kind="detail", bevel=0)


def border(m, lo, hi, z, inset=22):
    """A band of basalt and a brass line around a platform."""
    for near, wide, material in ((inset, 12, "dark"), (inset + 20, 2, "gilt")):
        x0, y0, x1, y1 = lo[0] + near, lo[1] + near, hi[0] - near, hi[1] - near
        for a, b in (((x0, y0), (x1, y0 + wide)), ((x0, y1 - wide), (x1, y1)),
                     ((x0, y0 + wide), (x0 + wide, y1 - wide)), ((x1 - wide, y0 + wide), (x1, y1 - wide))):
            m.box((*a, z - 0.4), (*b, z + 0.2), material, **FLUSH)


def circle(m, center, z, r0, r1, material):
    ring(m, center, r0, r1, z - 0.4, z + 0.2, 0, 360, material, step=max(2.5, min(10, 90 / math.sqrt(r1))), **FLUSH)


def sun(m, center, z, radius, rays=16, turn=0.0):
    """The sun as a floor inlay: a brass disc, rays of basalt and brass, and rings around them."""
    core = 0.2 * radius
    m.column((*center, z - 0.4), core, 0.6, "gilt", sides=48, **FLUSH)
    circle(m, center, z, core + 0.04 * radius, core + 0.07 * radius, "dark")
    for k in range(rays):
        reach, half, material = (0.80, 0.030, "dark") if k % 2 else (0.92, 0.045, "gilt")
        with m.at((*center, 0), turn + 360 * k / rays):
            m.prism([(0.31 * radius, -half * radius), (reach * radius, 0), (0.31 * radius, half * radius)],
                    z - 0.4, z + 0.2, material, **FLUSH)
    circle(m, center, z, 0.95 * radius, 0.965 * radius, "gilt")
    circle(m, center, z, 0.985 * radius, 1.05 * radius, "dark")


def inlay(m, points, z):
    """Two brass lines in the floor that lead to the next stage."""
    path = [(*p, z) for p in points]
    for side in (-8, 8):
        m.detail_sweep(path, [(side - 1, -0.3), (side + 1, -0.3), (side + 1, 0.12), (side - 1, 0.12)], "gilt", bevel=0)


# ---- Things of human size ----


def rail(m, a, b, z):
    """A brass handrail that keeps people on a platform."""
    size = math.dist(a, b)
    with m.at((*a, z), math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))):
        m.clip_box((0, -2, 0), (size, 2, 42))
        count = max(1, round(size / 104))
        for i in range(count + 1):
            x = min(max(size * i / count, 3), size - 3)
            m.box((x - 0.8, -2.5, 0), (x + 0.8, 2.5, 39), "brass", kind="detail", bevel=0.3)
        m.tube([(0, 0, 40.5), (size, 0, 40.5)], 2.2, "brass")
        for h in (13, 26):
            m.tube([(2, 0, h), (size - 2, 0, h)], 0.7, "brass", sides=6)


def door(m, x, y, z, yaw):
    """An oak door in a stone frame, on a wall that faces `yaw`."""
    with m.at((x, y, z), yaw):
        m.box((-6, -44, -0.4), (14, -32, 116), "cast", kind="detail")
        m.box((-6, 32, -0.4), (14, 44, 116), "cast", kind="detail")
        m.box((-6, -44, 116), (14, 44, 130), "cast", kind="detail")
        m.box((-6, -32, -0.4), (3, 32, 116), "oak", turn=("side",), kind="detail", bevel=0)
        m.strip((3, 24, 38), (3, 24, 64), "brass", width=2, depth=1.6, facing=(1, 0, 0))
        m.strip((8, -31, 115.6), (8, 31, 115.6), "lamp", width=3, depth=0.4, facing=(0, 0, -1))


def bench(m, x, y, z, yaw, length=160):
    """A stone seat on two basalt feet. It faces `yaw`."""
    a = length / 2
    with m.at((x, y, z), yaw):
        m.box((-15, -a, 12), (15, a, 18), "stone")
        for side in (-1, 1):
            m.box((-11, side * (a - 26) - 9, 0), (11, side * (a - 26) + 9, 12), "dark")


def sconce(m, x, y, z, yaw, light=1.4):
    """A lamp on a wall that faces `yaw`. It throws its light down at the floor in front of it."""
    with m.at((x, y, z), yaw):
        m.box((-1, -7, -26), (3, 7, 26), "bronze", kind="detail", bevel=0.4)
        m.box((3, -4, -20), (9, 4, 20), "lamp", kind="detail", bevel=0)
        m.box((3, -7, 20), (12, 7, 26), "bronze", kind="detail", bevel=0.4)
        m.lamp((24, 0, -30), "#ffe4c8", light, radius=9, target=(150, 0, -230), cone=125)


def turned(m, profile, material):
    """A vessel: a loft over [(radius, height), ...]."""
    sides = 20
    m.loft([[(r * math.cos(2 * math.pi * k / sides), r * math.sin(2 * math.pi * k / sides), h) for k in range(sides)]
            for r, h in profile], material, lm=5)


def coal(m, middle, size, dice):
    """A broken lump, longer than it is high."""
    turn, points = dice.uniform(0, math.pi), []
    for k in range(11):  # spread evenly over a ball, then roughened
        h = 1 - (2 * k + 1) / 11
        a, r, far = k * 2.39996, math.sqrt(1 - h * h), size * dice.uniform(0.72, 1.12)
        along, across = 1.3 * r * math.cos(a) * far, 0.95 * r * math.sin(a) * far
        points.append(add(middle, (along * math.cos(turn) - across * math.sin(turn),
                                   along * math.sin(turn) + across * math.cos(turn), 0.8 * h * far)))
    m.hull(points, "coal", kind="detail", bevel=0)


def brazier(m, x, y, z, light=0.6):
    """A bronze fire bowl on a basalt plinth."""
    with m.at((x, y, z)):
        m.box((-17, -17, 0), (17, 17, 5), "dark")
        m.box((-13, -13, 5), (13, 13, 30), "dark")
        with m.at((0, 0, 30)):
            m.clip_box((-20, -20, 0), (20, 20, 20))
            turned(m, ((8, 0), (9, 2), (7, 5), (16, 9), (23, 15), (26, 21), (25, 21.5), (20, 17)), "bronze")
            m.column((0, 0, 17), 19.5, 1.5, "ember", sides=20, kind="detail", bevel=0)  # the glow between the coals
            dice = random.Random(round(x + y))
            for ring, count, up in ((16.5, 13, 19), (11, 9, 20.5), (5.5, 5, 22), (0, 1, 24)):
                for i in range(count):
                    a, size = 2 * math.pi * (i + dice.uniform(-0.2, 0.2)) / count, dice.uniform(3.4, 4.6)
                    middle = (ring * math.cos(a), ring * math.sin(a), up + dice.uniform(-0.6, 0.6))
                    coal(m, middle, size, dice)
            m.lamp((0, 0, 44), "#ffcb9c", light, radius=12)


def agave(m, x, y, z, seed, size=52):
    """A rosette of thick pointed leaves in a stone pot."""
    dice, leaves = random.Random(seed), 26
    with m.at((x, y, z)):
        m.column((0, 0, 0), 21, 34, "cast", sides=12, kind="clip")
        m.column((0, 0, 0), 13.3, 2, "cast", sides=20, kind="detail", bevel=0)
        unseen(m)  # the floor under the pot
        turned(m, ((13, 0), (17, 7), (20.5, 18), (21, 27), (19.5, 31), (21.5, 32), (21.5, 34), (18.5, 34), (18, 31)),
               "cast")
        m.column((0, 0, 30.5), 18.4, 1, "earth", sides=24, kind="detail", bevel=0)
        for i in range(leaves):
            share = (i + 0.5) / leaves
            a = i * 2.39996 + dice.uniform(-0.12, 0.12)
            rise = math.radians(82 - 70 * share ** 0.8 + dice.uniform(-4, 4))
            length = size * (0.72 + 0.4 * math.sin(math.pi * (0.25 + 0.6 * share))) * dice.uniform(0.92, 1.06)
            flat, side = (math.cos(a), math.sin(a), 0.0), (math.sin(a), -math.cos(a), 0.0)
            center, rings = add((0, 0, 31), mul(flat, 0.05 * size)), []
            for k, width in enumerate((0.55, 0.95, 1.0, 0.72, 0.36, 0.05)):
                pitch = rise + 0.09 * k * (1 if share < 0.7 else -0.4)
                ahead = add(mul(flat, math.cos(pitch)), (0, 0, math.sin(pitch)))
                up, w = cross(side, ahead), 0.115 * size * width
                rings.append([add(center, add(mul(side, u * w), mul(up, v * w)))
                              for u, v in ((1, 0.32), (0.5, -0.12), (-0.5, -0.12), (-1, 0.32), (0, 0.10))])
                center = add(center, mul(ahead, length / 5))
            m.loft(rings, "leaf", lm=8)
