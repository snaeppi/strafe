"""Turns the solids of a Map into three things that belong together:

- visible polygons with rounded edges,
- charts, the pieces of surface that get a rectangle in the lightmap,
- receivers, the exact exposed parts of each face, where the lightmap is computed.

Receivers are cut where other solids cover the face. Hidden parts therefore never get baked black,
and the lightmap next to a wall holds only light that arrives in front of the wall.
"""

import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from geom import (EPS, add, area, bounds, clip_segment, cross, dot, frame, length, lerp, mean, mul,
                  newell, plane_of, sub, subtract, unit)

ROUND_ANGLE = math.cos(math.radians(25))  # flatter edges stay sharp
MAX_CHART = 1900                          # texels


@dataclass
class Polygon:
    points: list
    corners: list      # per point: (uv, chart uv, normal, tangent)
    material: str
    chart: int         # -1: takes no lightmap
    solid: int


@dataclass
class Chart:
    lm: float
    faces: list = field(default_factory=list)      # (solid number, Surface)
    receivers: list = field(default_factory=list)  # (points, corners)
    lo: tuple = (0.0, 0.0)
    hi: tuple = (0.0, 0.0)


class Surface:
    """A face with its texture mapping. at(p) gives the vertex data of any point on it."""

    def __init__(self, face):
        self.face = face
        self.points = face.points
        self.normal = unit(newell(face.points))
        self.axes = frame(self.normal)
        self.flat = [(dot(p, self.axes[0]), dot(p, self.axes[1])) for p in face.points]
        self.chart = -1

    def at(self, p):
        face = self.face
        if face.uvs is None:
            u, v = self.axes
            place = (dot(p, u), dot(p, v))
            if face.along and abs(self.normal[2]) > 0.999:
                u, v = face.along, cross(self.normal, face.along)
            if face.turn:
                u, v = v, mul(u, -1)
            d = sub(p, face.origin)
            return (dot(d, u), dot(d, v)), place, self.normal, u
        if p in self.points:
            k = self.points.index(p)
            normal = unit(face.normals[k])
            tangent = face.tangents[k]
            return face.uvs[k], face.uvs[k], normal, \
                unit(sub(tangent, mul(normal, dot(tangent, normal))))
        weights = self._weights((dot(p, self.axes[0]), dot(p, self.axes[1])))
        def mix(values):
            return tuple(sum(w * value[k] for w, value in zip(weights, values))
                         for k in range(len(values[0])))
        uv, normal = mix(face.uvs), unit(mix(face.normals))
        tangent = mix(face.tangents)
        return uv, uv, normal, unit(sub(tangent, mul(normal, dot(tangent, normal))))

    def _weights(self, q):
        """Bilinear weights inside a quad, barycentric in any other polygon."""
        f = self.flat
        if len(f) == 4:
            s = t = 0.5
            for _ in range(8):
                x, y, xs, ys, xt, yt = self._bilinear(s, t)
                det = xs * yt - xt * ys
                ds = ((q[0] - x) * yt - (q[1] - y) * xt) / det
                dt = ((q[1] - y) * xs - (q[0] - x) * ys) / det
                s, t = s + ds, t + dt
                if abs(ds) + abs(dt) < 1e-9:
                    break
            return (1 - s) * (1 - t), s * (1 - t), s * t, (1 - s) * t
        best = None
        for i in range(1, len(f) - 1):
            a, b, c = f[0], f[i], f[i + 1]
            det = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            wb = ((q[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (q[1] - a[1])) / det
            wc = ((b[0] - a[0]) * (q[1] - a[1]) - (q[0] - a[0]) * (b[1] - a[1])) / det
            low = min(1 - wb - wc, wb, wc)
            if best is None or low > best[0]:
                best = low, i, wb, wc
        weights = [0.0] * len(f)
        _, i, weights[i], weights[i + 1] = best
        weights[0] = 1 - weights[i] - weights[i + 1]
        return weights

    def _bilinear(self, s, t):
        a, b, c, d = self.flat
        w = ((1 - s) * (1 - t), s * (1 - t), s * t, (1 - s) * t)
        x, y = (sum(k * p[i] for k, p in zip(w, self.flat)) for i in (0, 1))
        xs, ys = ((1 - t) * (b[i] - a[i]) + t * (c[i] - d[i]) for i in (0, 1))
        xt, yt = ((1 - s) * (d[i] - a[i]) + s * (c[i] - b[i]) for i in (0, 1))
        return x, y, xs, ys, xt, yt

    def cells(self, quad):
        """Splits a tapered or twisted quad until textures on two flat triangles look straight."""
        if self.face.uvs is None or self.face.rough or len(quad) != 4:
            return [quad]
        a, b, c, d = quad
        across = math.ceil(length(sub(add(a, c), add(b, d))))
        if across <= 1:
            return [quad]
        long_ab = length(sub(b, a)) > length(sub(d, a))
        nx, ny = (1, min(across, 24)) if long_ab else (min(across, 24), 1)
        def point(i, j):
            return lerp(lerp(a, b, i / nx), lerp(d, c, i / nx), j / ny)
        return [[point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)]
                for i in range(nx) for j in range(ny)]


def neighbours(solids):
    """For every solid, the opaque closed solids whose bounding boxes touch it."""
    lo, hi = (np.array([bounds(s.corners)[k] for s in solids]) for k in (0, 1))
    blocks = np.array([bool(s.planes) and s.kind != "clip" and not s.see_through for s in solids])
    result = []
    for i in range(len(solids)):
        touch = blocks & np.all((lo <= hi[i] + 0.1) & (hi >= lo[i] - 0.1), axis=1)
        touch[i] = False
        result.append(np.flatnonzero(touch).tolist())
    return result


def exposed(polygon, owner, near, solids, planes):
    """Convex pieces of the polygon that no other solid covers. Where two solids share a surface
    with the same orientation the later one owns it."""
    normal, distance = plane_of(polygon)
    pieces = [polygon]
    for other in near:
        shared = any(dot(n, normal) > 0.9999 and abs(d - distance) < EPS for n, d in planes[other])
        if shared and other < owner:
            continue
        cutter = [(n, d) if shared and dot(n, normal) < 0.9999 else (n, d + EPS)
                  for n, d in planes[other]]
        lo, hi = bounds(solids[other].corners)
        kept = []
        for piece in pieces:
            a, b = bounds(piece)
            apart = any(a[k] > hi[k] + EPS or b[k] < lo[k] - EPS for k in range(3))
            kept += [piece] if apart else subtract(piece, cutter)
        pieces = kept
    return [p for p in pieces if area(p) > 1e-3]


# ---- Rounded edges ----

class Rounded:
    """Visible polygons of one closed convex solid."""

    def __init__(self, solid, number, surfaces, covered, near, planes):
        self.solid, self.number, self.surfaces, self.covered = solid, number, surfaces, covered
        self.near, self.planes = near, planes
        self.out = []
        self.ids, self.at = {}, []
        self.loops = [[self._vertex(p) for p in s.points] for s in surfaces]
        self.edges = {}  # (from, to) -> face on its left
        for f, loop in enumerate(self.loops):
            for a, b in zip(loop, loop[1:] + loop[:1]):
                self.edges[a, b] = f
        self.width = solid.bevel
        self.states = {}
        for (a, b), f in self.edges.items():
            if a < b and (b, a) in self.edges:
                self.states[a, b] = self._intervals(a, b, f, self.edges[b, a])
        for loop in self.loops:  # insets from both ends of an edge must not meet
            for k, b in enumerate(loop):
                a, c, d = loop[k - 1], loop[(k + 1) % len(loop)], loop[(k + 2) % len(loop)]
                used = bool(self._state(a, b)) / self._sine(a, b, c) + \
                    bool(self._state(c, d)) / self._sine(b, c, d)
                if used:
                    self.width = min(self.width, length(sub(self.at[b], self.at[c])) / (2 * used))

    def _sine(self, a, b, c):
        """Sine of the angle at b."""
        back, forth = unit(sub(self.at[a], self.at[b])), unit(sub(self.at[c], self.at[b]))
        return max(length(cross(back, forth)), 0.05)

    def _vertex(self, p):
        key = tuple(round(c * 500) for c in p)
        if key not in self.ids:
            self.ids[key] = len(self.at)
            self.at.append(p)
        return self.ids[key]

    def _intervals(self, a, b, f, g):
        """Pieces (from, to, rounded) along an edge, or None for an edge that stays sharp."""
        sf, sg = self.surfaces[f], self.surfaces[g]
        smooth = sf.face.group is not None and sf.face.group == sg.face.group
        if not self.width or smooth or dot(sf.normal, sg.normal) > ROUND_ANGLE:
            return None
        p, q = self.at[a], self.at[b]
        size = length(sub(q, p))
        touched = []
        for other in self.near:
            hit = clip_segment(p, q, [(n, d + 0.03) for n, d in self.planes[other]])
            if hit and (hit[1] - hit[0]) * size > 1:
                touched.append(hit)
        pieces, t = [], 0.0
        for start, end in sorted(touched):
            if (start - t) * size > 1:
                pieces += [(t, start, True)]
                t = start
            if end > t:
                if pieces and not pieces[-1][2]:
                    pieces[-1] = (pieces[-1][0], end, False)
                else:
                    pieces.append((t, end, False))
                t = end
        if (1 - t) * size > 1 or not pieces:
            pieces.append((t, 1.0, True))
        elif t < 1:
            pieces[-1] = (pieces[-1][0], 1.0, pieces[-1][2])
        return pieces if any(p[2] for p in pieces) else None

    def _state(self, a, b):
        pieces = self.states.get((min(a, b), max(a, b)))
        if pieces is None or a < b:
            return pieces
        return [(1 - end, 1 - start, r) for start, end, r in reversed(pieces)]

    def _inset(self, f, k):
        """Corner k of face f moved inwards by the width of its rounded edges."""
        loop = self.loops[f]
        v, before, after = loop[k], loop[k - 1], loop[(k + 1) % len(loop)]
        w0 = self.width if self._state(before, v) else 0.0
        w1 = self.width if self._state(v, after) else 0.0
        p = self.at[v]
        back, forth = unit(sub(self.at[before], p)), unit(sub(self.at[after], p))
        sine = self._sine(before, v, after)
        return add(p, add(mul(forth, w0 / sine), mul(back, w1 / sine)))

    def _depth(self, f, g):
        """Offset from the sharp edge to the middle of the rounding."""
        nf, ng = self.surfaces[f].normal, self.surfaces[g].normal
        half = unit(add(nf, ng))
        angle = math.acos(max(-1.0, min(1.0, dot(nf, ng))))
        return mul(half, -self.width * math.tan(angle / 4))

    def _emit(self, points, faces, normals=None):
        """faces: the surface each point takes its mapping from. One polygon, one chart."""
        surface = self.surfaces[faces]
        kept, data = [], []
        for i, p in enumerate(points):
            if kept and length(sub(p, kept[-1])) < 1e-4 or \
                    i == len(points) - 1 and kept and length(sub(p, kept[0])) < 1e-4:
                continue
            uv, place, normal, tangent = surface.at(p)
            if normals and normals[i]:
                normal = normals[i]
                flat = sub(tangent, mul(normal, dot(tangent, normal)))
                tangent = unit(flat) if length(flat) > 1e-3 else cross(normal, surface.normal)
            kept.append(p)
            data.append((uv, place, normal, tangent))
        if len(kept) > 2 and area(kept) > 1e-7:
            self.out.append(Polygon(kept, data, surface.face.material, surface.chart, self.number))

    def _owner(self, f, g):
        return f if not self.covered[f] or self.covered[g] else g

    def build(self):
        self.inner = [[self._inset(f, k) for k in range(len(loop))]
                      for f, loop in enumerate(self.loops)]
        for f, surface in enumerate(self.surfaces):
            if not self.covered[f]:
                for cell in surface.cells(self.inner[f]):
                    self._emit(cell, f)
        self.middles = {}
        for (a, b), pieces in self.states.items():
            if pieces:
                self._edge(a, b, pieces)
        for v in range(len(self.at)):
            self._corner(v)
        return self.out

    def _inner_at(self, f, v):
        return self.inner[f][self.loops[f].index(v)]

    def _edge(self, a, b, pieces):
        f, g = self.edges[a, b], self.edges[b, a]
        pa, pb = self.at[a], self.at[b]
        along = unit(sub(pb, pa))
        depth = self._depth(f, g)
        inward = [mul(unit(cross(self.surfaces[f].normal, along)), self.width),
                  mul(unit(cross(along, self.surfaces[g].normal)), self.width)]
        size = length(sub(pb, pa))
        def at_end(v, rounded):
            cf, cg = self._inner_at(f, v), self._inner_at(g, v)
            middle = add(pa, mul(along, dot(sub(lerp(cf, cg, 0.5), pa), along)))
            middle = add(middle, depth) if rounded else middle
            others = [h for h, loop in enumerate(self.loops) if v in loop and h not in (f, g)]
            if len(others) == 1 and rounded:
                h = self.surfaces[others[0]]
                loop = self.loops[others[0]]
                k = loop.index(v)
                flat = not self._state(loop[k - 1], v) and \
                    not self._state(v, loop[(k + 1) % len(loop)])
                slant = dot(along, h.normal)
                if flat and abs(slant) > 0.03:
                    gap = dot(sub(self.at[v], middle), h.normal) / slant
                    middle = add(middle, mul(along, gap))
            self.middles[v, min(a, b), max(a, b)] = (middle, rounded)
            return cf, middle, cg
        def between(t, rounded):
            x = lerp(pa, pb, t)
            return add(x, inward[0]), add(x, depth) if rounded else x, add(x, inward[1])
        soft = unit(add(self.surfaces[f].at(pa)[2], self.surfaces[g].at(pa)[2]))
        own_f, own_g = self._owner(f, g), self._owner(g, f)
        for i, (start, end, rounded) in enumerate(pieces):
            cf0, m0, cg0 = at_end(a, rounded) if i == 0 else between(start, rounded)
            cf1, m1, cg1 = at_end(b, rounded) if i == len(pieces) - 1 else between(end, rounded)
            nf = [soft, soft, None, None] if rounded else None
            self._emit([m0, m1, cf1, cf0], own_f,
                       nf and nf[:2] + [self.surfaces[f].at(p)[2] for p in (cf1, cf0)])
            self._emit([m1, m0, cg0, cg1], own_g,
                       nf and nf[:2] + [self.surfaces[g].at(p)[2] for p in (cg0, cg1)])
            if i:  # close the step between a rounded and a sharp stretch
                x, step = lerp(pa, pb, start), add(lerp(pa, pb, start), depth)
                facing = mul(along, 1 if rounded else -1)
                for triangle in ([cf0, x, step], [x, cg0, step]):
                    if dot(newell(triangle), facing) < 0:
                        triangle.reverse()
                    self._emit(triangle, own_f, [facing] * 3)

    def _corner(self, v):
        """Closes the gap around a vertex between the inset faces and the edge strips."""
        start = next((f for f, loop in enumerate(self.loops) if v in loop), None)
        ring, f = [], start
        while True:
            loop = self.loops[f]
            k = loop.index(v)
            before = loop[k - 1]
            ring.append((f, before))
            f = self.edges.get((v, before))
            if f is None or f == start or len(ring) > 64:
                break
        if f is None:
            return
        ends = [self.middles.get((v, min(v, o), max(v, o))) for _, o in ring]
        if not any(ends):
            return
        loop = []
        for (f, _), middle in zip(ring, ends):
            loop.append((self._inner_at(f, v), f))
            if middle:
                loop.append((middle[0], None))
        normal_at = {f: self.surfaces[f].at(self._inner_at(f, v))[2] for f, _ in ring}
        def normal(i):
            p, f = loop[i]
            if f is not None:
                return normal_at[f]
            return unit(add(normal_at[loop[i - 1][1]], normal_at[loop[(i + 1) % len(loop)][1]]))
        if all(ends) or any(e and not e[1] for e in ends):
            rounded = all(e and e[1] for e in ends)
            center = mean([p for p, f in loop if f is not None])
            pull = min(0.634, 0.48 / max(length(sub(center, self.at[v])), 1e-6))
            apex = lerp(self.at[v], center, pull) if rounded else self.at[v]
            peak = unit(tuple(sum(n[k] for n in normal_at.values()) for k in range(3)))
            for i in range(len(loop)):
                j = (i + 1) % len(loop)
                f = loop[i][1] if loop[i][1] is not None else loop[j][1]
                if f is None:
                    f = loop[i - 1][1]
                g = next((h for h, _ in ring if not self.covered[h]), f)
                self._emit([apex, loop[i][0], loop[j][0]], f if not self.covered[f] else g,
                           [peak, normal(i), normal(j)])
            return
        sharp = [f for f, _ in ring if self._inner_at(f, v) == self.at[v]]
        if sharp and self.covered[sharp[0]]:
            return
        owner = next((f for f, _ in ring if not self.covered[f]), None)
        if owner is None:
            return
        first = next((i for i, (p, f) in enumerate(loop) if f in sharp), 0)
        turned = loop[first:] + loop[:first]
        facing = self.surfaces[sharp[0]].normal if sharp else None
        for i in range(1, len(turned) - 1):
            picks = [first, (first + i) % len(loop), (first + i + 1) % len(loop)]
            self._emit([loop[k][0] for k in picks], sharp[0] if sharp else owner,
                       [facing or normal(k) for k in picks])


# ---- Whole map ----

def _outward(polygon):
    """The polygon, begun at a corner from which a fan of triangles lies on the outer fold of a twisted face,
    as the convex solid shows it. Another fan lies under that surface, where no light arrives."""
    if len(polygon) == 4:
        normal, distance = plane_of(polygon[:3])
        return polygon[1:] + polygon[:1] if dot(normal, polygon[3]) > distance + 0.004 else polygon
    # Other solids have cut it. Up to pack.LIFT under the surface the light still arrives.
    if _sunk(polygon) <= 0.05:
        return polygon
    return min((polygon[k:] + polygon[:k] for k in range(len(polygon))), key=_sunk)


def _sunk(fan):
    """How far the triangles from the first corner lie under the other corners."""
    planes = [plane_of([fan[0], b, c]) for b, c in zip(fan[1:], fan[2:]) if area([fan[0], b, c]) > 0.01]
    return max((dot(n, p) - d for n, d in planes for p in fan), default=0.0)


def build(game_map):
    """(visible polygons, charts)"""
    solids = [s for s in game_map.solids if s.kind != "clip"]
    planes = [s.planes for s in solids]
    near = neighbours(solids)
    surfaces = [[Surface(f) for f in s.faces] for s in solids]
    lit = {name: m.kind == "opaque" and not any(m.emissive) for name, m in game_map.materials.items()}
    pieces, covered = {}, []
    for i, solid in enumerate(solids):
        flags = []
        for k, surface in enumerate(surfaces[i]):
            parts = []
            if not surface.face.hidden:
                for cell in surface.cells(surface.points):
                    parts += exposed(cell, i, near[i], solids, planes)
            pieces[i, k] = parts
            flags.append(not parts)
        covered.append(flags)

    charts = _charts(solids, surfaces, covered, lit)
    for chart in charts:
        for i, k in chart.faces:
            surface = surfaces[i][k]
            for piece in pieces[i, k]:
                if solids[i].planes:
                    piece = _outward(piece)
                chart.receivers.append((piece, [surface.at(p) for p in piece]))
        places = [surfaces[i][k].at(p)[1] for i, k in chart.faces for p in surfaces[i][k].points]
        chart.lo = tuple(min(p[a] for p in places) for a in (0, 1))
        chart.hi = tuple(max(p[a] for p in places) for a in (0, 1))

    polygons = []
    for i, solid in enumerate(solids):
        if solid.planes:
            polygons += Rounded(solid, i, surfaces[i], covered[i], near[i], planes).build()
            continue
        for surface in surfaces[i]:
            for cell in surface.cells(surface.points):
                polygons.append(Polygon(cell, [surface.at(p) for p in cell], surface.face.material,
                                        surface.chart, i))
    return polygons, charts


def _charts(solids, surfaces, covered, lit):
    """Joins faces into charts: smooth groups, and coplanar faces that touch."""
    charts, flat = [], defaultdict(list)
    grouped, boxed = defaultdict(list), defaultdict(list)
    for i in range(len(solids)):
        for k, s in enumerate(surfaces[i]):
            if covered[i][k] or not lit[s.face.material] or not s.face.lm:
                continue
            if s.face.group is None:
                n = tuple(round(c, 3) + 0.0 for c in s.normal)
                d = round(dot(s.normal, s.points[0]) * 10)
                flat[n, d, s.face.lm, s.face.turn].append((i, k))
            elif isinstance(s.face.group, tuple):
                boxed[s.face.group, s.face.lm].append((i, k))
            else:
                middle = mean([(*uv, 0) for uv in s.face.uvs])
                part = [math.floor(middle[a] / (MAX_CHART * s.face.lm)) for a in (0, 1)]
                grouped[s.face.group, s.face.lm, *part].append((i, k))
    for members in grouped.values():
        charts.append(Chart(surfaces[members[0][0]][members[0][1]].face.lm, members))
    for (_, lm), members in boxed.items():
        found = [surfaces[i][k] for i, k in members]
        for joined in _touching([s.face.uvs for s in found], lm, [s.points for s in found]):
            charts.append(Chart(lm, [members[j] for j in joined]))
    for members in flat.values():
        lm = surfaces[members[0][0]][members[0][1]].face.lm
        for joined in _touching([surfaces[i][k].flat for i, k in members], lm):
            charts.append(Chart(lm, [members[j] for j in joined]))
    for number, chart in enumerate(charts):
        for i, k in chart.faces:
            surfaces[i][k].chart = number
    return charts


def _touching(polygons, lm, solid_points=None):
    """Index groups of 2D polygons that touch, as long as their common rectangle stays well used.
    With solid_points, touching means sharing an edge in space."""
    keys = solid_points and [{tuple(round(c, 2) for c in p) for p in q} for q in solid_points]
    boxes = [(min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q),
              max(p[1] for p in q)) for q in polygons]
    parent = list(range(len(polygons)))
    filled = [_area2(q) for q in polygons]
    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    corners = np.array(boxes)
    for i in range(len(polygons)):
        b = corners[i]
        close = (corners[:, 0] <= b[2] + 0.1) & (corners[:, 2] >= b[0] - 0.1) & \
                (corners[:, 1] <= b[3] + 0.1) & (corners[:, 3] >= b[1] - 0.1)
        for j in np.flatnonzero(close[:i]):
            a, c = root(i), root(int(j))
            if a == c:
                continue
            if len(keys[i] & keys[j]) < 2 if keys else _apart(polygons[i], polygons[j]):
                continue
            box = (*np.minimum(boxes[a][:2], boxes[c][:2]), *np.maximum(boxes[a][2:], boxes[c][2:]))
            w, h = box[2] - box[0], box[3] - box[1]
            if max(w, h) > MAX_CHART * lm or w * h > 1.8 * (filled[a] + filled[c]):
                continue
            parent[c], boxes[a], filled[a] = a, box, filled[a] + filled[c]
    groups = defaultdict(list)
    for i in range(len(polygons)):
        groups[root(i)].append(i)
    return groups.values()


def _area2(q):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, q[1:] + q[:1]))) / 2


def _apart(p, q):
    """True when a gap of more than 0.1 unit separates two convex polygons."""
    for a, b in ((p, q), (q, p)):
        for i, s in enumerate(a):
            e = a[(i + 1) % len(a)]
            nx, ny = e[1] - s[1], s[0] - e[0]
            size = math.hypot(nx, ny)
            if size > 1e-9 and min((r[0] - s[0]) * nx + (r[1] - s[1]) * ny for r in b) > 0.1 * size:
                return True
    return False
