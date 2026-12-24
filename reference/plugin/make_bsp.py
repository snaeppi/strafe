#!/usr/bin/env python3
"""Writes geometry.txt as a minimal Source BSP (version 20) that a dedicated server can load.

The file layout follows the public format description on the Valve Developer Community wiki,
https://developer.valvesoftware.com/wiki/BSP_(Source). There is no visible geometry, only collision:
one tree node, one leaf holding every brush, and the spawn points.

Usage: make_bsp.py geometry.txt <server>/cstrike/maps/test_hardware.bsp out.bsp
"""
import itertools
import math
import struct
import sys

EPS = 0.01
SOLID = 1


def sub(a, b): return tuple(x - y for x, y in zip(a, b))
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(v):
    length = math.sqrt(dot(v, v))
    return tuple(x / length for x in v) if length > 1e-9 else None


def read_solids(path):
    solids = []
    for line in open(path):
        words = line.split("#")[0].split()
        if not words:
            continue
        n = [float(w) for w in words[1:]]
        points = [tuple(n[i:i + 3]) for i in range(0, len(n), 3)]
        if words[0] == "box":
            points = list(itertools.product(*zip(*points)))
        solids.append(points)
    return solids


def add_plane(planes, normal, dist, bevel):
    if not any(dot(normal, n) > 1 - 1e-6 and abs(dist - d) < EPS for n, d, _ in planes):
        planes.append((normal, dist, bevel))


def solid_planes(points):
    """Face planes, then the bevels that make sweeping an axis-aligned box exact."""
    planes = []
    for a, b, c in itertools.combinations(points, 3):
        normal = unit(cross(sub(b, a), sub(c, a)))
        if normal is None:
            continue
        side = [dot(normal, p) - dot(normal, a) for p in points]
        if max(side) < EPS:
            add_plane(planes, normal, dot(normal, a), False)
        elif min(side) > -EPS:
            flipped = tuple(-x for x in normal)
            add_plane(planes, flipped, dot(flipped, a), False)
    faces = list(planes)
    axes = [tuple(s if i == k else 0.0 for i in range(3)) for k in range(3) for s in (1.0, -1.0)]
    for axis in axes:
        add_plane(planes, axis, max(dot(axis, p) for p in points), True)
    for a, b in itertools.combinations(points, 2):
        shared = [n for n, d, _ in faces if abs(dot(n, a) - d) < EPS and abs(dot(n, b) - d) < EPS]
        if len(shared) < 2:
            continue
        for axis in axes:
            normal = unit(cross(sub(b, a), axis))
            if normal and max(dot(normal, p) for p in points) - dot(normal, a) < EPS:
                add_plane(planes, normal, dot(normal, a), True)
    return planes


def borrow_physics_solid(stock_map):
    """The engine refuses a world without a physics solid. Player movement never touches it, so take the
    first one that lies wholly below our floor (z < -64) from a stock map of the installed server."""
    data = open(stock_map, "rb").read()
    models = struct.unpack_from("<i", data, 8 + 16 * 14)[0]
    offset = struct.unpack_from("<i", data, 8 + 16 * 29)[0]
    while True:
        model, size, keys, count = struct.unpack_from("<4i", data, offset)
        if model < 0:
            raise SystemExit("no usable physics solid in " + stock_map)
        if model > 0 and count == 1 and struct.unpack_from("<f", data, models + 48 * model + 20)[0] < -64:
            return data[offset + 16:offset + 16 + size]
        offset += 16 + size + keys


