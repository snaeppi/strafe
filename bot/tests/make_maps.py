"""Writes the maps that the bot is tested on: map.bmap and route.txt, without anything to render.

    python3 bot/tests/make_maps.py <output folder> [map ...]
"""

import math
import pathlib
import struct
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools/mapkit"))
import bmap  # noqa: E402


def sub(a, b): return tuple(x - y for x, y in zip(a, b))
def add(a, b): return tuple(x + y for x, y in zip(a, b))
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def unit(a): return tuple(x / math.sqrt(dot(a, a)) for x in a)


def split(face):
    """A sloped piece of a curve has twisted faces. Cut those in two so that the piece stays convex and
    meets its neighbours without a lip."""
    if len(face) != 4:
        return [face]
    a, b, c, d = face
    outside = dot(unit(cross(sub(b, a), sub(c, a))), sub(d, a))
    if abs(outside) < 1e-3:
        return [face]
    return [[b, c, d], [d, a, b]] if outside > 0 else [[a, b, c], [c, d, a]]


class Map:
    """Laid out by a pen that walks from the start to the finish and draws the route on its way."""

    def __init__(self, name, preset, fall=600):
        self.name, self.preset, self.fall = name, preset, fall
        self.planes, self.brushes, self.volumes, self.spawns, self.route = [], [], [], [], []
        self.at, self.heading = (0.0, 0.0, 0.0), 0.0
        self.lowest = 0.0

    # ---- The pen ----

    def axes(self):
        c, s = math.cos(math.radians(self.heading)), math.sin(math.radians(self.heading))
        return (c, s, 0), (-s, c, 0)  # ahead, left

    def ahead(self, forward, left=0.0, up=0.0):
        a, l = self.axes()
        return tuple(p + a[i] * forward + l[i] * left + (up if i == 2 else 0) for i, p in enumerate(self.at))

    def go(self, forward, left=0.0, up=0.0):
        self.at = self.ahead(forward, left, up)
        self.lowest = min(self.lowest, self.at[2])

    def mark(self, forward=0.0, left=0.0, up=0.0, radius=96):
        self.route.append((*self.ahead(forward, left, up), radius))

    # ---- Solids ----

    def _convex(self, faces):
        first = len(self.planes)
        for face in faces:
            n = unit(cross(sub(face[1], face[0]), sub(face[2], face[0])))
            self.planes.append({"normal": n, "distance": dot(n, face[0])})
        return first, len(faces)

    def _prism(self, start, end, profile, tilt=(0, 0)):
        """profile: (left, up) corners, counter-clockwise seen by a player looking back at the start.
        tilt: degrees by which the start and end cuts are turned, to close joints in curves."""
        direction = unit((end[0] - start[0], end[1] - start[1], 0))
        left = (-direction[1], direction[0], 0)
        corner = lambda p, side, up, turn: tuple(
            p[i] + left[i] * side + direction[i] * side * math.tan(math.radians(turn)) + (up if i == 2 else 0)
            for i in range(3))
        a = [corner(start, s, u, tilt[0]) for s, u in profile]
        b = [corner(end, s, u, tilt[1]) for s, u in profile]
        n = len(profile)
        faces = [a[::-1], b] + [[a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]] for i in range(n)]
        middle = tuple(sum(p[i] for p in a + b) / (2 * n) for i in range(3))
        for face in faces:
            normal = cross(sub(face[1], face[0]), sub(face[2], face[0]))
            if dot(normal, sub(face[0], middle)) < 0:
                face.reverse()
        return self._convex([part for face in faces for part in split(face)])

    def _solid(self, *args, **kwargs):
        first, count = self._prism(*args, **kwargs)
        self.brushes.append({"first_plane": first, "plane_count": count, "surface": 0})

    def _volume(self, kind, start, end, half, height, stage=0, param=(0, 0, 0)):
        first, count = self._prism(start, end, [(-half, 0), (half, 0), (half, height), (-half, height)])
        self.volumes.append({"first_plane": first, "plane_count": count, "kind": bmap.VOLUME[kind],
                             "stage": stage, "param": param})

    # ---- Pieces. Each leaves the pen at its far end. ----

    def platform(self, length, width=512, kind=None):
        """kind: start, finish or checkpoint"""
        half = width / 2
        self._solid(self.at, self.ahead(length), [(-half, -32), (half, -32), (half, 0), (-half, 0)])
        stage = 0 if kind == "finish" else len(self.spawns)
        if kind:
            self._volume(kind, self.at, self.ahead(length), half, 128, stage)
        if kind in ("start", "checkpoint"):
            self.spawns.append({"origin": self.ahead(length / 2, up=1), "yaw": self.heading})
        for part in ((0.5, 0.9) if kind == "start" else (0.15,) if kind == "finish" else (0.15, 0.5, 0.9)):
            self.mark(length * part)
        self.go(length)

    def plaza(self, size, aside, above=0.0):
        """A square floor with a small checkpoint `aside` of the straight way across, and `above` the floor."""
        self._solid(self.at, self.ahead(size), [(-size / 2, -32), (size / 2, -32), (size / 2, 0), (-size / 2, 0)])
        near, far = self.ahead(size / 2 - 100, aside, above), self.ahead(size / 2 + 100, aside, above)
        self._volume("checkpoint", near, far, 100, 128, len(self.spawns))
        self.spawns.append({"origin": self.ahead(size / 2, aside, 1), "yaw": self.heading})
        self.mark(size * 0.1)
        self.mark(size / 2, aside)
        self.mark(size * 0.9)
        self.go(size)

    def hop(self, gap, turn=0.0, up=0.0, size=128, side=0.0):
        """A gap and a hop block behind it. The path bends by `turn` degrees in the middle of the gap."""
        self.go(gap / 2)
        self.heading += turn
        self.go(gap / 2, up=up)
        half = size / 2
        block = [(side - half, -16), (side + half, -16), (side + half, 0), (side - half, 0)]
        self._solid(self.at, self.ahead(size), block)
        self.mark(half, side)
        self.go(size)

    def ramp(self, length, side, turn=0.0, sink=0.0, angle=54.0, height=384.0):
        """A surf ramp. The pen follows the surfer half way up the face. side: the side of the player
        on which the ramp is, 1 = left."""
        run = height / math.tan(math.radians(angle))
        pieces = max(1, math.ceil(abs(turn) / 2.5))  # like arc() in mapkit
        step, bend = length / pieces, turn / pieces
        marks = max(1, round(length / 300)) / pieces  # route points per piece
        for i in range(pieces):
            self.heading += bend / 2
            start, end = self.at, self.ahead(step, up=-sink / pieces)
            low, high = side * -run / 2, side * run / 2  # the face passes through the pen's line
            profile = [(low, -height / 2), (high, -height / 2), (high, height / 2)]
            self._solid(start, end, profile, tilt=(bend / 2 if i else 0, -bend / 2 if i + 1 < pieces else 0))
            # The hull touches the face with its nearest edge.
            clear = 16 * (abs(self.axes()[1][0]) + abs(self.axes()[1][1])) + 4
            for k in range(int(i * marks + 0.5), int((i + 1) * marks + 0.5)):
                t = (k + 0.5) / marks - i
                self.mark(step * t, -side * clear, -sink / pieces * t)
            self.go(step, up=-sink / pieces)
            self.heading += bend / 2

    def finish(self, folder):
        lo, hi = self.lowest - self.fall, self.lowest - self.fall + 200
        n = [(-1, 0, 0), (1, 0, 0), (0, -1, 0), (0, 1, 0), (0, 0, -1), (0, 0, 1)]
        d = [60000] * 4 + [-lo, hi]
        self.volumes.append({"first_plane": len(self.planes), "plane_count": 6, "kind": bmap.VOLUME["reset"],
                             "stage": 0, "param": (0, 0, 0)})
        self.planes += [{"normal": a, "distance": b} for a, b in zip(n, d)]
        folder.mkdir(parents=True, exist_ok=True)
        vertex = {"position": (0, 0, 0), "normal": (0, 0, 1), "tangent": (1, 0, 0, 1), "uv": (0, 0),
                  "lightmap_uv": (0, 0)}
        bmap.write(folder / "map.bmap", {
            "META": [{"name": self.name, "title": self.name, "preset": bmap.PRESET[self.preset],
                      "stage_count": len(self.spawns), "bounds": (-1000, -1000, -1000, 1000, 1000, 1000)}],
            "PLAN": self.planes, "BRSH": self.brushes, "VOLU": self.volumes, "SPWN": self.spawns,
            "VERT": [vertex] * 3, "INDX": [{"index": i} for i in range(3)],
            "DRAW": [{"first_index": 0, "index_count": 3, "material": 0, "bounds": (0,) * 6}],
            "MATL": [{"name": "none", "base_color": (1, 1, 1, 1), "emissive": (0, 0, 0), "roughness": 1,
                      "metallic": 0, "normal_scale": 1, "textures": (bmap.NO_TEXTURE,) * 4}],
            "TEXR": [], "PROB": [],
            "ENVI": [{"sun_direction": (0, 0, 1), "sun_angular_radius": 0.0047, "sun_radiance": (1, 1, 1),
                      "exposure": 1, "fog_color": (0, 0, 0), "fog_density": 0, "fog_height": 0,
                      "fog_falloff": 0, "water_height": -1e9, "lightmap_texture": bmap.NO_TEXTURE,
                      "sky_texture": bmap.NO_TEXTURE}],
        })
        (folder / "route.txt").write_text("".join("{:.2f} {:.2f} {:.2f} {:.0f}\n".format(*p) for p in self.route))


