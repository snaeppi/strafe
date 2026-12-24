"""Collects everything a Source map draws as triangles in our conventions.

A Piece is one face, displacement or part of a prop. Its light comes from the lightmap (`chart`, with
positions `luxel` in it) or from its corners (`light`). `clusters` says where in the map it is, which
decides from where it can be seen.
"""

import dataclasses
import struct

import numpy as np

import bsp as source
import model
import play
import solid
import vmt

HIDDEN = ("trigger_", "func_areaportal", "func_occluder", "func_clip", "func_ladder", "func_dust", "func_precip", "func_smoke",
          "func_fog", "func_buyzone", "func_bomb", "func_hostage", "func_no_", "func_viscluster")
SKIPPED = source.SURF_SKY | source.SURF_SKY2D | source.SURF_NODRAW | source.SURF_HINT | source.SURF_SKIP | source.SURF_TRIGGER


@dataclasses.dataclass
class Piece:
    look: int
    position: np.ndarray
    normal: np.ndarray
    tangent: np.ndarray   # x, y, z, side. |side| - 1 is the share of a second layer
    uv: np.ndarray
    triangles: np.ndarray
    clusters: np.ndarray
    chart: int = -1
    luxel: np.ndarray = None
    light: np.ndarray = None
    backdrop: bool = False


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def tangents(normals, along, down):
    """Tangents along the picture's rows, and on which side its columns run up."""
    t = unit(along - normals * (along * normals).sum(axis=-1, keepdims=True))
    side = np.where((np.cross(normals, t) * -down).sum(axis=-1) < 0, -1.0, 1.0)
    return np.concatenate([t, side[..., None]], axis=-1)


