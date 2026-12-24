"""Fails a build with a message that names the script line, instead of shipping a broken map."""

import math
import re
import struct

import numpy as np

import bmap
import mesh
from geom import area, bounds, dot, inside, length, lerp, mean, split, sub

LIMIT = 0.5         # units between the visible and the solid surface
HULL = 16, 62       # half width and height of a standing player
JUMP = 57
DEEP = 6000         # how far down a fall is followed
MAX_SIDES = 128     # of a solid with collision, kMaxFaces in core/src/convex.h
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


class Problem(Exception):
    pass


def _raise(problems):
    if problems:
        shown = "\n".join(f"- {p}" for p in problems[:20])
        more = f"\n... and {len(problems) - 20} more" if len(problems) > 20 else ""
        raise Problem(shown + more)


def _at(p):
    return "(" + ", ".join(f"{c:.0f}" for c in p) + ")"


# ---- What the script says ----

def script(game_map):
    problems = []
    spawns, volumes = game_map.spawns, game_map.volumes
    if sorted(spawns) != list(range(len(spawns))) or not spawns:
        problems.append(f"spawns must cover stages 0, 1, 2, ... without gaps, got {sorted(spawns)}")
    kinds = [v.kind for v in volumes]
    for kind in ("start", "finish"):
        if kind not in kinds:
            problems.append(f"the map has no {kind} volume")
    reached = {v.stage for v in volumes if v.kind == "checkpoint"}
    for stage in sorted(set(spawns) - {0} - reached):
        problems.append(f"stage {stage} has a spawn but no checkpoint volume")
    for stage in sorted(reached - set(spawns)):
        problems.append(f"stage {stage} has a checkpoint volume but no spawn")
    solid = [s for s in game_map.solids if s.kind != "detail"]
    for stage, (origin, _) in spawns.items():
        w, h = HULL
        for s in solid:
            pushed = [(n, d + sum(max(-n[k] * e for e in (-w, w)) for k in (0, 1)) +
                       max(-n[2] * e for e in (0, h))) for n, d in s.planes]
            if inside(origin, pushed, -0.01):
                problems.append(f"the spawn of stage {stage} at {_at(origin)} is stuck in the solid "
                                f"from {s.source}")
        below = (origin[0], origin[1], origin[2] - 512)
        if not any(inside(lerp(origin, below, t / 256), s.planes) for s in solid
                   for t in range(257)):
            problems.append(f"nothing to stand on under the spawn of stage {stage} at {_at(origin)}")
    if not game_map.probes:
        problems.append("the map has no reflection probe")
    _raise(problems + _route(game_map) + _resets(game_map) + _flights(game_map) +
           _solids(game_map) + _fighting(game_map))


def _route(game_map):
    points = [p[:3] for p in game_map.route_points]
    if len(points) < 2:
        return ["the map has no route. Give the intended line with m.route([...])"]
    problems = []
    for name, point, kind in (("first", points[0], "start"), ("last", points[-1], "finish")):
        if not any(inside(point, v.planes, 0.1) for v in game_map.volumes if v.kind == kind):
            problems.append(f"the {name} point of the route, {_at(point)}, is not inside the {kind}")
    for number, point in enumerate(points):
        for s in game_map.solids:
            if s.kind != "detail" and inside(point, s.planes, -0.25):
                problems.append(f"point {number} of the route, {_at(point)}, is inside the solid from "
                                f"{s.source}")
                break
    return problems


def _touches(volume, feet, low=0.0, high=HULL[1]):
    """Whether the part of a standing player between two heights above the feet is in the volume."""
    w = HULL[0]
    return all(dot(n, feet) + sum(min(n[k] * -w, n[k] * w) for k in (0, 1)) + min(n[2] * low, n[2] * high) < d - 0.01
               for n, d in volume.planes)


def _top(shapes, point, depth):
    """Height of the highest of the shapes at most `depth` below the point, or None."""
    x, y, z = point
    best = None
    for s in shapes:
        low, high = z - depth, z + 1
        for n, d in s.planes:
            room = d - n[0] * x - n[1] * y
            if abs(n[2]) < 1e-9:
                if room < 0:
                    break
            elif n[2] > 0:
                high = min(high, room / n[2])
            else:
                low = max(low, room / n[2])
        else:
            if low <= high and (best is None or high > best):
                best = high
    return best