def mixed():
    """Every kind of obstacle once: gaps, a turn on blocks, a surf ramp."""
    m = Map("mixed", "bhop")
    m.platform(512, kind="start")
    for _ in range(3):
        m.hop(100)
    for _ in range(4):
        m.hop(120, turn=22)
    m.platform(384, kind="checkpoint")
    m.go(120, up=-160)
    m.ramp(1400, side=1, sink=60)
    m.go(200, up=-160)
    m.platform(600, width=900, kind="finish")
    return m


def wide_gap():
    """The second gap is 700 wide, which nobody can jump at that speed."""
    m = Map("wide_gap", "bhop")
    m.platform(512, kind="start")
    m.hop(100)
    m.hop(700)
    m.hop(100)
    m.platform(512, kind="finish")
    return m


def high_step():
    """The block after the first is 90 higher. A jump rises 57, and ducking adds 8.5."""
    m = Map("high_step", "bhop")
    m.platform(512, kind="start")
    m.hop(100)
    m.hop(60, up=90)
    m.platform(512, kind="finish")
    return m


def detour(name="detour", above=0.0):
    """The checkpoint is off the straight way to the finish. bhop::Run lets a player skip it."""
    m = Map(name, "bhop")
    m.platform(512, kind="start")
    m.plaza(1600, aside=500, above=above)
    m.hop(100)
    m.platform(512, kind="finish")
    return m