class Shapes:
    def __init__(self, game_map, files, looks, light, sight, entities, note):
        self.map, self.files, self.looks, self.light, self.sight, self.note = game_map, files, looks, light, sight, note
        self.pieces = []
        self.normals = self._stored_normals()
        self.backdrop = self._sky_camera(entities)
        self._model(0, np.zeros(3), {})
        self._displacements()
        self._props()
        for e in entities:
            if e.get("model", "").startswith("*") and self._is_drawn(e):
                self._model(int(e["model"][1:]), play.vector(e.get("origin")), self._manner(e))

    def add_blocks(self, look):
        """What stands behind the walls, for light that would come through their edges."""
        for points, triangles in solid.opaque_blocks(self.map):
            zero = np.zeros((len(points), 4))
            self.pieces.append(Piece(look, points, zero[:, :3], zero, zero[:, :2], triangles, np.zeros(0, int)))

    # ---- Entities ----

    @staticmethod
    def _is_drawn(e):
        kind = e.get("classname", "")
        mode, amount = int(vmt.number(e.get("rendermode"))), vmt.number(e.get("renderamt"), 255)
        hidden = kind.startswith(HIDDEN) or mode == 10 or (mode and amount <= 0) or int(vmt.number(e.get("effects"))) & 32
        return not hidden and not (kind in ("func_brush", "func_wall_toggle") and vmt.number(e.get("startdisabled")))

    @staticmethod
    def _manner(e):
        """How the entity wants its materials changed."""
        mode, amount = int(vmt.number(e.get("rendermode"))), min(vmt.number(e.get("renderamt"), 255) / 255, 1)
        color = play.vector(e.get("rendercolor"), (255, 255, 255)) / 255
        out = {"tint": tuple(map(float, color)) if color.max() > 0 else (1, 1, 1)}
        if mode in (1, 2) and amount < 1:
            out.update(alpha=amount, blend="alpha")
        elif mode in (3, 5, 9):
            out.update(alpha=amount, blend="add")
        elif mode in (4, 8):
            out.update(blend="cutout")
        return out

    def _sky_camera(self, entities):
        """(origin, scale, area) of the miniature that is drawn large behind everything."""
        for e in entities:
            if e.get("classname") == "sky_camera":
                at = play.vector(e.get("origin"))
                return at, vmt.number(e.get("scale"), 16), self.sight.area_at(at)
        return None

    def _store(self, piece):
        if self.backdrop and len(piece.clusters) and (self.sight.area_of[piece.clusters] == self.backdrop[2]).all():
            at, scale, _ = self.backdrop
            piece.position = (piece.position - at) * scale
            piece.backdrop = True
        self.pieces.append(piece)

    # ---- Faces ----

    def _stored_normals(self):
        """Normals of the corners of every face, in the file's order, with where each face's begin."""
        table = np.frombuffer(self.map.lump(source.VERTNORMALS), "<f4").reshape(-1, 3)
        index = np.frombuffer(self.map.lump(source.VERTNORMALINDICES), "<u4" if self.map.wide else "<u2")
        counts = self.map.faces["numedges"].astype(np.int64)
        if counts.sum() != len(index) or not len(index) or index.max() >= len(table):
            return None
        return table[index].astype(np.float64), np.concatenate([[0], np.cumsum(counts)])

    def _model(self, number, offset, manner):
        m = self.map.models[number]
        for face in range(int(m["firstface"]), int(m["firstface"]) + int(m["numfaces"])):
            f = self.map.faces[face]
            if f["dispinfo"] >= 0 or f["texinfo"] < 0 or f["numedges"] < 3:
                continue
            info = self.map.texinfo[f["texinfo"]]
            if int(info["flags"]) & SKIPPED:
                continue
            look = self.looks.of(self.map.names[info["texdata"]], **manner)
            if look is None:
                continue
            polygon = self.map.polygon(face)
            clusters = self.sight.of_face(face) if number == 0 else \
                self.sight.of_box(polygon.min(axis=0) + offset - 1, polygon.max(axis=0) + offset + 1)
            self._store(self._face(face, polygon, offset, look, info, clusters, number))

    def _face(self, face, polygon, offset, look, info, clusters, owner):
        flat = self.map.normal(face)
        normal = np.repeat(flat[None], len(polygon), axis=0)
        if self.normals is not None:
            first = self.normals[1][face]
            stored = self.normals[0][first:first + len(polygon)][::-1]
            if (stored @ flat > 0.2).all():
                normal = unit(stored)
        chart, luxel = self.light.face(face, owner)
        if len(polygon) > 3 and _has_straight_corner(polygon):
            # A fan from the middle, so that corners on straight edges get triangles of their own.
            polygon = np.vstack([polygon, polygon.mean(axis=0)])
            normal = np.vstack([normal, unit(normal.mean(axis=0))])
            n = len(polygon) - 1
            triangles = np.array([(n, i, (i + 1) % n) for i in range(n)])
        else:
            triangles = np.array([(0, i, i + 1) for i in range(1, len(polygon) - 1)])
        s, t = info["texture"].astype(np.float64)
        uv = self._uv(look, polygon, s, t, info["texdata"], flat)
        return Piece(look, polygon + offset, normal, tangents(normal, s[None, :3], t[None, :3]), uv, triangles, clusters,
                     chart, luxel(polygon) if luxel else None)

    def _uv(self, look, points, s, t, texdata, normal):
        used = self.looks.list[look]
        if used.tile:  # one of our own, which has its own size
            uv = np.stack([points @ unit(s[:3]), points @ unit(t[:3])], axis=1) / used.tile
        elif used.seamless:
            axis = int(np.argmax(np.abs(normal)))
            uv = points[:, [i for i in range(3) if i != axis]] * used.seamless
        else:
            size = self.map.texdata[texdata]
            uv = np.stack([(points @ s[:3] + s[3]) / max(size["width"], 1), (points @ t[:3] + t[3]) / max(size["height"], 1)], axis=1)
        return uv - np.floor(uv.min(axis=0))  # near zero, where numbers are finest

    # ---- Displacements ----

    def _displacements(self):
        grids, sums = [], {}
        for i, (*_, face) in enumerate(self.map.dispinfo):
            grid = solid.displacement_grid(self.map, i)
            f = self.map.faces[face]
            info = self.map.texinfo[f["texinfo"]]
            look = self.looks.of(self.map.names[info["texdata"]])
            if grid is None or look is None:
                continue
            points, blend = grid
            normals = _grid_normals(points)
            if (normals.sum(axis=(0, 1)) * self.map.normal(face)).sum() < 0:
                normals = -normals
            grids.append((i, face, info, look, points, blend, normals))
            # Neighbours share the normals along their common edge.
            for p, n in zip(np.rint(points.reshape(-1, 3) * 4).astype(int), normals.reshape(-1, 3)):
                key = p.tobytes()
                sums[key] = sums.get(key, 0) + n
        for i, face, info, look, points, blend, normals in grids:
            shared = [sums[p.tobytes()] for p in np.rint(points.reshape(-1, 3) * 4).astype(int)]
            normal = unit(np.array(shared))
            own = normals.reshape(-1, 3)
            normal = np.where((normal * own).sum(axis=1, keepdims=True) > 0.3, normal, unit(own))
            flat = np.stack([c.ravel() for c in self._flat_grid(i, len(points))], axis=1)
            s, t = info["texture"].astype(np.float64)
            triangles = solid.displacement_triangles(len(points))
            corner = points.reshape(-1, 3)[triangles]
            facing = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
            if (facing.sum(axis=0) * normal.sum(axis=0)).sum() < 0:
                triangles = triangles[:, ::-1]
            tangent = tangents(normal, s[None, :3], t[None, :3])
            if self.looks.list[look].layered:
                tangent[:, 3] *= 1 + blend.ravel()
            clusters = self.sight.of_box(points.min(axis=(0, 1)) - 1, points.max(axis=(0, 1)) + 1)
            chart, luxel = self.light.displacement(face, len(points))
            uv = self._uv(look, points.reshape(-1, 3) if self.looks.list[look].seamless else flat, s, t, info["texdata"],
                          normal.mean(axis=0))
            self._store(Piece(look, points.reshape(-1, 3), normal, tangent, uv, triangles, clusters, chart, luxel))

    def _flat_grid(self, index, size):
        """The displacement's grid before it was moved, on which the texture lies."""
        start, *_, face = self.map.dispinfo[index]
        quad = self.map.polygon(face)[::-1]
        quad = np.roll(quad, -int(np.argmin(((quad - start) ** 2).sum(axis=1))), axis=0)
        t = np.linspace(0, 1, size)[:, None]
        left, right = quad[0] + (quad[1] - quad[0]) * t, quad[3] + (quad[2] - quad[3]) * t
        flat = left[:, None] + (right - left)[:, None] * t[None]
        return flat[..., 0], flat[..., 1], flat[..., 2]

    # ---- Props ----

    def _props(self):
        models = {}
        for prop in model.static_props(self.map):
            if prop.name not in models:
                try:
                    models[prop.name] = model.Model(self.files, prop.name)
                except model.BadModel as problem:
                    self.note(f"a prop is not drawn: {problem}")
                    models[prop.name] = None
            shape = models[prop.name]
            if not shape:
                continue
            lights = self._prop_light(prop)
            for number, (material, position, normal, uv, triangles, slots) in enumerate(shape.parts):
                look = self.looks.of(shape.material(self.files, material, prop.skin), vertex_light=True)
                if look is None:
                    continue
                place = position @ prop.matrix.T + prop.origin
                n = unit(normal @ prop.matrix.T)
                light = lights[number][slots] if lights and number < len(lights) and slots.max() < len(lights[number]) else None
                if light is None:
                    light = np.full((len(place), 3), self.light.typical)
                clusters = self.sight.of_box(place.min(axis=0), place.max(axis=0))
                tangent = np.tile([1.0, 0, 0, 1], (len(place), 1))
                self._store(Piece(look, place, n, tangent, uv - np.floor(uv.min(axis=0)), triangles[:, ::-1], clusters, light=light))

    def _prop_light(self, prop):
        """Light at the corners of each mesh of the finest level, irradiance / pi."""
        data = self.files.get(f"sp_hdr_{prop.number}.vhv") or self.files.get(f"sp_{prop.number}.vhv")
        if not data or struct.unpack_from("<i", data, 0)[0] != 2:
            return None
        count, = struct.unpack_from("<i", data, 20)
        meshes = []
        for i in range(count):
            level, vertices, at = struct.unpack_from("<3I", data, 40 + 28 * i)
            if level == 0:
                c = np.frombuffer(data, np.uint8, 4 * vertices, at).reshape(-1, 4)[:, 2::-1].astype(float)
                # Stored in gamma space with room for twice the brightness of white.
                meshes.append((c / 255 * 2) ** 2.2)
        return meshes


def _has_straight_corner(p):
    a, b = p - np.roll(p, 1, axis=0), np.roll(p, -1, axis=0) - p
    turn = np.linalg.norm(np.cross(a, b), axis=1)
    return bool((turn < 1e-4 * np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)).any())


def _grid_normals(points):
    """Normals at the points of a grid, from the four cells around each, larger ones counting more."""
    a, b, c, d = points[:-1, :-1], points[1:, :-1], points[1:, 1:], points[:-1, 1:]
    cells = np.cross(c - a, d - b)
    out = np.zeros_like(points)
    out[:-1, :-1] += cells
    out[1:, :-1] += cells
    out[1:, 1:] += cells
    out[:-1, 1:] += cells
    return out
