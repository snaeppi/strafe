"""Reads Source models: the visible mesh (.mdl, .vvd, .vtx) and the convex solids (.phy).

Written from the public descriptions of the formats. Only what a prop that never moves needs is read:
the finest level of detail of the first model of every body part, in its rest pose.
"""

import struct

import numpy as np

import solid

METRES = 0.0254  # the solids are in metres, y down


class BadModel(Exception):
    pass


def _string(data, at):
    return data[at:data.index(b"\0", at)].decode("latin1")


class Model:
    """parts: list of (material number, positions, normals, uvs, triangles, places in the stored light). skins: per skin the texture of each material."""

    def __init__(self, files, name):
        stem = name.lower().replace("\\", "/").removesuffix(".mdl")
        while "//" in stem and f"{stem}.mdl" not in files:
            stem = stem.replace("//", "/")
        try:
            mdl, vvd = files[f"{stem}.mdl"], files[f"{stem}.vvd"]
            vtx = next(files[stem + end] for end in (".dx90.vtx", ".dx80.vtx", ".sw.vtx", ".vtx") if stem + end in files)
        except (KeyError, StopIteration):
            raise BadModel(f"{name} is not in the map")
        if mdl[:4] != b"IDST" or vvd[:4] != b"IDSV":
            raise BadModel(f"{name} is not a model")
        self.stem = stem
        self.bounds = np.array(struct.unpack_from("<6f", mdl, 104)).reshape(2, 3)
        self._read_skins(mdl)
        vertices = _vertices(vvd)
        self.parts = _parts(mdl, vtx, vertices)
        self.phy = files.get(f"{stem}.phy")

    def _read_skins(self, mdl):
        textures, texture_at, folders, folder_at, width, families, skin_at = struct.unpack_from("<7i", mdl, 204)
        self.folders = [_string(mdl, struct.unpack_from("<i", mdl, folder_at + 4 * i)[0]).replace("\\", "/").lower()
                        for i in range(folders)]
        self.textures = []
        for i in range(textures):
            at = texture_at + 64 * i
            self.textures.append(_string(mdl, at + struct.unpack_from("<i", mdl, at)[0]).replace("\\", "/").lower())
        table = struct.unpack_from(f"<{width * families}h", mdl, skin_at)
        self.skins = [table[width * i:width * (i + 1)] for i in range(families)]

    def material(self, files, number, skin):
        """Path of a material as in the map's files, without the ending."""
        row = self.skins[skin] if skin < len(self.skins) else self.skins[0]
        name = self.textures[row[number]] if number < len(row) else self.textures[0]
        for folder in self.folders + [""]:
            path = f"{folder.strip('/')}/{name}".strip("/")
            if f"materials/{path}.vmt" in files:
                return path
        return f"{self.folders[0].strip('/')}/{name}".strip("/") if self.folders else name

    def solids(self, surface="default"):
        return _solids(self.phy, surface) if self.phy else []


VERTEX = np.dtype([("weights", "<f4", 3), ("bones", "u1", 4), ("position", "<f4", 3), ("normal", "<f4", 3), ("uv", "<f4", 2)])


