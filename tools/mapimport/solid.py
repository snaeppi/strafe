"""Convex solids: corners and faces from planes, and what the player bumps into in a Source map.

A solid is (normals, distances, surface): the half-spaces n . p <= d whose intersection it is, and the
name of the surface for sounds. The face planes keep the exact numbers of the map.
"""

import itertools

import numpy as np

import bsp as source

_TRIPLES = {n: np.array(list(itertools.combinations(range(n), 3))) for n in range(4, 41)}
DISPLACEMENT_DEPTH = 2.0  # displacements are surfaces without thickness in the original
FLAT = 1 / 64             # displacement points this close to a plane count as lying on it


def _triples(n):
    return _TRIPLES[n] if n in _TRIPLES else np.array(list(itertools.combinations(range(n), 3)))


def corners(normals, dists, slack=0.02):
    """All corners of the solid, and for every plane the ordered numbers of its corners."""
    a, b, c = (normals[i] for i in _triples(len(normals)).T)
    da, db, dc = (dists[i] for i in _triples(len(normals)).T)
    bc = np.cross(b, c)
    det = np.einsum("ij,ij->i", a, bc)
    ok = np.abs(det) > 1e-6
    points = (da[ok, None] * bc[ok] + db[ok, None] * np.cross(c[ok], a[ok]) +
              dc[ok, None] * np.cross(a[ok], b[ok])) / det[ok, None]
    points = points[(points @ normals.T <= dists + slack).all(axis=1)]
    unique = []
    for p in points:
        if not any(np.abs(p - q).max() < 0.03 for q in unique):
            unique.append(p)
    points = np.array(unique).reshape(-1, 3)
    faces = []
    for n, d in zip(normals, dists):
        on = np.flatnonzero(np.abs(points @ n - d) < 2 * slack) if len(points) else np.zeros(0, int)
        faces.append(_around(points, on, n) if len(on) >= 3 else np.zeros(0, int))
    return points, faces


def _around(points, on, normal):
    """The corners `on` of a face, counter-clockwise for someone who looks at its front."""
    p = points[on] - points[on].mean(axis=0)
    u = p[np.argmax((p * p).sum(axis=1))]
    u = u / np.linalg.norm(u)
    v = np.cross(normal, u)
    return on[np.argsort(np.arctan2(p @ v, p @ u))]


def area(polygon):
    return np.linalg.norm(np.cross(polygon[1:-1] - polygon[0], polygon[2:] - polygon[0]).sum(axis=0)) / 2


def tidy(normals, dists):
    """The planes that form a face of their own, or None if they enclose nothing."""
    # Two planes for the same face: the tighter one counts.
    keep = []
    for i in np.argsort(dists, kind="stable"):
        if not any(normals[i] @ normals[j] > 1 - 1e-7 for j in keep):
            keep.append(i)
    keep = np.sort(keep)
    normals, dists = normals[keep], dists[keep]
    if len(normals) < 4:
        return None
    points, faces = corners(normals, dists)
    real = np.array([len(f) >= 3 and area(points[f]) > 1e-3 for f in faces])
    if real.sum() < 4 or np.ptp(points, axis=0).min() < 1e-3:
        return None
    return normals[real], dists[real]


def moved(solid, offset):
    normals, dists, surface = solid
    return normals, dists + normals @ np.asarray(offset, float), surface


def box(lo, hi, surface="default"):
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    return np.vstack([np.eye(3), -np.eye(3)]), np.concatenate([hi, -lo]), surface


def prism(points, bottom, top, surface="default"):
    """Upright solids over a polygon in the ground plane, one for each convex part."""
    parts = []
    for part in convex_parts(points):
        edges = np.roll(part, -1, axis=0) - part
        normals = np.stack([edges[:, 1], -edges[:, 0], 0 * edges[:, 0]], axis=1)
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        normals = np.vstack([normals, [0, 0, 1], [0, 0, -1]])
        dists = np.concatenate([(normals[:-2, :2] * part).sum(axis=1), [top, -bottom]])
        parts.append((normals, dists, surface))
    return parts