def high_checkpoint():
    """The same with a checkpoint that hangs too high to touch."""
    return detour("high_checkpoint", above=300)


def long_bhop():
    """About a minute: widening gaps, turns, steps up and down, a spiral, a fast last stretch."""
    m = Map("long_bhop", "bhop")
    m.platform(700, kind="start")
    for i in range(10):
        m.hop(90 + 8 * i, side=(0, 40, 0, -40)[i % 4])
    m.platform(384, kind="checkpoint")
    for i in range(12):  # an S around two columns
        m.hop(130, turn=24 if i < 6 else -24)
    m.platform(384, kind="checkpoint")
    for i in range(12):
        m.hop(130, up=(32, 0, -32, 24)[i % 4], side=(30, -30)[i % 2])
    m.platform(384, kind="checkpoint")
    for i in range(24):  # up around a light well
        m.hop(110, turn=30, up=20, size=112)
    m.platform(384, kind="checkpoint")
    for i in range(16):
        m.hop(150, turn=(-14, 10)[i % 2], up=-24, size=128)
    m.platform(384, kind="checkpoint")
    for i in range(20):
        m.hop(190 + 8 * i, size=192, side=(0, 60, 0, -60)[i % 4])
    m.platform(384, kind="checkpoint")
    for i in range(12):
        m.hop(240, turn=(12, -8)[i % 2], size=224)
    m.platform(700, width=700, kind="finish")
    return m


def long_surf():
    """About a minute: straight ramps, side switches, long curves, a drop and a downward spiral."""
    m = Map("long_surf", "surf", fall=1500)
    m.platform(512, kind="start")
    m.go(150, up=-200)
    m.ramp(2400, side=1, sink=200)
    for side in (-1, 1, -1):
        m.go(260, up=-110)
        m.ramp(1800, side=side, sink=100)
    m.go(300, up=-180)
    m.platform(700, width=900, kind="checkpoint")
    m.go(150, up=-200)
    m.ramp(3600, side=-1, turn=100, sink=250)
    m.go(280, up=-80)
    m.ramp(3600, side=1, turn=-110, sink=200)
    m.go(350, up=-300)
    m.platform(800, width=1000, kind="checkpoint")
    m.go(180, up=-400)
    m.ramp(2000, side=1, sink=100, height=512)
    m.go(300, up=-150)
    m.ramp(16000, side=-1, turn=560, sink=1800)
    m.go(300, up=-150)
    m.ramp(2500, side=1, sink=100)
    m.go(400, up=-250)
    m.platform(1200, width=1200, kind="finish")
    return m


MAPS = {f.__name__: f for f in (mixed, detour, wide_gap, high_step, high_checkpoint, long_bhop, long_surf)}

if __name__ == "__main__":
    root = pathlib.Path(sys.argv[1])
    for map_name in sys.argv[2:] or MAPS:
        MAPS[map_name]().finish(root / map_name)
