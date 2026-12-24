"""Small exact-enough geometry on plain tuples: vectors, convex polygons and convex solids.

Polygons are counter-clockwise seen from outside. A plane is (normal, distance), and a point is
outside when dot(normal, p) > distance.
"""

import math

EPS = 0.02  # units. Contact tolerance, below the 1/32 unit the simulation keeps from surfaces.


def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def length(a): return math.sqrt(dot(a, a))
def lerp(a, b, t): return tuple(x + (y - x) * t for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(a):
    size = length(a)
    if size < 1e-12:
        raise ValueError("zero-length vector")
    return mul(a, 1 / size)


def mean(points):
    n = len(points)
    return tuple(sum(p[i] for p in points) / n for i in range(3))


def newell(polygon):
    """Area-weighted normal, twice the polygon's area in length."""
    n = (0.0, 0.0, 0.0)
    origin = polygon[0]
    for i in range(1, len(polygon) - 1):
        n = add(n, cross(sub(polygon[i], origin), sub(polygon[i + 1], origin)))
    return n


def area(polygon):
    return length(newell(polygon)) / 2


def plane_of(polygon):
    n = unit(newell(polygon))
    return n, max(dot(n, p) for p in polygon)


def bounds(points):
    return (tuple(min(p[i] for p in points) for i in range(3)),
            tuple(max(p[i] for p in points) for i in range(3)))


def frame(normal):
    """World-aligned texture axes (u to the right, v up the surface) seen from outside."""
    if abs(normal[2]) > 0.999:
        u = (1.0, 0.0, 0.0)
    else:
        u = unit(cross((0.0, 0.0, 1.0), normal))
    return u, unit(cross(normal, u))


def split(polygon, normal, distance):
    """(outside part, inside part) of a convex polygon. Either may be None."""
    side = [dot(normal, p) - distance for p in polygon]
    if max(side) <= 1e-6:
        return None, polygon
    if min(side) >= -1e-6:
        return polygon, None
    outside, inside = [], []
    for i, p in enumerate(polygon):
        j = (i + 1) % len(polygon)
        if side[i] >= 0:
            outside.append(p)
        if side[i] <= 0:
            inside.append(p)
        if side[i] * side[j] < 0:
            cut = lerp(p, polygon[j], side[i] / (side[i] - side[j]))
            outside.append(cut)
            inside.append(cut)
    return (outside if len(outside) > 2 else None), (inside if len(inside) > 2 else None)


def subtract(polygon, planes):
    """Convex fragments of the polygon outside the convex solid, untouched if they do not meet."""
    fragments, rest = [], polygon
    for normal, distance in planes:
        outside, rest = split(rest, normal, distance)
        if rest is None:
            return [polygon]
        if outside:
            fragments.append(outside)
    return fragments


def clip_segment(a, b, planes):
    """Parameter interval of the segment a-b inside the convex solid, or None."""
    t0, t1 = 0.0, 1.0
    for normal, distance in planes:
        da, db = dot(normal, a) - distance, dot(normal, b) - distance
        if da > 0 and db > 0:
            return None
        if da > 0:
            t0 = max(t0, da / (da - db))
        elif db > 0:
            t1 = min(t1, da / (da - db))
    return (t0, t1) if t0 < t1 else None


def inside(point, planes, margin=0.0):
    return all(dot(n, point) <= d + margin for n, d in planes)


def hull_faces(points, tolerance=0.01):
    """Polygons of the convex hull, coplanar triangles merged. For small point sets."""
    unique = []
    for p in points:
        p = tuple(float(c) for c in p)
        if all(length(sub(p, q)) > tolerance for q in unique):
            unique.append(p)
    points, faces, seen = unique, [], []
    count = len(points)
    for i in range(count):
        for j in range(i + 1, count):
            for k in range(j + 1, count):
                n = cross(sub(points[j], points[i]), sub(points[k], points[i]))
                size = length(n)
                if size < 1e-6:
                    continue
                n = mul(n, 1 / size)
                side = [dot(n, sub(p, points[i])) for p in points]
                if max(side) > tolerance:
                    if min(side) < -tolerance:
                        continue
                    n, side = mul(n, -1), [-s for s in side]
                on = frozenset(m for m, s in enumerate(side) if s > -tolerance)
                if on in seen:
                    continue
                seen.append(on)
                faces.append(_sorted_loop([points[m] for m in on], n))
    if len(faces) < 4:
        raise ValueError("points do not span a solid")
    return faces


def _sorted_loop(points, normal):
    """Hull of coplanar points, counter-clockwise around the normal, without collinear points."""
    u, v = frame(normal)
    flat = sorted((dot(p, u), dot(p, v), p) for p in points)

    def chain(sequence):
        out = []
        for q in sequence:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (q[1] - out[-2][1]) -
                                    (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0])) <= 1e-6:
                out.pop()
            out.append(q)
        return out[:-1]
    return [q[2] for q in chain(flat) + chain(flat[::-1])]


def box_faces(lo, hi):
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    return {"top": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
            "bottom": [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],
            "-y": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            "+y": [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
            "+x": [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
            "-x": [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)]}