def convex_parts(points):
    """Splits a simple polygon into convex ones, counter-clockwise."""
    p = np.asarray(points, float)
    p = p[np.abs(p - np.roll(p, 1, axis=0)).max(axis=1) > 1e-3]
    if _signed_area(p) < 0:
        p = p[::-1]
    before, after = p - np.roll(p, 1, axis=0), np.roll(p, -1, axis=0) - p
    turn = before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0]
    p, turn = p[np.abs(turn) > 1e-3], turn[np.abs(turn) > 1e-3]
    if len(p) <= 3 or (turn > 0).all():
        return [p]
    # Cut from the first corner that points inwards to a corner in sight, best the one that leaves
    # the least to cut.
    i, n = int(np.argmin(turn)), len(p)
    best = None
    for k in range(2, n - 1):
        j = (i + k) % n
        a = p[[(i + m) % n for m in range(k + 1)]]
        b = p[[(j + m) % n for m in range(n - k + 1)]]
        if _signed_area(a) > 1e-3 and _signed_area(b) > 1e-3 and _in_sight(p, i, j):
            cost = _inward(a) + _inward(b)
            if best is None or cost < best[0]:
                best = (cost, a, b)
    if best is None:
        raise ValueError("a zone has an outline that crosses itself")
    return convex_parts(best[1]) + convex_parts(best[2])


def _signed_area(p):
    q = np.roll(p, -1, axis=0)
    return float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum() / 2)


def _inward(p):
    before, after = p - np.roll(p, 1, axis=0), np.roll(p, -1, axis=0) - p
    return int((before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0] < -1e-3).sum())


def _in_sight(p, i, j):
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    n = len(p)
    for k in range(n):
        m = (k + 1) % n
        if len({i, j, k, m}) == 4 and side(p[i], p[j], p[k]) * side(p[i], p[j], p[m]) < 0 and \
                side(p[k], p[m], p[i]) * side(p[k], p[m], p[j]) < 0:
            return False
    return True


# ---- Out of the map ----

def brush_solid(game_map, brush, surface_of):
    normals, dists, sides = game_map.brush_planes(brush)
    planes = tidy(normals, dists)
    if planes is None:
        return None
    return *planes, surface_of(int(sides[0]["texinfo"]))


def displacement_grid(game_map, index):
    """(points, blend) of a displacement, both with its rows and columns in front."""
    start, first, _, power, _, face = game_map.dispinfo[index]
    quad = game_map.polygon(face)[::-1]  # the file's own order
    if len(quad) != 4:
        return None
    quad = np.roll(quad, -int(np.argmin(((quad - start) ** 2).sum(axis=1))), axis=0)
    size = (1 << power) + 1
    t = np.linspace(0, 1, size)
    left = quad[0] + (quad[1] - quad[0]) * t[:, None]
    right = quad[3] + (quad[2] - quad[3]) * t[:, None]
    flat = left[:, None] + (right - left)[:, None] * t[None, :, None]
    verts = game_map.disp_verts[first:first + size * size].reshape(size, size)
    return flat + verts["vector"].astype(float) * verts["dist"][..., None], verts["alpha"].astype(float) / 255


def displacement_triangles(size):
    """Corner numbers in a size x size grid, row by row, clockwise from the front. The diagonals alternate."""
    out = []
    for y in range(size - 1):
        for x in range(size - 1):
            a = y * size + x
            up, right, across = a + size, a + 1, a + size + 1
            out += [(a, up, right), (right, up, across)] if a % 2 else [(a, up, across), (a, across, right)]
    return np.array(out)


def displacement_solids(points, surface):
    """Thin solids behind the surface of a displacement. Flat parts become one."""
    size = len(points)
    flat = points.reshape(-1, 3)
    solids, done = [], np.zeros((size - 1, size - 1), bool)
    triangles = displacement_triangles(size).reshape(size - 1, size - 1, 2, 3)
    for y in range(size - 1):
        for x in range(size - 1):
            if done[y, x]:
                continue
            height, width = _flat_rectangle(points, done, y, x)
            if height:
                done[y:y + height, x:x + width] = True
                polygons = [np.array([points[y, x], points[y + height, x], points[y + height, x + width], points[y, x + width]])]
            else:
                polygons = [flat[t] for t in triangles[y, x]]
            solids += [s for s in (_slab(p[::-1], surface) for p in polygons) if s]
    return solids


