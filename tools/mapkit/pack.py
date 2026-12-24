"""Lays charts out in the lightmap and turns polygons into triangle arrays."""

import math

import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

from geom import area

BORDER = 3         # texels around every chart, because the renderer filters bicubically
MAX_ATLAS = 4096
LIFT = 0.04        # units between a surface and the points where its light is computed
INSIDE = 0.02      # texels between a chart's edge and its outermost texel centres


class Atlas:
    """Chart rectangles. Texel centres lie on the chart's edges, so that light is sampled at the
    same places on both sides of a seam and filtering never reads the border."""

    def __init__(self, charts, coarse=1.0):
        lo = np.array([c.lo for c in charts], float).reshape(-1, 2)
        hi = np.array([c.hi for c in charts], float).reshape(-1, 2)
        density = np.array([c.lm for c in charts], float).reshape(-1, 1)
        self.lo, self.span = lo, np.maximum(hi - lo, 1e-6)
        self.thinned = 1.0
        while True:
            texels = density * coarse * self.thinned
            self.size = np.maximum(np.ceil(self.span / texels - 1e-3).astype(int) + 1, 2)
            fits = self._layout(BORDER)
            if fits:
                self.position, self.turned, self.width, self.height = fits
                return
            self.thinned *= 1.1

    def _layout(self, border):
        turned = self.size[:, 1] > self.size[:, 0]
        boxes = np.where(turned[:, None], self.size[:, ::-1], self.size) + 2 * border
        width = 128
        while width <= MAX_ATLAS:
            if len(boxes) == 0 or boxes[:, 0].max() <= width:
                placed = shelves(boxes, width)
                if placed and placed[1] <= width:
                    height = min(math.ceil(placed[1] / 64) * 64, width)
                    return np.array(placed[0]).reshape(-1, 2) + border, turned, width, height
            width *= 2
        return None

    def spread_layout(self, border):
        """The same charts further apart, for filters that look beyond a chart's edge."""
        width = max(self.width, int((self.size.max(1) + 2 * border).max()))
        turned = self.turned
        boxes = np.where(turned[:, None], self.size[:, ::-1], self.size) + 2 * border
        placed, height = shelves(boxes, width, limit=None)
        return np.array(placed) + border, width, height

    def boxes(self):
        """Charts as (x, y, w, h) in texels."""
        size = np.where(self.turned[:, None], self.size[:, ::-1], self.size)
        return np.hstack([self.position, size])

    def texels(self, chart, place):
        """Pixel coordinates (centres at .5, y down) of chart positions. Chart -1 is the black
        corner."""
        t = (place - self.lo[chart]) / self.span[chart]
        t = 0.5 - INSIDE + t * (self.size[chart] - 1 + 2 * INSIDE)
        t = np.where(self.turned[chart][:, None], t[:, ::-1], t)
        return np.where((chart < 0)[:, None], 1.0, t + self.position[chart])


def shelves(boxes, width, limit=MAX_ATLAS):
    """Packs boxes into rows, tallest first. Starts with a reserved 4 x 4 corner."""
    order = np.lexsort((-boxes[:, 0], -boxes[:, 1]))
    rows, top = [], 4  # row: [y, height, used width]
    placed = [None] * len(boxes)
    for i in order:
        w, h = int(boxes[i, 0]), int(boxes[i, 1])
        row = next((r for r in rows if r[2] + w <= width), None)
        if row is None:
            row = [top, h, 0]
            rows.append(row)
            top += h
            if limit and top > limit:
                return None
        placed[i] = (row[2], row[0])
        row[2] += w
    return placed, top


# ---- Triangles ----

class Triangles:
    """Corner arrays, three rows per triangle."""

    def __init__(self, position, normal, tangent, uv, place, chart, material, solid):
        self.position = np.array(position, np.float64).reshape(-1, 3)
        self.normal = _unit(np.array(normal, np.float64).reshape(-1, 3))
        tangent = np.array(tangent, np.float64).reshape(-1, 3)
        along = (tangent * self.normal).sum(1, keepdims=True)
        self.tangent = _unit(tangent - self.normal * along)
        self.uv = np.array(uv, np.float64).reshape(-1, 2)
        self.place = np.array(place, np.float64).reshape(-1, 2)
        self.chart = np.array(chart, np.int64)
        self.material = np.array(material, np.int32)
        self.solid = np.array(solid, np.int32)


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)