def _resets(game_map):
    """Resets hit players who fall, and nobody else. Stages are reached by players who arrive, and by
    nobody who falls past."""
    solids = [s for s in game_map.solids if s.kind != "detail" and s.planes]
    resets = [v for v in game_map.volumes if v.kind == "reset"]
    places = [("the route", p[:3]) for p in game_map.route_points]
    problems = []
    for v in game_map.volumes:
        if v.kind not in ("start", "checkpoint", "finish"):
            continue
        name = f"stage {v.stage}" if v.kind == "checkpoint" else f"the {v.kind}"
        (x0, y0, z), (x1, y1, _) = bounds(v.corners)
        for i in range(9):
            for j in range(9):
                p = (lerp((x0 + 1,), (x1 - 1,), i / 8)[0], lerp((y0 + 1,), (y1 - 1,), j / 8)[0], z)
                if not inside((p[0], p[1], z + 1), v.planes):
                    continue
                floor = _top(solids, (p[0], p[1], z + 1), DEEP)
                end = _top(resets, (p[0], p[1], z + 1), DEEP)
                if end is None or floor is not None and floor > end:
                    places.append((f"the platform of {name}", (p[0], p[1], floor or z)))
                elif v.kind != "start":
                    problems.append(f"{v.source}: a player who misses the platform and falls past {_at(p)} "
                                    f"reaches {name}. Keep the volume above the platform")
    for name, p in places:
        for r in resets:
            if any(_touches(r, (p[0], p[1], p[2] + up)) for up in (0, JUMP / 2, JUMP)):
                problems.append(f"{r.source}: the reset hits a player who jumps on {name} at {_at(p)}")
                break
    return _firsts(problems)


def _flights(game_map):
    """Nothing stands in the way between two points of the route: along the hop between two blocks, and
    straight on everywhere else."""
    solids = [s for s in game_map.solids if s.kind != "detail" and s.planes]
    blocks = [v for v in game_map.volumes if v.kind == "linger"]
    points = [p[:3] for p in game_map.route_points]
    hops = [any(inside((p[0], p[1], p[2] + 1), v.planes) for v in blocks) for p in points]
    w = HULL[0] + 24  # nobody flies along the middle
    problems = []
    for a, b, hop in zip(points, points[1:], zip(hops, hops[1:])):
        if not all(hop):
            problems += _blocked(solids, a, b)
            continue
        for t in (0.3, 0.4, 0.5, 0.6, 0.7):
            x, y, z = lerp(a, b, t)
            z += 4 * JUMP * t * (1 - t)
            for s in solids:
                if all(d - n[0] * x - n[1] * y - n[2] * z > 0.01 + min(0, n[2] * HULL[1]) - w * (abs(n[0]) + abs(n[1]))
                       for n, d in s.planes):
                    problems.append(f"{s.source}: the solid is in the way of the hop from {_at(a)} to {_at(b)}")
    return _firsts(problems)


def _blocked(solids, a, b):
    """What a player hits on the straight way from a to b, a little above the ground."""
    lift, half, tall = 40, HULL[0], HULL[1] - 40
    lo = [min(a[k], b[k]) - half for k in range(3)]
    hi = [max(a[k], b[k]) + HULL[1] for k in range(3)]
    steps = max(1, math.ceil(math.dist(a, b) / 16))
    problems = []
    for s in solids:
        low, high = bounds(s.corners)
        if any(low[k] > hi[k] or high[k] < lo[k] for k in range(3)):
            continue
        for i in range(steps + 1):
            x, y, z = lerp(a, b, i / steps)
            z += lift
            if all(d - n[0] * x - n[1] * y - n[2] * z > 0.01 + min(0, n[2] * tall) - half * (abs(n[0]) + abs(n[1]))
                   for n, d in s.planes):
                problems.append(f"{s.source}: the solid is in the way from {_at(a)} to {_at(b)}, at {_at((x, y, z))}")
                break
    return problems


def _firsts(problems):
    """The first of the problems that differ only in where they are."""
    seen = {}
    for p in problems:
        seen.setdefault(re.sub(r"\(.*?\)", "", p), p)
    return list(seen.values())