def _flat_rectangle(points, done, y, x):
    """How many rows and columns from here on form one flat convex rectangle of the grid."""
    limit_y, limit_x = done.shape
    if not _is_flat(points[y:y + 2, x:x + 2]):
        return 0, 0
    height = width = 1
    while True:
        wider = x + width < limit_x and not done[y:y + height, x + width].any() and \
            _is_flat(points[y:y + height + 1, x:x + width + 2])
        if wider:
            width += 1
        taller = y + height < limit_y and not done[y + height, x:x + width].any() and \
            _is_flat(points[y:y + height + 2, x:x + width + 1])
        if taller:
            height += 1
        if not wider and not taller:
            return height, width


def _is_flat(patch):
    a, b, c, d = patch[0, 0], patch[-1, 0], patch[-1, -1], patch[0, -1]
    n = np.cross(b - a, c - a) + np.cross(c - a, d - a)
    length = np.linalg.norm(n)
    if length < 1e-3:
        return False
    n /= length
    if np.abs((patch - a) @ n).max() > FLAT:
        return False
    # Points on the border have to lie on straight lines between the corners.
    for side in (patch[0], patch[-1], patch[:, 0], patch[:, -1]):
        along = side[-1] - side[0]
        if np.linalg.norm(np.cross(side - side[0], along), axis=1).max() > FLAT * max(np.linalg.norm(along), 1e-9):
            return False
    ring = [a, b, c, d]
    return all(np.cross(ring[(i + 1) % 4] - ring[i], ring[(i + 2) % 4] - ring[(i + 1) % 4]) @ n > 1e-3 for i in range(4)) or \
        all(np.cross(ring[(i + 1) % 4] - ring[i], ring[(i + 2) % 4] - ring[(i + 1) % 4]) @ n < -1e-3 for i in range(4))


def _slab(polygon, surface):
    """A thin solid behind a polygon whose corners run counter-clockwise for someone who looks at its front."""
    n = np.cross(polygon[1] - polygon[0], polygon[2] - polygon[0])
    if len(polygon) == 4:
        n = n + np.cross(polygon[2] - polygon[0], polygon[3] - polygon[0])
    length = np.linalg.norm(n)
    if length < 1e-2:
        return None
    n = n / length
    top = float((polygon @ n).max())
    sides = np.cross(np.roll(polygon, -1, axis=0) - polygon, n)
    sides /= np.linalg.norm(sides, axis=1, keepdims=True)
    normals = np.vstack([n, -n, sides])
    dists = np.concatenate([[top, DISPLACEMENT_DEPTH - top], (sides * polygon).sum(axis=1)])
    return normals, dists, surface


def opaque_blocks(game_map, inset=0.5):
    """(corners, triangles) of everything in the world that light does not pass, a little smaller than it is.

    The drawn surfaces are sheets. What lies behind them keeps light out of the cracks between them, and the
    inset keeps it from touching them. Light comes through a block that shows the sky.
    """
    for brush in game_map.brushes_of(0):
        normals, dists, sides = game_map.brush_planes(brush)
        info = game_map.texinfo[sides["texinfo"][sides["texinfo"] >= 0]]
        if not int(game_map.brushes[brush]["contents"]) & source.SOLID or (info["flags"] & source.SURF_SKY).any():
            continue
        planes = tidy(normals, dists - inset)
        if planes:
            points, faces = corners(*planes)
            yield points, np.array([(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)])


def model_solids(game_map, model, offset, surface_of, contents=source.PLAYER_SOLID):
    """The solids of a brush model. Brushes with none of `contents` are left out."""
    found = []
    for brush in game_map.brushes_of(model):
        if contents and not int(game_map.brushes[brush]["contents"]) & contents:
            continue
        solid = brush_solid(game_map, brush, surface_of)
        if solid:
            found.append(moved(solid, offset))
    return found