def _vertices(vvd):
    lods, = struct.unpack_from("<i", vvd, 12)
    counts = struct.unpack_from("<8i", vvd, 16)
    fixups, fixup_at, start = struct.unpack_from("<3i", vvd, 48)
    total = (struct.unpack_from("<i", vvd, 60)[0] - start) // VERTEX.itemsize if fixups else counts[0]
    whole = np.frombuffer(vvd, VERTEX, min(max(total, 0), (len(vvd) - start) // VERTEX.itemsize), start)
    if not fixups or lods < 1:
        return whole
    pieces = []
    for i in range(fixups):
        lod, first, count = struct.unpack_from("<3i", vvd, fixup_at + 12 * i)
        if lod >= 0:
            pieces.append(whole[first:first + count])
    return np.concatenate(pieces)


def _parts(mdl, vtx, vertices):
    version, = struct.unpack_from("<i", vtx, 0)
    if version != 7:
        raise BadModel(f"a mesh of version {version} is not supported")
    body_count, body_at = struct.unpack_from("<2i", mdl, 232)
    strip_bodies = struct.unpack_from("<i", vtx, 32)[0]
    parts = []
    for b in range(body_count):
        body = body_at + 16 * b
        models, _, model_at = struct.unpack_from("<3i", mdl, body + 4)
        if not models:
            continue
        model = body + model_at
        meshes, mesh_at, _, first_byte = struct.unpack_from("<4i", mdl, model + 72)
        strip_body = strip_bodies + 8 * b
        strip_model = strip_body + struct.unpack_from("<i", vtx, strip_body + 4)[0]
        strip_lod = strip_model + struct.unpack_from("<i", vtx, strip_model + 4)[0]
        strip_mesh = strip_lod + struct.unpack_from("<i", vtx, strip_lod + 4)[0]
        for m in range(meshes):
            mesh = model + mesh_at + 116 * m
            material, _, _, first_vertex = struct.unpack_from("<4i", mdl, mesh)
            ids, listed = _triangles(vtx, strip_mesh + 9 * m)
            start = first_vertex + first_byte // VERTEX.itemsize
            ids = ids + start
            if not len(ids):
                continue
            if ids.max() >= len(vertices):
                raise BadModel("a mesh uses vertices that do not exist")
            used, triangles = np.unique(ids, return_inverse=True)
            v = vertices[used]
            # The stored light of a prop follows the order in which the mesh lists its vertices.
            order = np.argsort(listed + start, kind="stable")
            slots = order[np.searchsorted((listed + start)[order], used)]
            parts.append((material, v["position"].astype(float), v["normal"].astype(float), v["uv"].astype(float),
                          triangles.reshape(-1, 3), slots))
    return parts


def _triangles(vtx, mesh):
    """Vertex numbers of the triangles of one mesh, front faces clockwise as the engine has them, and of all it lists."""
    groups, group_at = struct.unpack_from("<2i", vtx, mesh)
    found, listed = [], []
    for g in range(groups):
        group = mesh + group_at + 25 * g
        verts, vert_at, indices, index_at, strips, strip_at = struct.unpack_from("<6i", vtx, group)
        table = np.frombuffer(vtx, np.dtype([("bones", "u1", 4), ("id", "<u2"), ("rest", "u1", 3)]), verts, group + vert_at)["id"].astype(np.int64)
        listed.append(table)
        index = np.frombuffer(vtx, "<u2", indices, group + index_at)
        for s in range(strips):
            strip = group + strip_at + 27 * s
            count, first, _, _, _, flags = struct.unpack_from("<4iHB", vtx, strip)
            run = table[index[first:first + count]]
            if flags & 1:
                found.append(run[:len(run) // 3 * 3].reshape(-1, 3))
            elif flags & 2 and len(run) >= 3:
                t = np.stack([run[:-2], run[1:-1], run[2:]], axis=1)
                t[1::2] = t[1::2][:, ::-1]
                found.append(t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])])
    return np.concatenate(found) if found else np.zeros((0, 3), np.int64), np.concatenate(listed) if listed else np.zeros(0, np.int64)


def _solids(phy, surface):
    size, _, count, _ = struct.unpack_from("<4i", phy, 0)
    at, found = size, []
    for _ in range(count):
        length, = struct.unpack_from("<i", phy, at)
        start = at + 4
        if phy[start:start + 4] == b"VPHY":
            kind, = struct.unpack_from("<h", phy, start + 6)
            start += 28
            if kind != 0:
                raise BadModel("a model's solids are not convex pieces")
        root, = struct.unpack_from("<i", phy, start + 32)
        _ledges(phy, start + root, found, surface)
        at += 4 + length
    return found


def _ledges(phy, node, found, surface):
    """Walks the tree of convex pieces. Its leaves hold them."""
    stack = [node]
    while stack:
        at = stack.pop()
        right, ledge = struct.unpack_from("<2i", phy, at)
        if right:
            stack += [at + right, at + 28]
            continue
        piece = _convex(phy, at + ledge, surface)
        if piece:
            found.append(piece)


def _convex(phy, ledge, surface):
    points_at, _, _, triangles = struct.unpack_from("<3ih", phy, ledge)
    corners = np.frombuffer(phy, "<u4", 4 * triangles, ledge + 16).reshape(-1, 4)[:, 1:] & 0xFFFF
    raw = np.frombuffer(phy, "<f4", 4 * (int(corners.max()) + 1), ledge + points_at).reshape(-1, 4).astype(float)
    points = np.stack([raw[:, 0], raw[:, 2], -raw[:, 1]], axis=1) / METRES
    return from_triangles(points, corners.astype(np.int64), surface)


def from_triangles(points, triangles, surface):
    """The solid inside the triangles of a convex shape, whichever way round they are."""
    used = points[np.unique(triangles)]
    middle = used.mean(axis=0)
    a, b, c = (points[triangles[:, i]] for i in range(3))
    normals = np.cross(b - a, c - a)
    sizes = np.linalg.norm(normals, axis=1)
    normals = normals[sizes > 1e-3] / sizes[sizes > 1e-3, None]
    a, sizes = a[sizes > 1e-3], sizes[sizes > 1e-3]
    normals *= np.where(((a - middle) * normals).sum(axis=1) < 0, -1, 1)[:, None]
    planes = []
    for i in np.argsort(-sizes):  # large triangles know the direction of their face best
        if not any(normals[i] @ n > 1 - 1e-6 for n in planes):
            planes.append(normals[i])
    planes = np.array(planes)
    tidy = solid.tidy(planes, (used @ planes.T).max(axis=0)) if len(planes) >= 4 else None
    return (*tidy, surface) if tidy else None


def rotation(angles):
    """The matrix that turns a prop's own directions into the world's. Angles are pitch, yaw, roll."""
    pitch, yaw, roll = np.radians(angles)
    sp, cp, sy, cy, sr, cr = np.sin(pitch), np.cos(pitch), np.sin(yaw), np.cos(yaw), np.sin(roll), np.cos(roll)
    return np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy],
                     [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy],
                     [-sp, sr * cp, cr * cp]])