def _solids(game_map):
    problems = []
    for s in game_map.solids:
        if not s.planes:
            continue
        lo, hi = bounds(s.corners)
        if min(sub(hi, lo)) < 0.05:
            problems.append(f"{s.source}: the solid is flat: {_at(lo)} to {_at(hi)}")
            continue
        if len(s.planes) < 4:
            problems.append(f"{s.source}: the solid is open, it has {len(s.planes)} sides")
        if len(s.planes) > MAX_SIDES and s.kind != "detail":
            problems.append(f"{s.source}: the solid has {len(s.planes)} sides, the game loads {MAX_SIDES} at most")
        center = mean(s.corners)
        for n, d in s.planes:
            if not math.isclose(length(n), 1, abs_tol=1e-4) or dot(n, center) > d - 0.01:
                problems.append(f"{s.source}: the solid is not convex, degenerate or inside out")
                break
        over = max(dot(n, p) - d for n, d in s.planes for p in s.corners)
        if over > 0.02:
            problems.append(f"{s.source}: the solid is not convex, a corner sticks out by "
                            f"{over:.2f} units")
    return problems


def _fighting(game_map):
    """Visible faces of two solids in one plane, which flicker."""
    solids = [s for s in game_map.solids if s.kind != "clip" and s.planes]
    planes = [s.planes for s in solids]
    problems = []
    for i, near in enumerate(mesh.neighbours(solids)):
        for j in near:
            if j > i and not solids[i].see_through:
                continue
            glowing = {f.material for f in solids[j].faces
                       if any(game_map.materials[f.material].emissive)}
            for f in solids[i].faces:
                if f.hidden or f.material in glowing:  # two equal lights look the same
                    continue
                n, d = mesh.plane_of(f.points)
                twin = next((k for k, (m, e) in enumerate(solids[j].planes)
                             if dot(m, n) > 0.9999 and abs(e - d) < 0.02), None)
                if twin is None:
                    continue
                part = f.points
                for k, (m, e) in enumerate(solids[j].planes):
                    if k != twin and part:
                        part = split(part, m, e - 0.05)[1]
                others = [k for k in near if k != j]
                if part and sum(map(area, mesh.exposed(part, i, others, solids, planes))) > 1:
                    problems.append(f"{solids[i].source} and {solids[j].source}: two faces lie in "
                                    f"the same plane at {_at(mean(part))} and will flicker. Move "
                                    "one by at least 0.25")
    return problems


# ---- Geometry ----

def collision(game_map, triangles):
    """The visible mesh must follow the exact solid."""
    solids = [s for s in game_map.solids if s.kind != "clip"]
    problems = []
    order = np.argsort(triangles.solid, kind="stable")
    numbers = triangles.solid[order]
    shapes = triangles.position.reshape(-1, 3, 3)
    lowest, highest = shapes.min(1), shapes.max(1)
    for i, s in enumerate(solids):
        if s.kind != "solid":
            continue
        a, b = np.searchsorted(numbers, (i, i + 1))
        if a == b:
            continue
        points = triangles.position[order[a:b]]
        normals, distances = np.array([n for n, _ in s.planes]), np.array([d for _, d in s.planes])
        gap = np.abs((points @ normals.T - distances).max(1))
        if gap.max() > LIMIT:
            problems.append(f"{s.source}: visible and solid surface are {gap.max():.2f} units apart "
                            f"at {_at(points[gap.argmax()])}. Pass a smaller bevel, or shorter steps "
                            "if this is a twisting sweep")
        for corner in s.corners:
            away = _distance(np.array(corner), points.reshape(-1, 3, 3))
            if LIMIT + 0.02 < away < 2:  # the next flush piece may carry the rounding on
                close = ((lowest < np.array(corner) + 2) & (highest > np.array(corner) - 2)).all(1)
                away = _distance(np.array(corner), shapes[close])
            if LIMIT + 0.02 < away < 2:
                problems.append(f"{s.source}: the rounding cuts {away:.2f} units off the corner at "
                                f"{_at(corner)}. Pass a smaller bevel")
                break
    _raise(problems)