def write(solids, physics_solid, path):
    plane_data, sides, brushes = [], [], []

    def plane_index(normal, dist):
        # Planes are stored in opposite pairs.
        for n, d in ((normal, dist), (tuple(-x for x in normal), -dist)):
            axial = [i for i in range(3) if abs(n[i]) == 1.0]
            kind = axial[0] if axial else 3 + max(range(3), key=lambda i: abs(n[i]))
            plane_data.append(struct.pack("<4fi", *[x + 0.0 for x in n], d, kind))
        return len(plane_data) - 2

    node_plane = plane_index((1.0, 0.0, 0.0), -16000.0)
    for points in solids:
        planes = solid_planes(points)
        brushes.append(struct.pack("<3i", len(sides), len(planes), SOLID))
        for normal, dist, bevel in planes:
            sides.append(struct.pack("<Hhhh", plane_index(normal, dist), 0, 0, int(bevel)))

    lo, hi = (-8256, -4160, -64), (8256, 4160, 8256)
    empty = struct.pack("<ihh6h4Hhh", 0, 0, 1, *lo, *hi, 0, 0, 0, len(brushes), -1, 0)
    solid = struct.pack("<ihh6h4Hhh", SOLID, -1, 0, *([0] * 6), 0, 0, 0, 0, -1, 0)
    entities = ['{\n"classname" "worldspawn"\n"world_mins" "%d %d %d"\n"world_maxs" "%d %d %d"\n}\n' % (*lo, *hi)]
    for i, team in enumerate(["terrorist"] * 4 + ["counterterrorist"] * 4):
        x, y = -8112 + 72 * (i % 4), -4016 + 160 * (i // 4)
        entities.append('{\n"classname" "info_player_%s"\n"origin" "%d %d 8"\n"angles" "0 0 0"\n}\n' % (team, x, y))

    # One floor triangle, because a world without any face is refused by some loaders.
    corners = [(-8192, -4096, 0), (-8192, 4096, 0), (8192, -4096, 0)]
    material = b"CONCRETE/CONCRETEFLOOR001A\0"
    floor_plane = plane_index((0.0, 0.0, 1.0), 0.0)
    physics_keys = b'staticsolid {\n"index" "0"\n"contents" "1"\n}\n\0'
    lumps = {
        0: "".join(entities).encode() + b"\0",
        1: b"".join(plane_data),
        2: struct.pack("<3f5i", 0.5, 0.5, 0.5, 0, 512, 512, 512, 512),
        3: b"".join(struct.pack("<3f", *c) for c in corners),
        5: struct.pack("<iii6h2Hhh", node_plane, -2, -1, *lo, *hi, 0, 1, 1, 0),
        6: struct.pack("<16fii", 1, 0, 0, 0, 0, -1, 0, 0, 1 / 16, 0, 0, 0, 0, -1 / 16, 0, 0, 0, 0),
        7: struct.pack("<HBBihhhh4Bif2i2iiHHI", floor_plane, 0, 1, 0, 3, 0, -1, -1, 255, 255, 255, 255, -1,
                       1.0, 0, 0, 0, 0, 0, 0, 0, 0),
        10: solid + empty,
        12: struct.pack("<8H", 0, 0, 0, 1, 1, 2, 2, 0),
        13: struct.pack("<3i", 1, 2, 3),
        14: struct.pack("<9f3i", *lo, *hi, 0, 0, 0, 0, 0, 1),
        16: struct.pack("<H", 0),
        17: struct.pack("<%dH" % len(brushes), *range(len(brushes))),
        18: b"".join(brushes),
        19: b"".join(sides),
        20: struct.pack("<4i", 0, 0, 0, 0),
        29: struct.pack("<4i", 0, len(physics_solid), len(physics_keys), 1) + physics_solid + physics_keys
            + struct.pack("<4i", -1, -1, 0, 0),
        35: struct.pack("<i", 0),
        43: material,
        44: struct.pack("<i", 0),
    }
    versions = {7: 1, 10: 1}
    offset = 8 + 64 * 16 + 4
    table, body = b"", b""
    for i in range(64):
        data = lumps.get(i, b"")
        table += struct.pack("<4i", offset + len(body) if data else 0, len(data), versions.get(i, 0), 0)
        body += data + b"\0" * (-len(data) % 4)
    with open(path, "wb") as out:
        out.write(b"VBSP" + struct.pack("<i", 20) + table + struct.pack("<i", 1) + body)
    print("%d brushes, %d sides, %d planes" % (len(brushes), len(sides), len(plane_data)))


if __name__ == "__main__":
    write(read_solids(sys.argv[1]), borrow_physics_solid(sys.argv[2]), sys.argv[3])