def visible(polygons, material_names):
    """Triangles of the visible polygons, with vertices welded and T-junctions closed."""
    index = {name: i for i, name in enumerate(material_names)}
    _close_seams(polygons)
    rows = ([], [], [], [], [], [], [], [])
    for q in polygons:
        corners = [(p, *c) for p, c in zip(q.points, q.corners)]
        for triangle in _fan(corners):
            for p, uv, place, normal, tangent in triangle:
                for column, value in zip(rows, (p, normal, tangent, uv, place, q.chart,
                                                index[q.material], q.solid)):
                    column.append(value)
    return Triangles(*rows)


def receivers(charts, atlas):
    """Triangles of the exact exposed surfaces. Material is unused."""
    rows = ([], [], [], [], [], [], [], [])
    def store(number, corners):
        for p, uv, place, normal, tangent in corners:
            for column, value in zip(rows, (p, normal, tangent, uv, place, number, 0, 0)):
                column.append(value)
    for number, chart in enumerate(charts):
        reached = False
        for points, corners in chart.receivers:
            data = [(p, *c) for p, c in zip(points, corners)]
            reached = reached or _covers_centre(atlas, number, [c[2] for c in data])
            for i in range(1, len(data) - 1):
                store(number, (data[0], data[i], data[i + 1]))
        if not reached and chart.receivers:
            store(number, _stand_in(atlas, number, chart))
    return Triangles(*rows)


def _covers_centre(atlas, number, places):
    """Whether a texel centre lies inside the polygon."""
    q = atlas.texels(np.full(len(places), number), np.array(places)) - 0.5
    lo, hi = np.ceil(q.min(0)).astype(int), np.floor(q.max(0)).astype(int)
    if ((hi - lo) > 6).all():
        return True
    if (hi < lo).any():
        return False
    x, y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
    step = np.roll(q, -1, 0) - q
    side = step[:, 0, None] * (y.ravel()[None] - q[:, 1, None]) - \
        step[:, 1, None] * (x.ravel()[None] - q[:, 0, None])
    return bool(((side > 0).all(0) | (side < 0).all(0)).any())


def _stand_in(atlas, number, chart):
    """A sliver between texel centres still needs one lit texel: a triangle around the nearest
    centre, holding the middle of the sliver."""
    points, corners = max(chart.receivers, key=lambda r: area(r[0]))
    middle = _blend([(p, *c) for p, c in zip(points, corners)])
    at = atlas.texels(np.array([number]), np.array([middle[2]]))[0]
    centre = np.floor(at - atlas.position[number])
    size = atlas.size[number][::-1] if atlas.turned[number] else atlas.size[number]
    centre = np.clip(centre, 0, size - 1) + 0.5
    if atlas.turned[number]:
        centre = centre[::-1]
    out = []
    for k, (dx, dy) in enumerate(((-0.4, -0.4), (0.8, -0.4), (-0.4, 0.8))):
        t = (centre + [dx, dy] - 0.5 + INSIDE) / (atlas.size[number] - 1 + 2 * INSIDE)
        place = tuple(atlas.lo[number] + t * atlas.span[number])
        near = tuple(m + (p - m) * 0.2 for m, p in zip(middle[0], points[k]))
        out.append((near, middle[1], place, middle[3], middle[4]))
    return out


def _blend(corners):
    n = len(corners)
    return tuple(tuple(sum(c[k][a] for c in corners) / n for a in range(len(corners[0][k])))
                 for k in range(5))


def _fan(corners):
    """Triangles of a convex polygon. Points on straight edges get a fan from the middle."""
    if len(corners) == 3:
        return [corners]
    straight = False
    for i in range(len(corners)):
        a, b, c = (Vector(corners[i - k][0]) for k in (2, 1, 0))
        turn = (b - a).cross(c - b).length
        straight = straight or turn < 1e-4 * max((b - a).length * (c - b).length, 1e-9)
    if not straight:
        return [[corners[0], corners[i], corners[i + 1]] for i in range(1, len(corners) - 1)]
    middle = _blend(corners)
    return [[middle, corners[i - 1], corners[i]] for i in range(len(corners))]