def _distance(p, corners):
    """From a point to the nearest triangle."""
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    best = np.inf
    for s, e in ((a, b), (b, c), (c, a)):
        d = e - s
        t = np.clip(((p - s) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
        best = min(best, np.sqrt(((s + d * t[:, None] - p) ** 2).sum(1)).min())
    n = np.cross(b - a, c - a)
    size = np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    n = n / size
    within = np.ones(len(a), bool)
    for s, e in ((a, b), (b, c), (c, a)):
        within &= (np.cross(e - s, p - s) * n).sum(1) >= 0
    height = np.abs(((p - a) * n).sum(1))
    return min(best, height[within].min()) if within.any() else best


def islands(atlas):
    """No two charts may share a texel, borders included."""
    used = np.zeros((atlas.height, atlas.width), np.uint8)
    border = 3
    for x, y, w, h in atlas.boxes():
        used[y - border:y + h + border, x - border:x + w + border] += 1
    if used.max() > 1 or used[:4, :4].any():
        raise Problem("lightmap charts overlap. This is a mapkit bug, see pack.py")


def overlaps(charts, atlas, solids):
    """No two faces inside one chart may share a texel."""
    problems = []
    for number, chart in enumerate(charts):
        if len(chart.faces) < 2:
            continue
        w, h = atlas.size[number]
        used = np.zeros((h, w), np.uint16)
        for _, corners in chart.receivers:
            q = (np.array([c[1] for c in corners]) - atlas.lo[number]) / atlas.span[number] * \
                (atlas.size[number] - 1)
            lo = np.maximum(np.ceil(q.min(0) + 0.05).astype(int), 0)
            hi = np.minimum(np.floor(q.max(0) - 0.05).astype(int), (w - 1, h - 1))
            if (hi < lo).any():
                continue
            x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
            within = np.ones(x.shape, bool)
            for a, b in zip(q, np.roll(q, -1, 0)):
                size = max(np.hypot(*(b - a)), 1e-9)
                within &= (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) > 0.05 * size
            used[lo[1]:hi[1] + 1, lo[0]:hi[0] + 1] += within
        if used.max() > 1:
            i = chart.faces[0][0]
            problems.append(f"{solids[i].source}: parts of this surface overlap in the lightmap. "
                            "Split the mesh into simpler pieces")
    _raise(problems)


# ---- Light ----

def lightmap(layers, valid, atlas, charts, game_map):
    problems = []
    if not np.isfinite(layers).all() or layers.min() < 0:
        raise Problem("the lightmap contains NaN, infinite or negative values")
    light = (layers.mean(0) @ LUMA).astype(np.float32)
    solids = [s for s in game_map.solids if s.kind != "clip"]
    grounds = [np.array([(f.points[0], *pair) for f in ground for pair in zip(f.points[1:], f.points[2:])])
               for ground in game_map.grounds]
    for number, (x, y, w, h) in enumerate(atlas.boxes()):
        part, good = light[y:y + h, x:x + w], valid[y:y + h, x:x + w]
        i, k = charts[number].faces[0]
        if good.sum() < 9 or solids[i].faces[k].rough:  # rock has real dark crevices
            continue
        spots = np.argwhere(_leaks(part, good))
        limit = max(3, 0.002 * good.sum())
        if len(spots) <= limit:
            continue
        if atlas.turned[number]:
            spots = spots[:, ::-1]
        spots = atlas.lo[number] + spots[:, ::-1] / np.maximum(atlas.size[number] - 1, 1) * \
            atlas.span[number]
        places = [_position(charts[number], p) for p in spots]
        lo, hi = np.min(places, 0)[:2] - 2, np.max(places, 0)[:2] + 2
        near = [g[((g[:, :, :2].min(1) < hi) & (g[:, :, :2].max(1) > lo)).all(1)] for g in grounds]
        # Ground often ends exactly at a wall, so look one unit to each side of it.
        places = [p for p in places if not any(_covered((p[0] + dx, p[1] + dy, p[2]), ground)
                                               for ground in near for dx in (-1, 1) for dy in (-1, 1))]
        if len(places) <= limit:
            continue
        problems.append(
            f"{solids[i].source}: light leak, {len(places)} near-black texels next to bright "
            f"ones near {_at(places[len(places) // 2])}. Usually a wall thinner than two lightmap texels "
            f"({2 * charts[number].lm:.0f} units here), or a surface buried in a detail mesh")
    _raise(problems)


def _position(chart, spot):
    """The point of the surface that a place in its chart belongs to."""
    points, corners = min(chart.receivers, key=lambda r: min(math.dist(c[1], spot) for c in r[1]))
    flat = np.array([(*c[1], 1.0) for c in corners])
    return np.array([*spot, 1.0]) @ np.linalg.lstsq(flat, np.array(points), rcond=None)[0]


def _covered(p, ground):
    """Whether a point lies under a terrain or less than 12 units over it. ground: its triangles. A terrain
    may lean over, so a point under an overhang has two surfaces above it and is free."""
    x, y = p[0] + 0.0013, p[1] + 0.0007  # off the edges between triangles
    a, b, c = (ground[:, k] - (x, y, 0) for k in range(3))
    u, v, w = (s[:, 0] * t[:, 1] - s[:, 1] * t[:, 0] for s, t in ((b, c), (c, a), (a, b)))
    hit = ((u > 0) & (v > 0) & (w > 0)) | ((u < 0) & (v < 0) & (w < 0))
    height = ((u * a[:, 2] + v * b[:, 2] + w * c[:, 2])[hit] / (u + v + w)[hit]) - p[2]
    return (height > 0).sum() % 2 == 1 or (abs(height) < 12).any()


def _leaks(light, good):
    """Texels below 2% of what their neighbours receive."""
    padded = np.pad(np.where(good, light, 0), 1)
    count = np.pad(good.astype(np.float32), 1)
    total, weight = np.zeros_like(light), np.zeros_like(light)
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            if dy != 1 or dx != 1:
                window = slice(dy, dy + light.shape[0]), slice(dx, dx + light.shape[1])
                total += padded[window]
                weight += count[window]
    around = total / np.maximum(weight, 1)
    return good & (weight >= 3) & (around > 0.05) & (light < 0.02 * around)


# ---- The written file ----

def file(path, root):
    """Reads the map back the way the game does."""
    data = path.read_bytes()
    magic, version, count, _ = struct.unpack_from("<4I", data)
    problems, chunks = [], {}
    if (magic, version) != (bmap.MAGIC, bmap.VERSION):
        raise Problem(f"{path}: wrong header")
    for i in range(count):
        tag, n, offset, size = struct.unpack_from("<4sIQQ", data, 16 + 24 * i)
        if offset + size > len(data) or size != n * bmap.SIZE[tag.decode()]:
            raise Problem(f"{path}: chunk {tag.decode()} has the wrong size")
        chunks[tag.decode()] = (n, data[offset:offset + size])

    vertices = np.frombuffer(chunks["VERT"][1], "<f4").reshape(-1, 14)
    index = np.frombuffer(chunks["INDX"][1], "<u4")
    if not np.isfinite(vertices).all():
        problems.append("a vertex is not finite")
    if index.max() >= len(vertices):
        raise Problem(f"{path.relative_to(root)}: an index points past the vertices")
    if np.abs(np.linalg.norm(vertices[:, 3:6], axis=1) - 1).max() > 1e-3:
        problems.append("a normal is not of unit length")
    if np.abs((vertices[:, 3:6] * vertices[:, 6:9]).sum(1)).max() > 1e-3:
        problems.append("a tangent is not perpendicular to its normal")
    if vertices[:, 12:].min() < 0 or vertices[:, 12:].max() > 1:
        problems.append("a lightmap coordinate lies outside the lightmap")

    box = np.array(struct.unpack_from("<6f", chunks["META"][1], 136), np.float32)
    if (vertices[:, :3] < box[:3]).any() or (vertices[:, :3] > box[3:]).any():
        problems.append("geometry lies outside the bounds of the map")
    materials, expected = chunks["MATL"][0], 0
    for i in range(chunks["DRAW"][0]):
        first, n, material, _, *limits = struct.unpack_from("<4I6f", chunks["DRAW"][1], 40 * i)
        part = vertices[index[first:first + n], :3]
        limits = np.array(limits, np.float32)
        if first != expected or n % 3 or material >= materials:
            problems.append(f"draw {i} is malformed")
        if (part < limits[:3]).any() or (part > limits[3:]).any():
            problems.append(f"draw {i} reaches outside its bounds")
        expected = first + n
    if expected != len(index):
        problems.append("some triangles belong to no draw")
    for i in range(chunks["TEXR"][0]):
        name, w, h, layers, kind = struct.unpack_from("<96s4I", chunks["TEXR"][1], 112 * i)
        target = path.parent / name.rstrip(b"\0").decode()
        if not target.exists():
            problems.append(f"texture {target.name} is missing")
        elif kind == bmap.FORMAT["rgba16f"] and target.stat().st_size != w * h * layers * 8:
            problems.append(f"texture {target.name} has the wrong size")
    _raise([f"{path.relative_to(root)}: {p}" for p in problems])