def placed_solid(piece, matrix, origin):
    normals, dists, surface = piece
    turned = normals @ matrix.T
    turned /= np.linalg.norm(turned, axis=1, keepdims=True)
    return turned, dists + turned @ origin, surface


class Prop:
    def __init__(self, name, origin, angles, solid_kind, skin, flags, fade, number):
        self.name, self.origin, self.angles = name, np.array(origin), angles
        self.solid, self.skin, self.flags, self.fade, self.number = solid_kind, skin, flags, fade, number
        self.matrix = rotation(angles)


def static_props(game_map):
    """The props listed in the map, with their number, by which their light is stored."""
    version, data = game_map.game_lumps().get("sprp", (0, b""))
    if len(data) < 12:
        return []
    count, = struct.unpack_from("<i", data, 0)
    names = [data[4 + 128 * i:132 + 128 * i].split(b"\0")[0].decode("latin1") for i in range(count)]
    at = 4 + 128 * count
    leaves, = struct.unpack_from("<i", data, at)
    at += 4 + leaves * (4 if game_map.wide else 2)
    total, = struct.unpack_from("<i", data, at)
    at += 4
    if not total:
        return []
    size = (len(data) - at) // total
    if version not in (5, 6, 7, 10) or size not in (60, 64, 68, 72):
        raise BadModel(f"static props of version {version} are not supported")
    props = []
    for i in range(total):
        x = struct.unpack_from("<6f3H2Bi2f3f", data, at + size * i)
        flags = struct.unpack_from("<I", data, at + size * i + 64)[0] if version == 10 else x[10]
        props.append(Prop(names[x[6]], x[:3], x[3:6], x[9], x[11], flags, x[12:14], i))
    return props