def _close_seams(polygons):
    """Welds corners closer than 0.03 units and adds every corner that lies on another polygon's
    edge to that edge. Otherwise pixels between them could show what is behind."""
    ids, points = {}, []
    for q in polygons:
        for p in q.points:
            key = tuple(round(c * 1000) for c in p)
            if key not in ids:
                ids[key] = len(points)
                points.append(p)
    tree = KDTree(len(points))
    for i, p in enumerate(points):
        tree.insert(p, i)
    tree.balance()
    target = list(range(len(points)))
    for i, p in enumerate(points):
        if target[i] == i:
            for _, j, _ in tree.find_range(p, 0.03):
                if j > i and target[j] == j:
                    target[j] = i
    found = {}
    for q in polygons:
        loop = [target[ids[tuple(round(c * 1000) for c in p)]] for p in q.points]
        q.points = [points[i] for i in loop]
        out_points, out_corners = [], []
        for k, a in enumerate(loop):
            b = loop[(k + 1) % len(loop)]
            out_points.append(points[a])
            out_corners.append(q.corners[k])
            if a == b:
                continue
            key = (min(a, b), max(a, b))
            if key not in found:
                found[key] = _between(points, tree, target, *key)
            between = found[key] if a < b else [(1 - t, i) for t, i in reversed(found[key])]
            nxt = q.corners[(k + 1) % len(loop)]
            for t, i in between:
                out_points.append(points[i])
                out_corners.append(tuple(tuple(x + (y - x) * t for x, y in zip(u, v))
                                         for u, v in zip(q.corners[k], nxt)))
        keep = [k for k in range(len(out_points)) if out_points[k] != out_points[k - 1]]
        q.points, q.corners = [out_points[k] for k in keep], [out_corners[k] for k in keep]


def _between(points, tree, target, a, b):
    """Corners on the open segment a-b as (fraction, id)."""
    p, q = Vector(points[a]), Vector(points[b])
    d = q - p
    size = d.length
    if size < 0.1:
        return []
    count = max(1, math.ceil(size / 64))
    radius = size / count / 2 + 0.05
    hits = {}
    for i in range(count):
        for _, j, _ in tree.find_range(p + d * ((i + 0.5) / count), radius):
            j = target[j]
            if j in (a, b) or j in hits:
                continue
            v = Vector(points[j]) - p
            t = v.dot(d) / (size * size)
            if 0.03 < t * size < size - 0.03 and (v - d * t).length < 0.02:
                hits[j] = t
    return sorted((t, j) for j, t in hits.items())


# ---- Draws ----

def draws(triangles, limit=12000, extent=2048.0):
    """Triangle groups with one material each, split where they are large or spread out."""
    corners = triangles.position.reshape(-1, 3, 3)
    material = triangles.material[::3]
    out = []
    for m in np.unique(material):
        stack = [np.flatnonzero(material == m)]
        while stack:
            group = stack.pop()
            middle = corners[group].mean(1)
            spread = middle.max(0) - middle.min(0)
            axis = int(spread.argmax())
            if len(group) <= limit and (spread[axis] <= extent or len(group) <= 1000):
                out.append((int(m), group))
                continue
            order = np.argsort(middle[:, axis], kind="stable")
            half = len(group) // 2
            stack += [group[order[:half]], group[order[half:]]]
    return out


def indexed(columns):
    """(unique rows, index of each input row), rows compared bit by bit."""
    data = np.hstack([c.astype(np.float32) for c in columns]) + 0.0
    view = np.ascontiguousarray(data).view(np.dtype((np.void, data.shape[1] * 4))).ravel()
    _, first, inverse = np.unique(view, return_index=True, return_inverse=True)
    rank = np.argsort(np.argsort(first))
    return data[np.sort(first)], rank[inverse]
