"""Authoring API for map scripts. See README.md. Units are Source units, Z up, angles in degrees.

    from mapkit import Map
    m = Map("gym", title="Gym", preset="bhop")
    m.box((-256, -256, -16), (256, 256, 0), "concrete_floor")
"""

import contextlib
import math
import random
import sys
from dataclasses import dataclass, field, replace

from geom import (add, box_faces, bounds, cross, dot, frame, hull_faces, length, lerp, mul,
                   newell, plane_of, split, sub, unit)
from library import LIBRARY

BEVEL = 0.65  # rounded edges leave at most 0.5 unit between the visible and the solid corner


class MapError(Exception):
    pass


def facets(radius):
    """Sides of a circle that looks round from close by: at most 0.1 unit off, 24 to 128."""
    return min(128, max(24, math.ceil(math.pi / math.acos(1 - min(0.1 / radius, 1)))))


def rgb(color):
    """'#rrggbb' (sRGB) or a linear (r, g, b)."""
    if not isinstance(color, str):
        return tuple(float(c) for c in color)
    value = [int(color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in value)


@dataclass
class Material:
    name: str
    texture: str | None = None      # library entry
    color: tuple = (1.0, 1.0, 1.0)  # multiplies the texture
    alpha: float = 1.0
    emissive: tuple = (0.0, 0.0, 0.0)
    roughness: float = 1.0
    metallic: float = 1.0
    normal: float = 1.0
    tile: float = 256.0             # units covered by one repeat of the texture
    surface: str = "stone"
    kind: str = "opaque"            # opaque, glass, water
    variation: float = 0.0
    haze: tuple = (0.0, 0.0, 0.0)  # light of the air in front of it, added in the game, not in the bake


@dataclass
class Face:
    points: list
    material: str
    lm: float                 # units per lightmap texel, 0 for faces deep inside cracks: black
    group: object = None      # faces of one group are one smooth surface and one lightmap chart
    uvs: list | None = None   # per point, in units, u right and v up. None: projected
    normals: list | None = None
    tangents: list | None = None
    turn: bool = False        # projected faces: rotate the texture by 90 degrees
    origin: tuple = (0.0, 0.0, 0.0)  # projected faces: point where u = v = 0
    along: tuple | None = None       # projected level faces: direction of u, by default +x
    hidden: bool = False      # lies flush against the next piece of the same shape
    rough: bool = False       # a tapered quad stays one quad, slightly shearing its texture


@dataclass
class Solid:
    kind: str                 # solid, clip, detail
    faces: list               # visible polygons
    planes: list              # of the exact convex solid, empty for open detail meshes
    corners: list             # vertices of the exact solid
    surface: str
    bevel: float
    source: str
    see_through: bool = False


@dataclass
class Volume:
    kind: str
    planes: list
    stage: int
    param: tuple
    corners: list
    source: str


@dataclass
class Lamp:
    position: tuple
    color: tuple              # irradiance / pi on a surface facing it from 100 units away
    radius: float
    direction: tuple | None = None
    cone: float = 360.0


@dataclass
class Camera:
    name: str
    eye: tuple
    yaw: float
    pitch: float = 0.0
    fov: float = 74.0         # vertical, as in the game's View


@dataclass
class Sky:
    name: str
    sun_azimuth: float | None = None
    sun_strength: float = 1.0
    sky_strength: float = 1.0
    sun_color: tuple | None = None


@dataclass
class Fog:
    density: float = 6e-6
    height: float = 0.0
    falloff: float = 4e-4
    color: tuple | None = None  # None: the sky's colour at the horizon


@dataclass
class Water:
    z: float
    lo: tuple
    hi: tuple
    material: str


@dataclass
class Map:
    name: str
    title: str
    preset: str = "bhop"
    lightmap: float = 8.0
    exposure: float = 0.6
    solids: list = field(default_factory=list)
    volumes: list = field(default_factory=list)
    spawns: dict = field(default_factory=dict)
    route_points: list = field(default_factory=list)
    probes: list = field(default_factory=list)
    lamps: list = field(default_factory=list)
    cameras: list = field(default_factory=list)
    materials: dict = field(default_factory=dict)
    sky_settings: Sky = field(default_factory=lambda: Sky("cumulus"))
    fog_settings: Fog = field(default_factory=Fog)
    water_settings: Water | None = None
    grounds: list = field(default_factory=list)  # per terrain: its faces
    _moves: list = field(default_factory=list)
    _groups: int = 0

    # ---- Placement ----

    @contextlib.contextmanager
    def at(self, offset=(0, 0, 0), yaw=0.0):
        """Everything added inside is rotated around Z by yaw, then moved by offset. Nests."""
        self._moves.append((offset, math.radians(yaw)))
        try:
            yield
        finally:
            self._moves.pop()

    def _turned(self, v):
        for _, angle in reversed(self._moves):
            c, s = math.cos(angle), math.sin(angle)
            c, s = (round(c), round(s)) if abs(c * s) < 1e-9 else (c, s)
            v = (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])
        return v

    def _placed(self, p):
        for offset, angle in reversed(self._moves):
            c, s = math.cos(angle), math.sin(angle)
            c, s = (round(c), round(s)) if abs(c * s) < 1e-9 else (c, s)
            p = (p[0] * c - p[1] * s + offset[0], p[0] * s + p[1] * c + offset[1], p[2] + offset[2])
        return p

    def _yaw(self, yaw):
        return yaw + sum(math.degrees(angle) for _, angle in self._moves)

    def _where(self):
        frame_ = sys._getframe(1)
        while frame_.f_globals.get("__name__") == __name__:
            frame_ = frame_.f_back
        return f"{frame_.f_code.co_filename.split('/maps/')[-1]}:{frame_.f_lineno}"

    # ---- Materials ----

    def material(self, name, texture, color=(1, 1, 1), roughness=1.0, normal=1.0, scale=1.0,
                 variation=None, surface=None):
        """A variant of a library texture. `scale` enlarges it. `variation` gives each solid one of
        three slightly different brightnesses, 0.03 is subtle. Concrete does so by default."""
        if texture not in LIBRARY:
            raise MapError(f"{self._where()}: no texture '{texture}'. Have: {', '.join(LIBRARY)}")
        entry = LIBRARY[texture]
        if variation is None:
            variation = 0.035 if texture.startswith("concrete") else 0.0
        self.materials[name] = Material(name, texture, rgb(color), roughness=roughness,
                                        normal=normal, tile=entry.tile * scale, variation=variation,
                                        surface=surface or entry.surface)
        return name

    def glow(self, name, color, strength=8.0):
        """An emissive material. Strength 1 is as bright as a white wall storing 1 in the lightmap,
        3 is a white wall in full sun."""
        self.materials[name] = Material(name, None, (0.02, 0.02, 0.02), roughness=0.6, metallic=0,
                                        emissive=mul(rgb(color), strength), surface="glass")
        return name

    def plain(self, name, color, roughness=0.5, metallic=0.0, surface="stone"):
        """An untextured material."""
        self.materials[name] = Material(name, None, rgb(color), roughness=roughness,
                                        metallic=metallic, surface=surface)
        return name

    def glass(self, name, color=(0.86, 0.95, 0.93), frost=0.02, roughness=0.03):
        """color tints what is seen through a pane. frost is the share of light it scatters like
        paint: 0.02 is clear, 0.4 is frosted (raise roughness to 0.4 too)."""
        self.materials[name] = Material(name, None, rgb(color), alpha=frost, roughness=roughness,
                                        metallic=0, surface="glass", kind="glass")
        return name

    def _material(self, name):
        if name not in self.materials:
            if name in LIBRARY:
                self.material(name, name)
            elif name == "glass":
                self.glass("glass")
            else:
                raise MapError(f"{self._where()}: no material '{name}'. Library: "
                               f"{', '.join(LIBRARY)}")
        return self.materials[name]

    # ---- Solids ----

    def _add(self, faces, planes, corners, kind="solid", surface=None, bevel=BEVEL):
        faces = [replace(f, points=[self._placed(p) for p in f.points],
                         origin=self._placed(f.origin), along=f.along and self._turned(f.along),
                         normals=f.normals and [self._turned(n) for n in f.normals],
                         tangents=f.tangents and [self._turned(t) for t in f.tangents])
                 for f in faces]
        corners = [self._placed(p) for p in corners]
        placed = []
        for normal, distance in planes:
            on_plane = self._placed(mul(normal, distance))
            normal = self._turned(normal)
            placed.append((normal, dot(normal, on_plane)))
        main = self._material(faces[0].material) if faces else None
        seen = kind != "clip" and any(self._material(f.material).kind != "opaque" for f in faces)
        self.solids.append(Solid(kind, faces if kind != "clip" else [], placed, corners,
                                 surface or (main.surface if main else "stone"),
                                 0.0 if seen else bevel, self._where(), see_through=seen))

    def _pick(self, index, material):
        """Chooses the brightness variant for solid number `index`."""
        chosen = self._material(material)
        step = (index * 7 + index // 3) % 3
        if not chosen.variation or not step:
            return material
        name = f"{material}~{step}"
        if name not in self.materials:
            factor = 1 + chosen.variation * (1 if step == 1 else -1)
            self.materials[name] = replace(chosen, name=name, variation=0.0,
                                           color=mul(chosen.color, factor))
        return name

    def _convex(self, polygons, material, faces=None, lm=None, align="world", turn=(), surface=None,
                bevel=BEVEL, kind="solid"):
        """polygons: {face name: polygon}"""
        faces = faces or {}
        unknown = set(faces) - set(polygons) - {"side"}
        if unknown:
            raise MapError(f"{self._where()}: no face {sorted(unknown)}. Have: {sorted(polygons)}")
        corners = [p for polygon in polygons.values() for p in polygon]
        planes = [plane_of(p) for p in polygons.values()]
        if kind == "clip":
            self._add([], planes, corners, kind,
                      surface or (material and self._material(material).surface))
            return
        lo, _ = bounds(corners)
        built = []
        for name, polygon in polygons.items():
            is_side = name not in ("top", "bottom")
            chosen = faces.get(name) or (faces.get("side") if is_side else None) or material
            built.append(Face(polygon, self._pick(len(self.solids), chosen), lm or self.lightmap,
                              turn=turn is True or name in turn or (is_side and "side" in turn),
                              origin=lo if align == "local" else
                              (0.0, 0.0, 0.0) if align == "world" else align,
                              along=None if isinstance(align, str) else (1.0, 0.0, 0.0)))
        if align == "world":
            zero = self._zero()
            built = [replace(f, origin=zero) for f in built]
        self._add(built, planes, corners, kind, surface, bevel)

    def _zero(self):
        """The local point that lands on the world origin, so projected textures line up."""
        return _unplaced((0.0, 0.0, 0.0), self._moves)

    def box(self, lo, hi, material, **options):
        """Options shared by every convex solid:
        faces={"top": "terrazzo", "side": ...}: other materials. Box faces are top, bottom, +x, -x,
        +y, -y, and side for all four walls. lm: units per lightmap texel. align="local": start the
        texture at the solid's corner instead of the world grid. align=(x, y, z): start it at that point
        and let it follow the turns of `at` on level faces too, for paving in one piece. turn=True or ("top", ...): rotate
        the texture 90 degrees. surface: stone, metal, glass or wood sounds. bevel: 0 for sharp."""
        lo, hi = tuple(map(min, lo, hi)), tuple(map(max, lo, hi))
        if min(sub(hi, lo)) <= 0:
            raise MapError(f"{self._where()}: box has no volume: {lo} {hi}")
        self._convex(box_faces(lo, hi), material, **options)

    def wall(self, lo, hi, material, base=10.0, cap=0.0, courses=(), bay=0.0, gap=1.5, recess=2.0,
             accent="basalt", sides=None, faces=None, lm=None, surface=None):
        """A box dressed as architecture. The visible skin has a recessed plinth `base` high, shadow
        gaps at the heights `courses` above its foot and at multiples of `bay` along it, and a
        coping `cap` high that sits on top and reaches 4 units out. accent is the material seen in
        the recesses. sides: the dressed faces, by default the two long ones. Every panel gets its
        own tone if the material has a variation. The collision is the plain box, plus the coping."""
        faces, lm = faces or {}, lm or self.lightmap
        if sides is None:
            sides = ("-y", "+y") if hi[0] - lo[0] >= hi[1] - lo[1] else ("-x", "+x")
        skin = {f: faces.get(f) or faces.get("side") or material for f in ("-x", "+x", "-y", "+y")}
        self.box(lo, hi, material, kind="clip", surface=surface)
        a, b = list(lo), list(hi)
        for side in sides:
            k, near = "xy".index(side[1]), side[0] == "-"
            a[k], b[k] = a[k] + recess * near, b[k] - recess * (not near)
        inner = {f: accent if f in sides else skin[f] for f in skin}
        self.box(a, b, material, kind="detail", bevel=0,
                 faces={**inner, "top": faces.get("top", material)}, lm=lm)
        core = self.solids[-1]  # the recesses are too narrow to need a dense lightmap
        core.faces = [replace(f, lm=lm * 4) if f.material.split("~")[0] == accent else f
                      for f in core.faces]
        cuts = [lo[2] + base] + [z for c in sorted(courses) for z in (lo[2] + c, lo[2] + c + gap)] + \
            [hi[2] - (gap if cap else 0)]
        for side in sides:
            k, near = "xy".index(side[1]), side[0] == "-"
            along = 1 - k
            start, end = (lo[along], hi[along]) if k == 1 else (a[along], b[along])
            joints = [i * bay for i in range(math.ceil((start + 8) / bay), math.floor((end - 8) / bay)
                                             + 1)] if bay else []
            ends = [start] + [q for j in joints for q in (j - gap / 2, j + gap / 2)] + [end]
            for z0, z1 in zip(cuts[::2], cuts[1::2]):
                for q0, q1 in zip(ends[::2], ends[1::2]):
                    p0, p1 = [0.0, 0.0, z0], [0.0, 0.0, z1]
                    p0[along], p1[along] = q0, q1
                    p0[k], p1[k] = (lo[k], a[k]) if near else (b[k], hi[k])
                    self.box(p0, p1, skin[side], kind="detail", lm=lm, bevel=0.4)
        if cap:
            p0, p1 = [lo[0], lo[1], hi[2]], [hi[0], hi[1], hi[2] + cap]
            for side in sides:
                k, near = "xy".index(side[1]), side[0] == "-"
                p0[k], p1[k] = p0[k] - 4 * near, p1[k] + 4 * (not near)
            self.box(p0, p1, faces.get("top", material), lm=lm, surface=surface)

    def wedge(self, lo, hi, material, rise="+x", **options):
        """Right-angled wedge whose slope climbs towards `rise`. Faces: top (slope), bottom, side."""
        (x0, y0, z0), (x1, y1, z1) = lo, hi
        ends = {"+x": [(x1, y0), (x1, y1)], "-x": [(x0, y0), (x0, y1)],
                "+y": [(x0, y1), (x1, y1)], "-y": [(x0, y0), (x1, y0)]}[rise]
        base = [(x, y, z0) for x in (x0, x1) for y in (y0, y1)]
        self.hull(base + [(x, y, z1) for x, y in ends], material, **options)

    def hull(self, points, material, **options):
        """Convex hull of the points. Faces: top (up-facing), bottom (down-facing), side."""
        named = {}
        try:
            polygons = hull_faces(points)
        except ValueError as problem:
            raise MapError(f"{self._where()}: {problem}") from None
        for polygon in polygons:
            z = unit(newell(polygon))[2]
            name = "top" if z > 0.05 else "bottom" if z < -0.05 else "wall"
            named[f"{name}{len(named)}"] = polygon
        faces = options.pop("faces", None) or {}
        turn = options.pop("turn", ())
        expand = {}
        for key in named:
            kind = key.rstrip("0123456789")
            chosen = faces.get("side") if kind == "wall" else faces.get(kind)
            if chosen:
                expand[key] = chosen
        turned = turn is True or tuple(k for k in named if k.rstrip("0123456789").replace(
            "wall", "side") in turn)
        self._convex(named, material, faces=expand, turn=turned, **options)

    def prism(self, outline, z0, z1, material, **options):
        """Vertical extrusion of a convex outline [(x, y), ...]."""
        self.hull([(x, y, z) for x, y in outline for z in (z0, z1)], material, **options)

    def column(self, base, radius, height, material, sides=None, lm=None, cap=None, surface=None,
               bevel=BEVEL, kind="solid", taper=1.0):
        """Round column standing on `base`. The collision has the same sides as the visible mesh."""
        sides = sides or facets(radius)
        ring = [(math.cos(2 * math.pi * i / sides), math.sin(2 * math.pi * i / sides))
                for i in range(sides + 1)]
        low = [add(base, (x * radius, y * radius, 0)) for x, y in ring]
        high = [add(base, (x * radius * taper, y * radius * taper, height)) for x, y in ring]
        self._groups += 1
        lm = lm or self.lightmap
        slope = radius * (1 - taper) / height
        normals = [unit((x, y, slope)) for x, y in ring]
        tangents = [(-y, x, 0.0) for x, y in ring]
        around = [2 * math.pi * radius * i / sides for i in range(sides + 1)]
        faces = []
        for i in range(sides):
            j = i + 1
            faces.append(Face([low[i], low[j], high[j], high[i]], material, lm, self._groups,
                              [(around[i], 0), (around[j], 0), (around[j], height),
                               (around[i], height)], [normals[k] for k in (i, j, j, i)],
                              [tangents[k] for k in (i, j, j, i)]))
        planes = [plane_of(f.points) for f in faces]
        for polygon in (high[:-1], low[:-1][::-1]):
            faces.append(Face(polygon, cap or material, lm, origin=self._zero()))
            planes.append(plane_of(polygon))
        self._add(faces, planes, low[:-1] + high[:-1], kind, surface, bevel)

    # ---- Swept shapes ----

    def sweep(self, path, profile, material, materials=None, lm=None, surface=None, bevel=BEVEL,
              kind="solid", caps=None, ends=None):
        """Sweeps a convex cross-section along a path of points, one flush convex solid per step.

        profile: [(side, up), ...], counter-clockwise for a viewer looking along the path, side
        positive to the right. Or a function of the fraction 0..1 along the path that returns one,
        always with the same number of points. materials: {edge number: material}, edge i runs from
        profile point i to i + 1. Sections stay upright, so slopes keep their angle in curves.
        ends: headings (first, last) that the two end faces are square to, in degrees, so that pieces
        of one curve can meet flush. By default they are square to the path."""
        path = _clean(path)
        cuts = {i: (math.cos(math.radians(yaw)), math.sin(math.radians(yaw)), 0.0)
                for i, yaw in zip((0, len(path) - 1), ends or ())}
        lm = lm or self.lightmap
        along = [0.0]
        for a, b in zip(path, path[1:]):
            along.append(along[-1] + length(sub(b, a)))
        sections, rights = [], []
        for i, p in enumerate(path):
            flat = profile(along[i] / along[-1]) if callable(profile) else profile
            before = _level(sub(p, path[i - 1])) if i else None
            after = _level(sub(path[i + 1], p)) if i + 1 < len(path) else None
            heading = cuts.get(i) or unit(add(before or after, after or before))
            right = cross(heading, (0.0, 0.0, 1.0))
            stretch = 1 / dot(heading, before or after)
            sections.append([add(add(p, mul(right, s * stretch)), (0, 0, up)) for s, up in flat])
            rights.append(flat)
        count = len(sections[0])
        first_group = self._groups + 1
        self._groups += count
        tangents = [cuts.get(i) or unit(sub(path[min(i + 1, len(path) - 1)], path[max(i - 1, 0)]))
                    for i in range(len(path))]
        lift = [_edge_offsets(flat) for flat in rights]
        for i in range(len(path) - 1):
            near, far = sections[i], sections[i + 1]
            planes = [plane_of(near), plane_of(far[::-1])]
            faces = [Face(polygon, caps or material, lm, origin=self._zero(), hidden=inner)
                     for polygon, inner in ((list(near), i > 0),
                                            (far[::-1], i < len(path) - 2))]
            for e in range(count):
                f = (e + 1) % count
                quad = [near[e], far[e], far[f], near[f]]
                planes += _quad_planes(quad)
                faces.append(self._swept_face(quad, i, e, f, along, tangents, sections, lift,
                                              (materials or {}).get(e, material), lm,
                                              first_group + e))
            self._add(faces, planes, near + far, kind, surface, bevel)

    def _swept_face(self, quad, i, e, f, along, tangents, sections, lift, material, lm, group):
        """The surface between sections i and i + 1 at profile edge e. v points up the slope."""
        rise = sub(sections[i][f], sections[i][e])
        sign = 1 if rise[2] > 1e-6 or (abs(rise[2]) <= 1e-6 and rise[0] + rise[1] > 0) else -1
        uvs, normals, across = [], [], []
        for s, k in ((i, 0), (i + 1, 0), (i + 1, 1), (i, 1)):
            edge = unit(sub(sections[s][f], sections[s][e]))
            normal = unit(cross(tangents[s], edge))
            uvs.append((sign * along[s], sign * lift[s][e + k]))
            normals.append(normal)
            across.append(mul(cross(edge, normal), sign))
        return Face(quad, material, lm, group, uvs, normals, across)

    def surf_ramp(self, path, material, angle=52.0, height=256.0, side="both", under=None,
                  crest=0.0, **options):
        """A surf ramp. The path is the centre of its top edge. `angle` is the slope from the
        horizontal (45.6 or less can be stood on). side: both, left or right of travel. `under` is
        the material of the hidden sides, crest the width of a flat top."""
        if angle <= 45.6:
            raise MapError(f"{self._where()}: a {angle} degree ramp can be stood on")
        run, c = height / math.tan(math.radians(angle)), crest / 2
        profile = {"both": [(c, 0), (-c, 0), (-c - run, -height), (c + run, -height)],
                   "right": [(c, 0), (-c, 0), (-c, -height), (c + run, -height)],
                   "left": [(c, 0), (-c, 0), (-c - run, -height), (c, -height)]}[side]
        surf = {"both": {1, 3}, "right": {3}, "left": {1}}[side]
        if not crest:
            profile, surf = profile[1:], {e - 1 for e in surf}
        plain = under or material
        materials = {e: material if e in surf else plain for e in range(len(profile))}
        self.sweep(path, profile, material, materials=materials, caps=plain, **options)

    # ---- Ready-made pieces ----

    def bhop_block(self, top, size=(96, 96), depth=12, material="terrazzo", side=None, glow=None,
                   foot=None, foot_material="basalt", **options):
        """A hop block. `top` is the centre of its upper face. foot: height down to which a pier,
        set back by an eighth of the width, carries the slab. glow: an emissive material for a thin
        band around the slab, or around the top of the pier if there is one."""
        x, y, z = top
        sx, sy = size[0] / 2, size[1] / 2
        faces = {"side": side, "bottom": side} if side else None
        self.box((x - sx, y - sy, z - depth), (x + sx, y + sy, z), material, faces=faces, **options)
        level = z - depth * 0.35
        if foot is not None:
            sx, sy, level = sx * 0.75, sy * 0.75, z - depth - 4
            self.box((x - sx, y - sy, foot), (x + sx, y + sy, z - depth), foot_material)
        if glow:
            for a, b, out in (((-sx, -sy), (sx, -sy), (0, -1, 0)), ((sx, -sy), (sx, sy), (1, 0, 0)),
                              ((sx, sy), (-sx, sy), (0, 1, 0)), ((-sx, sy), (-sx, -sy), (-1, 0, 0))):
                self.strip((x + a[0], y + a[1], level), (x + b[0], y + b[1], level), glow,
                           width=2 if foot is None else 3, facing=out)

    def stairs(self, lo, hi, material, steps, rise="+x", smooth=True, **options):
        """Solid stairs filling the box, climbing towards `rise`. smooth adds a clip ramp so that
        movement over them is even."""
        axis, forward = "xy".index(rise[1]), rise[0] == "+"
        run = (hi[axis] - lo[axis]) / steps
        for i in range(steps):
            a, b = list(lo), list(hi)
            start = i if forward else steps - 1 - i
            a[axis], b[axis] = lo[axis] + run * start, lo[axis] + run * (start + 1)
            b[2] = lo[2] + (hi[2] - lo[2]) * (i + 1) / steps
            self.box(tuple(a), tuple(b), material, **options)
        if smooth:
            a, b = list(lo), list(hi)
            a[axis], b[axis] = (lo[axis] - run, hi[axis] - run) if forward else \
                (lo[axis] + run, hi[axis] + run)
            self.wedge(tuple(a), tuple(b), None, rise=rise, kind="clip")

    def arched_wall(self, start, end, thickness, height, opening, spring, material, segments=None,
                    intrados=None, trim=0.0, foot=0.0, cap=0.0, accent=None, **options):
        """A wall from `start` to `end` (bottom centre points) with a round-arched opening of width
        `opening` in the middle. `spring` is the height where the arch begins. trim: width of a band
        around the opening. foot: height of a block around each pier's base. Both stand out by 1.5
        units without collision. cap: height of a coping that reaches 4 units out. accent is the
        material of all three."""
        run = sub(end, start)
        width = length(run)
        if opening / 2 + spring >= height or opening >= width:
            raise MapError(f"{self._where()}: the arch does not fit into the wall")
        yaw = math.degrees(math.atan2(run[1], run[0]))
        r, half, t = opening / 2, width / 2, thickness / 2
        segments = segments or max(32, facets(r) // 2)
        material, accent = self._pick(len(self.solids), material), accent or material
        self._groups += 1
        group, lm = self._groups, options.pop("lm", None) or self.lightmap
        bevel, surface = options.pop("bevel", BEVEL), options.pop("surface", None)
        if options:
            raise MapError(f"{self._where()}: unknown options {sorted(options)}")
        with self.at(lerp(start, end, 0.5), yaw):
            zero = self._zero()
            for x0, x1 in ((-half, -r), (r, half)):
                self.box((x0, -t, 0), (x1, t, height), material, lm=lm, bevel=bevel,
                         surface=surface)
            for i in range(segments):
                a0, a1 = math.pi * (1 - i / segments), math.pi * (1 - (i + 1) / segments)
                p0 = (r * math.cos(a0), spring + r * math.sin(a0))
                p1 = (r * math.cos(a1), spring + r * math.sin(a1))
                outline = [p0, p1, (p1[0], height), (p0[0], height)]
                front = [(x, -t, z) for x, z in outline]
                back = [(x, t, z) for x, z in outline][::-1]
                under = [(p0[0], t, p0[1]), (p1[0], t, p1[1]), (p1[0], -t, p1[1]),
                         (p0[0], -t, p0[1])]
                top = [(p0[0], -t, height), (p1[0], -t, height), (p1[0], t, height),
                       (p0[0], t, height)]
                n0, n1 = (-math.cos(a0), 0.0, -math.sin(a0)), (-math.cos(a1), 0.0, -math.sin(a1))
                along = (0.0, -1.0, 0.0)
                u = [r * math.pi * i / segments, r * math.pi * (i + 1) / segments]
                t0, t1 = cross(along, n0), cross(along, n1)
                sign = 1 if t0[0] * (p1[0] - p0[0]) + t0[2] * (p1[1] - p0[1]) > 0 else -1
                curve = Face(under, intrados or material, lm, group,
                             [(sign * u[0], -t), (sign * u[1], -t), (sign * u[1], t),
                              (sign * u[0], t)], [n0, n1, n1, n0], [t0, t1, t1, t0])
                flat = [Face(p, material, lm, origin=zero) for p in (front, back, top)]
                flat += [Face(p, material, lm, origin=zero, hidden=True) for p in (
                    [front[0], front[3], back[0], back[3]], [front[1], back[2], back[1], front[2]])]
                faces = [curve] + flat
                self._add(faces, [plane_of(f.points) for f in faces], front + back, "solid",
                          surface, bevel)
            if foot:
                for x0, x1, inner in ((-half, 1.5 - r, -r), (r - 1.5, half, r - 1.5)):
                    for y0, y1 in ((-t - 1.5, -t), (t, t + 1.5)):
                        self.detail_box((x0, y0, 0), (x1, y1, foot), accent, lm=lm)
                    self.detail_box((inner, -t, 0), (inner + 1.5, t, foot), accent, lm=lm)
            if trim:
                self._arch_trim(r, t, foot, spring, trim, segments, accent, lm)
            if cap:
                self.box((-half, -t - 4, height), (half, t + 4, height + cap), accent, lm=lm,
                         surface=surface)

    def _arch_trim(self, r, t, foot, spring, width, segments, material, lm):
        """Bands on both faces of an arched wall, unrolled so that texture and light follow them."""
        material, edge = self._pick(len(self.solids), material), r + width
        for y0, y1 in ((-t - 1.5, -t), (t, t + 1.5)):
            for x0, x1 in ((-edge, -r), (r, edge)):
                self.detail_box((x0, y0, foot), (x1, y1, spring), material, lm=lm, bevel=0.4)
            first = self._groups + 1
            self._groups += 3
            front = -1 if y0 < 0 else 1
            for i in range(segments):
                angles = [math.pi * k / segments for k in (i, i + 1)]
                faces = []
                for group, normal, ends, tangent in (
                        (0, lambda c, s: (0, front, 0), ((r, y0 if front < 0 else y1),
                                                         (edge, y0 if front < 0 else y1)), front),
                        (1, lambda c, s: (-c, 0, -s), ((r, y0), (r, y1)), 1),
                        (2, lambda c, s: (c, 0, s), ((edge, y0), (edge, y1)), 1)):
                    corners = []
                    for angle, (radius, y) in ((angles[0], ends[0]), (angles[0], ends[1]),
                                               (angles[1], ends[1]), (angles[1], ends[0])):
                        c, s = math.cos(angle), math.sin(angle)
                        across = radius if group == 0 else y if group == 1 else -y
                        corners.append(((radius * c, y, spring + radius * s),
                                        (tangent * angle * ends[0][0], across), normal(c, s),
                                        (-s * tangent, 0, c * tangent)))
                    if dot(newell([q[0] for q in corners]), corners[0][2]) < 0:
                        corners.reverse()
                    faces.append(Face(*[[q[0] for q in corners], material, lm, first + group],
                                      *[[q[k] for q in corners] for k in (1, 2, 3)], rough=True))
                ring = [(radius * math.cos(a), spring + radius * math.sin(a))
                        for a, radius in ((angles[0], r), (angles[0], edge), (angles[1], edge),
                                          (angles[1], r))]
                near, far = [[(x, y, z) for x, z in ring] for y in (y0, y1)]
                back = far[::-1] if front < 0 else near
                sides = [[near[1], near[0], far[0], far[1]], [near[3], near[2], far[2], far[3]]]
                faces += [Face(p, material, lm, hidden=True) for p in (back, *sides)]
                self._add(faces, [plane_of(f.points) for f in faces], near + far, "detail", None, 0.4)

    def slab_with_hole(self, lo, hi, center, radius, material, segments=None, inner=None, **options):
        """A horizontal slab with a round opening at `center` (x, y), cut into convex pieces."""
        (x0, y0, z0), (x1, y1, z1) = lo, hi
        cx, cy = center[0], center[1]
        if not (x0 < cx - radius and cx + radius < x1 and y0 < cy - radius and cy + radius < y1):
            raise MapError(f"{self._where()}: the hole reaches the edge of the slab")
        segments = segments or facets(radius)
        material = self._pick(len(self.solids), material)
        self._groups += 1
        group, lm = self._groups, options.pop("lm", None) or self.lightmap
        bevel, surface = options.pop("bevel", BEVEL), options.pop("surface", None)
        if options:
            raise MapError(f"{self._where()}: unknown options {sorted(options)}")

        def rim(angle):
            dx, dy = math.cos(angle), math.sin(angle)
            reach = min(((x1 if dx > 0 else x0) - cx) / dx if abs(dx) > 1e-9 else 1e9,
                        ((y1 if dy > 0 else y0) - cy) / dy if abs(dy) > 1e-9 else 1e9)
            return (cx + dx * reach, cy + dy * reach)
        corners = [math.atan2(y - cy, x - cx) % (2 * math.pi) for x in (x0, x1) for y in (y0, y1)]
        steps = [2 * math.pi * i / segments for i in range(segments)]
        steps = [a for a in steps if all(abs(a - c) > 0.02 for c in corners)] + corners
        steps = sorted(steps)
        zero = self._zero()
        for a, b in zip(steps, steps[1:] + [steps[0] + 2 * math.pi]):
            near = [(cx + radius * math.cos(t), cy + radius * math.sin(t)) for t in (a, b)]
            outline = [near[0], rim(a), rim(b), near[1]]
            normals = [(-math.cos(t), -math.sin(t), 0.0) for t in (b, a, a, b)]
            curve = Face([(*near[1], z0), (*near[0], z0), (*near[0], z1), (*near[1], z1)],
                         inner or material, lm, group,
                         [(-radius * b, z0), (-radius * a, z0), (-radius * a, z1),
                          (-radius * b, z1)], normals,
                         [(-n[1], n[0], 0.0) for n in normals])
            low, high = [(*p, z0) for p in outline], [(*p, z1) for p in outline]
            flat = [Face(high, material, lm, origin=zero), Face(low[::-1], material, lm, origin=zero)]
            for i in range(3):
                flat.append(Face([low[i], low[i + 1], high[i + 1], high[i]], material, lm,
                                 origin=zero, hidden=i != 1))
            self._add([curve] + flat, [plane_of(f.points) for f in [curve] + flat], low + high,
                      "solid", surface, bevel)

    def balustrade(self, path, height=42.0, glass="glass", rail="brass", shoe="aluminium",
                   panel=96.0):
        """Glass panels in a metal shoe with a round rail on top, along a level or sloping path at
        floor height. The glass is solid."""
        path = _clean(path)
        for a, b in zip(path, path[1:]):
            along = unit(sub(b, a))
            side = unit(cross(along, (0.0, 0.0, 1.0)))
            size = length(sub(b, a))
            count = max(1, round(size / panel))
            for i in range(count):
                p = add(a, mul(along, size * i / count + 0.5))
                q = add(a, mul(along, size * (i + 1) / count - 0.5))
                self.hull([add(add(r, mul(side, s)), (0, 0, z)) for r in (p, q) for s in (-0.6, 0.6)
                           for z in (3.0, height - 1.5)], glass)
        self.sweep(path, [(-1.75, 0), (1.75, 0), (1.75, 4), (-1.75, 4)], shoe)
        self.tube([add(p, (0, 0, height)) for p in path], 1.7, rail, sides=16)

    # ---- Visible only ----

    def detail_box(self, lo, hi, material, **options):
        """A visible box without collision."""
        self.box(lo, hi, material, kind="detail", **options)

    def detail_sweep(self, path, profile, material, **options):
        self.sweep(path, profile, material, kind="detail", **options)

    def tube(self, path, radius, material, sides=10, lm=None):
        """A round bar along a path of points, without collision. For rails and cables."""
        path = _clean(path)
        lm = lm or self.lightmap
        heads = [unit(sub(path[min(i + 1, len(path) - 1)], path[max(i - 1, 0)]))
                 for i in range(len(path))]
        side = frame(heads[0])[0]
        rings = []
        for p, d in zip(path, heads):
            side = unit(sub(side, mul(d, dot(side, d))))
            up = cross(d, side)
            rings.append([add(mul(side, math.cos(2 * math.pi * k / sides)),
                              mul(up, math.sin(2 * math.pi * k / sides))) for k in range(sides + 1)])
        self._groups += 1
        faces, along = [], 0.0
        for i in range(len(path) - 1):
            step = length(sub(path[i + 1], path[i]))
            for k in range(sides):
                quad, uvs, normals, tangents = [], [], [], []
                for s, r in ((i, k), (i, k + 1), (i + 1, k + 1), (i + 1, k)):
                    n = rings[s][r]
                    quad.append(add(path[s], mul(n, radius)))
                    uvs.append((2 * math.pi * radius * r / sides, along + step * (s - i)))
                    normals.append(n)
                    tangents.append(cross(heads[s], n))
                faces.append(Face(quad, material, lm, self._groups, uvs, normals, tangents))
            along += step
        for i, ring, flip in ((0, rings[0], True), (-1, rings[-1], False)):
            cap = [add(path[i], mul(n, radius)) for n in ring[:-1]]
            faces.append(Face(cap[::-1] if flip else cap, material, lm, origin=self._zero()))
        self._add(faces, [], [p for f in faces for p in f.points], "detail", None, 0.0)

    def mesh(self, vertices, polygons, material, smooth=0.0, lm=None):
        """Any visible mesh without collision. Polygons are index lists, counter-clockwise from
        outside, flat and convex. smooth: blend normals across edges flatter than this angle."""
        lm = lm or self.lightmap
        flat = [unit(newell([vertices[i] for i in polygon])) for polygon in polygons]
        around = {}
        for polygon, n in zip(polygons, flat):
            for i in polygon:
                around.setdefault(i, []).append(n)
        limit = math.cos(math.radians(smooth))
        faces, zero = [], self._zero()
        self._groups += 1
        for polygon, n in zip(polygons, flat):
            normals = [unit(tuple(map(sum, zip(*[m for m in around[i] if dot(m, n) >= limit]))))
                       for i in polygon] if smooth else None
            axis = max(range(3), key=lambda k: abs(n[k]))
            sign = 1 if n[axis] > 0 else -1
            u, v = frame(tuple(float(sign) if k == axis else 0.0 for k in range(3)))
            points = [vertices[i] for i in polygon]
            faces.append(Face(points, material, lm, (self._groups, axis, sign),
                              [(dot(sub(p, zero), u), dot(sub(p, zero), v)) for p in points],
                              normals or [n] * len(points), [u] * len(points)))
        self._add(faces, [], list(vertices), "detail", None, 0.0)

    def terrain(self, xs, ys, height, material, lm=None, tile=16):
        """Smooth ground without collision, as a grid of heights: hills, dunes, a sea of clouds. xs, ys:
        grid lines in ascending order, closer together where more detail is wanted. height: a function
        (x, y) -> z, or -> (x, y, z) for ground that leans over. `tile` lines each way become one solid.
        lm may be a function (x, y) -> units per texel."""
        lm, zero = lm or self.lightmap, self._zero()
        def spot(x, y):
            z = height(x, y)
            return z if isinstance(z, tuple) else (x, y, z)
        spots = {(i, j): spot(x, y) for i, x in enumerate(xs) for j, y in enumerate(ys)}
        normals = {}
        for (i, j), p in spots.items():
            west, east = spots.get((i - 1, j), p), spots.get((i + 1, j), p)
            south, north = spots.get((i, j - 1), p), spots.get((i, j + 1), p)
            normals[i, j] = unit(cross(sub(east, west), sub(north, south)))
        self._groups += 1
        first = len(self.solids)
        for i0 in range(0, len(xs) - 1, tile):
            for j0 in range(0, len(ys) - 1, tile):
                faces = []
                texel = lm(xs[i0], ys[j0]) if callable(lm) else lm
                for i in range(i0, min(i0 + tile, len(xs) - 1)):
                    for j in range(j0, min(j0 + tile, len(ys) - 1)):
                        cell = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                        halves = [cell[:3], [cell[0], *cell[2:]]]
                        a, b = (plane_of([spots[k] for k in half])[0] for half in halves)
                        for keys in [cell] if dot(a, b) > 0.8 else halves:  # a fold cannot be cut as one
                            faces.append(Face([spots[k] for k in keys], material, texel, self._groups,
                                              [(xs[a] - zero[0], ys[b] - zero[1]) for a, b in keys],
                                              [normals[k] for k in keys], [(1.0, 0.0, 0.0)] * len(keys), rough=True))
                self._add(faces, [], [p for q in faces for p in q.points], "detail", None, 0.0)
        self.grounds.append([f for s in self.solids[first:] for f in s.faces])

    def loft(self, rings, material, lm=None):
        """A smooth visible skin over cross-sections, for plants, vessels and other round things. rings:
        closed loops of equally many points, counter-clockwise seen from the far end looking back. The
        first and the last one are closed with a flat lid."""
        lm = lm or self.lightmap
        count, last = len(rings[0]), len(rings) - 1
        def normal(i, k):
            around = sub(rings[i][(k + 1) % count], rings[i][k - 1])
            return unit(cross(around, sub(rings[min(i + 1, last)][k], rings[max(i - 1, 0)][k])))
        normals = [[normal(i, k) for k in range(count)] for i in range(last + 1)]
        middles = [mul(tuple(map(sum, zip(*ring))), 1 / count) for ring in rings]
        self._groups += 1
        faces, along, across = [], [0.0], []
        for a, b in zip(middles, middles[1:]):
            along.append(along[-1] + length(sub(b, a)))
        for ring in rings:
            steps = [length(sub(ring[(k + 1) % count], ring[k])) for k in range(count)]
            across.append([sum(steps[:k]) - sum(steps) / 2 for k in range(count + 1)])
        for i in range(last):
            for k in range(count):
                spots = [(i, k), (i, k + 1), (i + 1, k + 1), (i + 1, k)]
                turned = [normals[r][j % count] for r, j in spots]
                faces.append(Face([rings[r][j % count] for r, j in spots], material, lm, self._groups,
                                  [(across[r][j], along[r]) for r, j in spots], turned,
                                  [unit(cross(sub(rings[i + 1][k], rings[i][k]), n)) for n in turned],
                                  rough=True))
        for ring in (rings[0][::-1], rings[-1]):
            faces.append(Face(list(ring), material, lm, origin=self._zero()))
        self._add(faces, [], [p for f in faces for p in f.points], "detail", None, 0.0)

    def sphere(self, center, radius, material, segments=48, lm=None):
        """A smooth sphere without collision."""
        rows = segments // 2
        points = [add(center, (0, 0, -radius))]
        for i in range(1, rows):
            t = math.pi * i / rows
            points += [add(center, (radius * math.sin(t) * math.cos(2 * math.pi * k / segments),
                                    radius * math.sin(t) * math.sin(2 * math.pi * k / segments),
                                    -radius * math.cos(t))) for k in range(segments)]
        points.append(add(center, (0, 0, radius)))
        def ring(i, k):
            return 1 + (i - 1) * segments + k % segments
        polygons = [[0, ring(1, k + 1), ring(1, k)] for k in range(segments)]
        polygons += [[ring(i, k), ring(i, k + 1), ring(i + 1, k + 1), ring(i + 1, k)]
                     for i in range(1, rows - 1) for k in range(segments)]
        polygons += [[ring(rows - 1, k), ring(rows - 1, k + 1), len(points) - 1]
                     for k in range(segments)]
        self.mesh(points, polygons, material, smooth=60, lm=lm)

    def sea_stack(self, center, radius, height, material=None, seed=0, column=None, below=160.0,
                  fine=True, lm=None, clip=True):
        """A cluster of broken basalt columns, for silhouettes in the middle and far distance.

        `center` lies at the waterline or ground, where the rock is worn away and dark. It reaches
        `below` under that. column is the width of one column, by default a fifth of the radius.
        fine=False leaves out chamfers and cracks, for stacks beyond 3,000 units. The mesh has no
        collision of its own, clip adds two simple hulls."""
        material, wet = self._rock(material)
        width, dice = column or radius / 5, random.Random(seed)
        columns = _columns(radius, height, width, seed, dice)
        with self.at(center):
            for number, (at, outline, sides, top) in enumerate(columns):
                self._basalt_column(at, outline, sides, top, width, below, fine, material, wet,
                                    lm or max(self.lightmap, width / 5), dice)
            if clip:
                ring = [(math.cos(math.pi * k / 5), math.sin(math.pi * k / 5)) for k in range(10)]
                for z0, r0, z1, r1 in ((-below, 1.0, 0.45 * height, 0.85),
                                       (0.45 * height, 0.85, 0.95 * height, 0.45)):
                    self.clip_hull([(x * radius * r, y * radius * r, z) for x, y in ring
                                    for z, r in ((z0, r0), (z1, r1))])

    def basalt_cliff(self, path, depth, height, material=None, seed=0, column=120.0, below=160.0,
                     fine=False, lm=None):
        """A cliff of basalt columns along `path` [(x, y), ...], with the land to the left of travel.

        The cliff is `depth` thick and its back is left open, so set something in front of that or
        look at it only from the sea. height(x, y, inland) gives the top of the column there, inland
        being the distance from the path, or None for no column. Tops vary by a few percent around
        it. material, below, fine as in sea_stack. No collision."""
        dry, wet = self._rock(material)
        dice = random.Random(seed)
        for at, outline, sides, top in _cliff_columns([p[:2] for p in path], depth, height, column,
                                                      seed, dice):
            self._basalt_column(at, outline, sides, top, column, below, fine, dry, wet,
                                lm or max(self.lightmap, column / 5), dice)

    def _rock(self, material):
        """(name, name of its wet and dark variant for the waterline)"""
        if material is None:
            material = "sea_stack"
            if material not in self.materials:
                self.material(material, "rock", color=(0.50, 0.48, 0.46), variation=0.16)
        dry = self._material(material)
        wet = f"{material}~wet"
        self.materials.setdefault(wet, replace(dry, name=wet, variation=0.0, roughness=0.45,
                                               color=mul(dry.color, 0.42)))
        return material, wet

    def _basalt_column(self, at, outline, sides, top, width, below, fine, material, wet, lm, dice):
        """outline: corners around `at`. sides: per edge, the height above which it is visible."""
        if fine:  # cut the vertical edges
            corners, lows = [], []
            for k, p in enumerate(outline):
                before, after = outline[k - 1], outline[(k + 1) % len(outline)]
                corners += [lerp(p, before, 0.09), lerp(p, after, 0.09)]
                lows += [min(sides[k - 1], sides[k]), sides[k]]
        else:
            corners, lows = outline, sides
        count = len(corners)
        facing = [unit((q[1] - p[1], p[0] - q[0], 0.0)) for p, q in zip(outline, outline[1:]
                                                                        + outline[:1])]
        tilt = [dice.uniform(-1, 1) * (0.5 if dice.random() < 0.2 else 0.16) for _ in "xy"]
        rings = _column_rings(top, width, below, fine, dice)
        around = [0.0]
        for p, q in zip(corners, corners[1:] + corners[:1]):
            around.append(around[-1] + math.dist(p, q))

        def place(k, i):
            z, scale, shift, lean = rings[k]
            x, y, _ = corners[i % count]
            x, y = x * scale + shift[0], y * scale + shift[1]
            return (at[0] + x, at[1] + y, z + lean * (x * tilt[0] + y * tilt[1]))
        self._groups += 1
        dry = self._pick(len(self.solids), material)
        faces, begun = [], set()
        for k in range(len(rings) - 1):
            z0, z1 = rings[k][0], rings[k + 1][0]
            slope = (rings[k][1] - rings[k + 1][1]) * width / 2 / max(z1 - z0, 0.01)
            for i in range(count):
                if z1 <= lows[i]:
                    continue
                if i not in begun:  # what can only be seen through a crack
                    begun.add(i)
                    if k:
                        dark = [place(0, i), place(0, i + 1), place(k, i + 1), place(k, i)]
                        n, up = facing[i // 2 if fine else i], (0.0, 0.0, 1.0)
                        faces.append(Face(dark, wet, 0, self._groups, [(0, 0), (1, 0), (1, 1), (0, 1)],
                                          [n] * 4, [up] * 4, rough=True))
                if fine:
                    ends = (facing[i // 2],) * 2 if i % 2 else (facing[i // 2 - 1], facing[i // 2])
                else:
                    ends = (facing[i],) * 2
                normals = [unit((n[0], n[1], slope)) for n in (*ends, *ends[::-1])]
                points = [place(k, i), place(k, i + 1), place(k + 1, i + 1), place(k + 1, i)]
                u0, u1 = around[i], around[i + 1]
                faces.append(Face(points, wet if (z0 + z1) / 2 < 0.22 * width else dry, lm,
                                  self._groups, [(z0, -u0), (z0, -u1), (z1, -u1), (z1, -u0)], normals,
                                  [(0.0, 0.0, 1.0)] * 4, rough=True))
        cap = [place(len(rings) - 1, i) for i in range(count)]
        faces.append(Face(cap, dry, lm, origin=self._zero()))
        self._add(faces, [], [p for f in faces for p in f.points], "detail", None, 0.0)

    def strip(self, a, b, material, width=2.0, depth=0.4, facing=None):
        """A thin bar from a to b, usually a glow material, centred on the line. Lay the line on a
        surface: half of the bar is buried, `depth` stands proud, also at both ends."""
        d = unit(sub(b, a))
        a, b = sub(a, mul(d, depth)), add(b, mul(d, depth))
        out = unit(facing) if facing else None
        if out is None:
            out = (0.0, 0.0, 1.0) if abs(d[2]) < 0.9 else (1.0, 0.0, 0.0)
        side = unit(cross(d, out))
        out = cross(side, d)
        points = [add(p, add(mul(side, s * (width if facing else depth * 2) / 2),
                             mul(out, o * (depth * 2 if facing else width) / 2)))
                  for p in (a, b) for s in (-1, 1) for o in (-1, 1)]
        self.hull(points, material, kind="detail", bevel=0)

    # ---- Collision only ----

    def clip_box(self, lo, hi):
        self.box(lo, hi, None, kind="clip")

    def clip_hull(self, points):
        self.hull(points, None, kind="clip")

    # ---- Gameplay ----

    def _volume(self, kind, lo, hi, stage=0, param=(0, 0, 0), points=None):
        polygons = hull_faces(points) if points else list(box_faces(lo, hi).values())
        polygons = [[self._placed(p) for p in polygon] for polygon in polygons]
        self.volumes.append(Volume(kind, [plane_of(p) for p in polygons], stage, param,
                                   [p for polygon in polygons for p in polygon], self._where()))

    def start(self, lo, hi):
        """The timer starts when the player leaves this box."""
        self._volume("start", lo, hi)

    def finish(self, lo, hi):
        self._volume("finish", lo, hi)

    def checkpoint(self, stage, lo, hi):
        self._volume("checkpoint", lo, hi, stage)

    def reset(self, lo, hi):
        """Sends the player back to the current stage's spawn."""
        self._volume("reset", lo, hi)

    def linger(self, lo, hi, seconds=0.25):
        """Like reset, but only after standing inside for `seconds`. For hop blocks."""
        self._volume("linger", lo, hi, param=(seconds, 0, 0))

    def push(self, lo, hi, velocity):
        self._volume("push", lo, hi, param=self._turned(tuple(map(float, velocity))))

    def spawn(self, stage, origin, yaw=0.0):
        """Feet position. Stage 0 is the start of the map."""
        if stage in self.spawns:
            raise MapError(f"{self._where()}: stage {stage} already has a spawn")
        self.spawns[stage] = (self._placed(origin), self._yaw(yaw))

    def route(self, points):
        """The intended line from the start spawn to the finish through all stages, for the bot that
        proves the map can be finished: feet positions (x, y, z) or (x, y, z, radius) every 100 to
        400 units, one on each hop block, and along ramp faces at the height a surfer rides. The bot
        counts a point as passed within `radius`, by default 96. May be called several times."""
        self.route_points += [(*self._placed(p[:3]), float(p[3]) if len(p) > 3 else 96.0)
                              for p in points]

    # ---- Light and atmosphere ----

    def sky(self, name, sun_azimuth=None, sun_strength=1.0, sky_strength=1.0, sun_color=None):
        """Chooses the sky panorama and turns it so that the sun stands at sun_azimuth (degrees,
        0 = +x, 90 = +y)."""
        self.sky_settings = Sky(name, sun_azimuth, sun_strength, sky_strength,
                                sun_color and rgb(sun_color))

    def fog(self, density=6e-6, height=0.0, falloff=4e-4, color=None):
        self.fog_settings = Fog(density, height, falloff, color and rgb(color))

    def water(self, z, lo, hi, color="#1d6f78", density=0.6, waves=1.0):
        """A water surface at height z over the rectangle lo..hi (x, y), without collision. color:
        what deep water looks like. density: 1 hides things within a few hundred units. waves: 1 is
        a breezy sea, 0.1 a still pool. A map has one water height."""
        self.materials["water"] = Material("water", None, rgb(color), alpha=density, roughness=0.02,
                                           metallic=0, normal=waves, kind="water", surface="glass")
        self.water_settings = Water(z, tuple(lo), tuple(hi), "water")

    def lamp(self, position, color=(1, 0.85, 0.65), intensity=1.0, radius=4.0, target=None,
             cone=90.0):
        """A light without a visible body. intensity: what a white wall 100 units away shows, on the
        lightmap scale. target makes it a spotlight with a full opening angle of `cone`."""
        position = self._placed(position)
        aim = target and unit(sub(self._placed(target), position))
        self.lamps.append(Lamp(position, mul(rgb(color), intensity), radius, aim,
                               cone if target else 360.0))

    def probe(self, position, lo, hi):
        """Reflection capture point. lo..hi is where it applies and the box its image is fitted to,
        so match it to the room's walls."""
        corners = [self._placed((x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                   for z in (lo[2], hi[2])]
        self.probes.append((self._placed(position), *bounds(corners)))

    def camera(self, name, eye, yaw, pitch=0.0, fov=74.0):
        """A viewpoint for screenshots and reference renders. Positive pitch looks down."""
        self.cameras.append(Camera(name, self._placed(eye), self._yaw(yaw), pitch, fov))


# ---- Paths ----

def line(a, b, step=None):
    """Points from a to b, about `step` units apart."""
    count = max(1, round(length(sub(b, a)) / step)) if step else 1
    return [lerp(a, b, i / count) for i in range(count + 1)]


def arc(center, radius, start, end, rise=0.0, step=2.5):
    """Horizontal arc around `center` from angle `start` to `end`, climbing by `rise` in total.
    Angles are degrees, 0 = +x, 90 = +y. `step` is the turn per piece."""
    count = max(1, math.ceil(abs(end - start) / step))
    points = []
    for i in range(count + 1):
        angle = math.radians(start + (end - start) * i / count)
        points.append(add(center, (radius * math.cos(angle), radius * math.sin(angle),
                                   rise * i / count)))
    return points


def spline(points, step=64.0):
    """Smooth curve through the points (centripetal Catmull-Rom), about `step` units per piece."""
    points = _clean(points)
    padded = [sub(mul(points[0], 2), points[1])] + points + [sub(mul(points[-1], 2), points[-2])]
    out = [points[0]]
    for p0, p1, p2, p3 in zip(padded, padded[1:], padded[2:], padded[3:]):
        knots = [0.0]
        for a, b in ((p0, p1), (p1, p2), (p2, p3)):
            knots.append(knots[-1] + math.sqrt(length(sub(b, a))))
        count = max(1, round(length(sub(p2, p1)) / step))
        for i in range(1, count + 1):
            t = knots[1] + (knots[2] - knots[1]) * i / count
            def mix(a, b, low, high):
                return lerp(a, b, (t - knots[low]) / (knots[high] - knots[low]))
            a0, a1, a2 = mix(p0, p1, 0, 1), mix(p1, p2, 1, 2), mix(p2, p3, 2, 3)
            out.append(mix(mix(a0, a1, 0, 2), mix(a1, a2, 1, 3), 1, 2))
    return out


def _columns(radius, height, width, seed, dice):
    """Broken columns of a stack: [(centre, corners around it, height above which each side is
    visible, top)]. Cells of a jittered triangular grid, highest in the middle."""
    seeds, reach = [], math.ceil(radius / width) + 2
    for j in range(-reach, reach + 1):
        for i in range(-reach, reach + 1):
            x = (i + (j % 2) / 2 + dice.uniform(-0.2, 0.2)) * width
            y = (j * 0.866 + dice.uniform(-0.2, 0.2)) * width
            far = math.hypot(x, y) / radius * (0.82 + 0.36 * _noise(seed, x / radius * 2,
                                                                    y / radius * 2))
            if far > 1.12:
                top = None
            elif far > 0.92:
                top = height * dice.uniform(0.02, 0.2)
            else:
                bulk = 0.72 + 0.5 * _noise(seed + 1, x / radius * 1.7, y / radius * 1.7)
                top = height * (1 - 0.7 * far ** 1.7) * bulk * dice.uniform(0.86, 1.1)
                top *= dice.uniform(0.5, 0.8) if dice.random() < 0.15 else 1
            seeds.append((x, y, top))
    return _column_cells(seeds, width)


def _cliff_columns(path, depth, height, width, seed, dice):
    """Like _columns, for a strip `depth` wide to the left of a path."""
    legs = [(a, b, math.dist(a, b)) for a, b in zip(path, path[1:])]
    def inland(x, y):
        """Distance from the path, negative on its right side."""
        best = (1e9, 1)
        for (ax, ay), (bx, by), size in legs:
            dx, dy = (bx - ax) / size, (by - ay) / size
            t = min(max((x - ax) * dx + (y - ay) * dy, 0), size)
            away = math.hypot(x - ax - dx * t, y - ay - dy * t)
            if away < best[0] - 1e-6:
                best = away, 1 if dx * (y - ay) - dy * (x - ax) >= 0 else -1
        return best[0] * best[1]
    margin = depth + 2 * width
    low = [min(p[k] for p in path) - margin for k in (0, 1)]
    high = [max(p[k] for p in path) + margin for k in (0, 1)]
    seeds, buried = [], 1e9
    for j in range(math.ceil((high[1] - low[1]) / (0.866 * width))):
        for i in range(math.ceil((high[0] - low[0]) / width)):
            x = low[0] + (i + (j % 2) / 2 + dice.uniform(-0.2, 0.2)) * width
            y = low[1] + (j * 0.866 + dice.uniform(-0.2, 0.2)) * width
            far = inland(x, y)
            if not -2 * width < far < margin:
                continue
            top = height(x, y, far) if 0 <= far <= depth else None
            if top is not None:
                top *= dice.uniform(0.93, 1.06) * (dice.uniform(0.6, 0.85) if dice.random() < 0.1 else 1)
            seeds.append((x, y, buried if far > depth else top))
    return _column_cells(seeds, width, buried)


def _column_cells(seeds, width, buried=math.inf):
    """The columns that stand on `seeds` [(x, y, top or None)]. A top of `buried` only hides the sides
    of its neighbours."""
    found, squares = [], {}
    def square(x, y):
        return math.floor(x / (2.6 * width)), math.floor(y / (2.6 * width))
    for number, (x, y, _) in enumerate(seeds):
        squares.setdefault(square(x, y), []).append(number)
    for x, y, top in seeds:
        if top is None or top == buried:
            continue
        cell = [(a * 2 * width, b * 2 * width, 0.0) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        i, j = square(x, y)
        around = sorted(n for di in (-1, 0, 1) for dj in (-1, 0, 1)
                        for n in squares.get((i + di, j + dj), ()))
        near = [(p - x, q - y, t) for p, q, t in (seeds[n] for n in around)
                if 0 < math.hypot(p - x, q - y) < 2.6 * width]
        for p, q, _ in near:
            size = math.hypot(p, q)
            cell = split(cell, (p / size, q / size, 0.0), size / 2)[1]
        cell = [p for k, p in enumerate(cell) if math.dist(p, cell[k - 1]) > 0.12 * width]
        sides = []
        for a, b in zip(cell, cell[1:] + cell[:1]):
            middle = lerp(a, b, 0.5)
            other = min(near, key=lambda n: math.dist(middle[:2], (n[0], n[1])))
            sides.append(-1e9 if other[2] is None else other[2] - 0.8 * width)
        found.append(((x, y), [mul(p, 0.98) for p in cell], sides, top))
    return found


def _column_rings(top, width, below, fine, dice):
    """Cross-sections of a column from bottom to top: (height, scale, shift, share of the tilt)."""
    def worn(z):
        return 1 - 0.13 * math.exp(-(z / (0.4 * width)) ** 2)
    z, crack, chamfer = -below, 0.02 * width, 0.08 * width
    rings = []
    while True:
        after = z + width * dice.uniform(1.2, 3.6)
        last = after > top - 0.5 * width
        scale, shift = dice.uniform(0.965, 1.02), (dice.uniform(-0.015, 0.015) * width,
                                                   dice.uniform(-0.015, 0.015) * width)
        heights = [z + crack] + [h for h in (-0.35 * width, 0.0, 0.4 * width) if z + 2 * crack < h
                                 < min(after, top - chamfer) - 2 * crack]
        heights.append(top - chamfer if last else after - crack)
        rings += [(h, scale * worn(h), shift, 0.0) for h in heights[:-1]]
        rings.append((heights[-1], scale * worn(heights[-1]), shift, float(last)))
        if last:
            rings.append((top, scale * worn(top) * 0.84, shift, 1.0))
            return rings
        if fine:
            rings.append((after, 0.965 * scale * worn(after), shift, 0.0))
        z = after


def _noise(seed, x, y):
    """Smooth random value in 0..1, features of size 1."""
    def corner(i, j):
        h = (i * 374761393 + j * 668265263 + seed * 2246822519) & 0xffffffff
        h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
        return ((h ^ (h >> 16)) & 0xffff) / 0xffff
    i, j = math.floor(x), math.floor(y)
    u, v = x - i, y - j
    u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
    return (corner(i, j) * (1 - u) + corner(i + 1, j) * u) * (1 - v) + \
        (corner(i, j + 1) * (1 - u) + corner(i + 1, j + 1) * u) * v


def _unplaced(p, moves):
    """The local point that `moves`, a list of (offset, angle), put at p."""
    for offset, angle in moves:
        x, y, z = sub(p, offset)
        c, s = math.cos(-angle), math.sin(-angle)
        p = (x * c - y * s, x * s + y * c, z)
    return p


def _clean(path):
    """Drops repeated points."""
    out = [tuple(map(float, path[0]))]
    for p in path[1:]:
        if length(sub(p, out[-1])) > 0.01:
            out.append(tuple(map(float, p)))
    if len(out) < 2:
        raise MapError("a path needs two different points")
    return out


def _level(v):
    return unit((v[0], v[1], 0.0))


def _edge_offsets(profile):
    """Distance along the outline to each profile point, one more than there are points."""
    out = [0.0]
    for i, p in enumerate(profile):
        q = profile[(i + 1) % len(profile)]
        out.append(out[-1] + math.dist(p, q))
    return out


def _quad_planes(quad):
    n, d = plane_of(quad)
    if max(abs(dot(n, p) - d) for p in quad) < 0.004:
        return [(n, d)]
    a, b, c, e = quad
    split = [[a, b, c], [a, c, e]]
    n0, d0 = plane_of(split[0])
    if dot(n0, e) > d0:
        split = [[a, b, e], [b, c, e]]
    return [plane_of(t) for t in split]
