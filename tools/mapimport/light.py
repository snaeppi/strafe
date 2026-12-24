"""Carries the light that a Source map stores over into our lightmap.

The compiler cuts walls and floors into many faces, each with a small grid of light values. Grids of
faces in one plane lie on one common lattice, so here they are put together again: neighbouring faces
share a chart, and the renderer's soft filter finds the true neighbours across the old cuts.
"""

import numpy as np

import bsp as source
import pack

BORDER = pack.BORDER
LARGEST = 1000  # texels along a chart


class Light:
    def __init__(self, game_map):
        self.map = game_map
        self.values = game_map.lighting[:len(game_map.lighting) // 4 * 4].reshape(-1, 4)
        self.requests = []  # (group, low corner, high corner, face, polygon on the lattice or None)
        self.groups = {}
        lit = [f for f in range(len(game_map.faces)) if game_map.faces[f]["lightofs"] >= 0][::7]
        means = [self._grid(f)[0].mean(axis=(0, 1)) for f in lit[:3000]]
        self.typical = np.median(means, axis=0) if means else np.full(3, 0.2)

    def _grid(self, face):
        """Light of a face as (kinds, rows, columns, 3): flat, and the three slanted directions if there are any."""
        f = self.map.faces[face]
        width, height = (int(v) + 1 for v in f["lm_size"])
        kinds = 4 if int(self.map.texinfo[f["texinfo"]]["flags"]) & source.SURF_BUMPLIGHT else 1
        first, size = int(f["lightofs"]) // 4, kinds * width * height
        raw = self.values[first:first + size]
        if len(raw) < size or width * height > 1 << 20:
            return np.zeros((1, max(height, 1), max(width, 1), 3))
        light = raw[:, :3] * np.exp2(raw[:, 3].astype(np.int8).astype(float))[:, None] / 255
        return light.reshape(kinds, height, width, 3)

    # ---- Faces ask for their place ----

    def face(self, face, owner=0):
        """(chart, function from positions to luxels). Chart -1 is a face without light."""
        f = self.map.faces[face]
        if f["lightofs"] < 0 or f["styles"][0] == 255:
            return -1, None
        vectors = self.map.texinfo[f["texinfo"]]["lightmap"].astype(np.float64)
        plane = self.map.planes[f["planenum"]]
        key = (owner, *np.round(plane["normal"] * 1000).astype(int), int(round(float(plane["dist"]) * 8)), int(f["side"]),
               *np.round(vectors.ravel() * 4096).astype(int))

        def luxel(points):
            return points @ vectors[:, :3].T + vectors[:, 3]
        low = f["lm_mins"].astype(int)
        chart = self._ask(key, low, low + f["lm_size"], face, luxel(self.map.polygon(face)))
        return chart, luxel

    def displacement(self, face, size):
        f = self.map.faces[face]
        if f["lightofs"] < 0 or f["styles"][0] == 255:
            return -1, None
        chart = self._ask(("displacement", face), np.zeros(2, int), f["lm_size"].astype(int), face, None)
        t = np.linspace(0, 1, size)
        rows, columns = np.meshgrid(t, t, indexing="ij")
        return chart, np.stack([columns.ravel(), rows.ravel()], axis=1) * f["lm_size"]

    def _ask(self, key, low, high, face, polygon):
        self.requests.append((key, low, high, face, polygon))
        self.groups.setdefault(key, []).append(len(self.requests) - 1)
        return len(self.requests) - 1

    # ---- Charts ----

    def finish(self, finer=1):
        """Lays out the charts, with `finer` texels per luxel. Returns (width, height, shift per request):
        texel = luxel * finer + shift, in pixels with centres at .5."""
        self.finer = finer
        self.windows = []  # (group, low, high, requests), in luxels
        for key, members in self.groups.items():
            self._split(key, members)
        boxes = np.array([(high - low) * finer + 1 + 2 * BORDER for _, low, high, _ in self.windows]).reshape(-1, 2)
        width = 256
        while True:
            placed = pack.shelves(boxes, width, 2 * width) if not len(boxes) or boxes[:, 0].max() <= width else None
            if placed:
                break
            width *= 2
            if width > 8192:
                raise source.BadMap("the lightmap does not fit into a texture")
        self.width, self.height = width, max(64, -(-placed[1] // 64) * 64)
        self.places = np.array(placed[0]).reshape(-1, 2) + BORDER
        self.shift = np.zeros((len(self.requests), 2))
        for (_, low, _, members), place in zip(self.windows, self.places):
            self.shift[members] = place - low * finer + 0.5
        return self.width, self.height, self.shift

    def _split(self, key, members):
        low = np.array([self.requests[m][1] for m in members])
        high = np.array([self.requests[m][2] for m in members])
        lo, hi = low.min(axis=0), high.max(axis=0)
        size = hi - lo + 1
        filled = (high - low + 1).prod(axis=1).sum()
        if len(members) == 1 or (size.max() <= LARGEST and size.prod() <= 1.6 * filled + 64):
            self.windows.append((key, lo, hi, members))
            return
        axis = int(np.argmax(size))
        order = np.argsort(low[:, axis] + high[:, axis], kind="stable")
        # Best where there is a gap, else in the middle.
        reach = np.maximum.accumulate(high[order, axis])[:-1]
        gaps = low[order, axis][1:] - reach
        at = int(np.argmax(gaps)) + 1 if gaps.max() > 1 else len(order) // 2
        members = np.array(members)
        self._split(key, list(members[order[:at]]))
        self._split(key, list(members[order[at:]]))

    def image(self):
        """The three layers of the lightmap with the map's own light, (3, rows, columns, 3)."""
        assert self.finer == 1
        out = np.zeros((3, self.height, self.width, 3), np.float32)
        for (key, lo, hi, _), place in zip(self.windows, self.places):
            lo, hi = lo - BORDER, hi + BORDER
            shape = (hi - lo + 1)[::-1]
            total, weight = np.zeros((3, *shape, 3)), np.zeros(shape)
            for m in self.groups[key]:
                _, low, high, face, polygon = self.requests[m]
                a, b = np.maximum(low, lo), np.minimum(high, hi)
                if (a > b).any():
                    continue
                grid = _layers(self._grid(face))[:, a[1] - low[1]:b[1] - low[1] + 1, a[0] - low[0]:b[0] - low[0] + 1]
                share = _coverage(polygon, a, b)
                at = (slice(a[1] - lo[1], b[1] - lo[1] + 1), slice(a[0] - lo[0], b[0] - lo[0] + 1))
                total[(slice(None), *at)] += grid * share[..., None]
                weight[at] += share
            known = weight > 0
            total[:, known] /= weight[known][None, :, None]
            _spread(total, known)
            x, y = place - BORDER
            out[:, y:y + shape[0], x:x + shape[1]] = total
        return out


def _layers(grid):
    """Three layers whose mean is the light on the unbent surface."""
    if len(grid) == 1:
        return np.repeat(grid, 3, axis=0)
    flat, layers = grid[0], grid[[1, 3, 2]]  # the second axis points down in Source and up here
    mean = layers.mean(axis=0)
    factor = flat / np.maximum(mean, 1e-6)
    trusted = (mean > 1e-5) & (factor < 4)
    return np.where(trusted, layers * factor, flat)


def _coverage(polygon, low, high):
    """1 for luxels on the face, next to nothing for those its grid only has because it is a rectangle."""
    x, y = np.meshgrid(np.arange(low[0], high[0] + 1), np.arange(low[1], high[1] + 1))
    if polygon is None:
        return np.ones(x.shape)
    step = np.roll(polygon, -1, axis=0) - polygon
    size = np.linalg.norm(step, axis=1)
    step, start = step[size > 1e-6] / size[size > 1e-6, None], polygon[size > 1e-6]
    side = step[:, 0, None, None] * (y - start[:, 1, None, None]) - step[:, 1, None, None] * (x - start[:, 0, None, None])
    turn = polygon[:, 0] @ np.roll(polygon[:, 1], -1) - polygon[:, 1] @ np.roll(polygon[:, 0], -1)
    inside = (side * (1 if turn > 0 else -1)).min(axis=0) > -0.6
    return np.where(inside, 1.0, 1e-4)


def _spread(image, known):
    """Fills unknown texels from their neighbours, ring by ring."""
    while not known.all() and known.any():
        total, count = np.zeros_like(image), np.zeros(known.shape)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            sy, ty = (slice(max(dy, 0), None if dy >= 0 else dy), slice(max(-dy, 0), None if dy <= 0 else -dy))
            sx, tx = (slice(max(dx, 0), None if dx >= 0 else dx), slice(max(-dx, 0), None if dx <= 0 else -dx))
            total[:, ty, tx] += image[:, sy, sx] * known[sy, sx][..., None]
            count[ty, tx] += known[sy, sx]
        new = ~known & (count > 0)
        image[:, new] = total[:, new] / count[new][None, :, None]
        known |= new
