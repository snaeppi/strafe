"""Where things are in the tree of a Source map, and what can be seen from where."""

import struct

import numpy as np

import bsp as source


class Sight:
    def __init__(self, game_map):
        self.map = game_map
        self.pvs = _visible(game_map.lump(source.VISIBILITY))
        count = len(self.pvs) if self.pvs is not None else int(game_map.leafs["cluster"].max()) + 1
        self.count = count
        # Leaves of a cluster lie in one area. The upper bits are flags.
        area = game_map.leafs["area"].astype(np.int64) & (0x1FFFF if game_map.wide else 0x1FF)
        self.area_of = np.full(max(count, 1), -1)
        inside = (game_map.leafs["cluster"] >= 0) & (game_map.leafs["cluster"] < count)
        self.area_of[game_map.leafs["cluster"][inside]] = area[inside]
        self._leaf_area = area
        self._faces = {}
        for leaf in np.flatnonzero(inside):
            l = game_map.leafs[leaf]
            for f in game_map.leaffaces[int(l["firstleafface"]):int(l["firstleafface"]) + int(l["numleaffaces"])]:
                self._faces.setdefault(int(f), set()).add(int(l["cluster"]))

    def leaf_at(self, point):
        at = int(self.map.models[0]["headnode"])
        while at >= 0:
            node = self.map.nodes[at]
            plane = self.map.planes[node["planenum"]]
            at = int(node["children"][0 if plane["normal"] @ point >= plane["dist"] else 1])
        return -1 - at

    def room(self, eye, farthest=6000.0):
        """Box around the open space at a point: as far as the median of some rays goes in each direction."""
        low, high = np.zeros(3), np.zeros(3)
        for axis in range(3):
            for sign, out in ((-1, low), (1, high)):
                reach = []
                for a in (-0.35, 0, 0.35):
                    for b in (-0.35, 0, 0.35):
                        ray = np.roll([float(sign), a, b], axis)
                        reach.append(self._reach(eye, ray, farthest))
                out[axis] = sign * max(float(np.median(reach)), 32)
        return (*(eye + low), *(eye + high))

    def _reach(self, eye, ray, farthest):
        """How far a ray gets through open leaves."""
        def go(at, near, far):
            while at >= 0:
                node = self.map.nodes[at]
                plane = self.map.planes[node["planenum"]]
                start = plane["normal"] @ (eye + ray * near) - plane["dist"]
                end = plane["normal"] @ (eye + ray * far) - plane["dist"]
                if (start >= 0) == (end >= 0):
                    at = int(node["children"][0 if start >= 0 else 1])
                    continue
                middle = near + (far - near) * start / (start - end)
                side = 0 if start >= 0 else 1
                hit = go(int(node["children"][side]), near, middle)
                if hit is not None:
                    return hit
                at, near = int(node["children"][1 - side]), middle
            return near if int(self.map.leafs[-1 - at]["contents"]) & 1 else None
        hit = go(int(self.map.models[0]["headnode"]), 0.0, farthest)
        return farthest if hit is None else hit

    def area_at(self, point):
        return int(self._leaf_area[self.leaf_at(point)])

    def of_face(self, face):
        return np.array(sorted(self._faces.get(face, ())), np.int64)

    def of_box(self, lo, hi):
        """Clusters that a box touches."""
        found, stack = set(), [int(self.map.models[0]["headnode"])]
        middle, half = (lo + hi) / 2, (hi - lo) / 2
        while stack:
            at = stack.pop()
            if at < 0:
                cluster = int(self.map.leafs[-1 - at]["cluster"])
                if 0 <= cluster < self.count:
                    found.add(cluster)
                continue
            node = self.map.nodes[at]
            plane = self.map.planes[node["planenum"]]
            distance = plane["normal"] @ middle - plane["dist"]
            reach = np.abs(plane["normal"]) @ half
            if distance >= -reach:
                stack.append(int(node["children"][0]))
            if distance <= reach:
                stack.append(int(node["children"][1]))
        return np.array(sorted(found), np.int64)

    def nodes(self):
        """The tree with children after their parents, as bmap.h wants it, or None if nothing is known."""
        if self.pvs is None:
            return None
        out, stack = [], [(int(self.map.models[0]["headnode"]), None, 0)]
        while stack:
            at, parent, side = stack.pop()
            if at >= 0:
                node = self.map.nodes[at]
                plane = self.map.planes[node["planenum"]]
                name = len(out)
                out.append([*map(float, plane["normal"]), float(plane["dist"]), 0, 0])
                stack += [(int(node["children"][1]), name, 1), (int(node["children"][0]), name, 0)]
            else:
                cluster = int(self.map.leafs[-1 - at]["cluster"])
                name = -2 - cluster if 0 <= cluster < self.count else -1
            if parent is not None:
                out[parent][4 + side] = name
        return out

    def seen(self, draws):
        """Bits per cluster and draw. draws: for each its clusters, or None if it is always drawn."""
        words = (len(draws) + 31) // 32
        bits = np.zeros((self.count, words * 32), bool)
        for i, clusters in enumerate(draws):
            bits[:, i] = True if clusters is None or not len(clusters) else self.pvs[:, clusters].any(axis=1)
        return np.packbits(bits, axis=1, bitorder="little").tobytes()


def _visible(data):
    """What each cluster sees, as a square of truth values."""
    if len(data) < 4:
        return None
    count, = struct.unpack_from("<i", data, 0)
    if not 0 < count < 1 << 17 or len(data) < 4 + 8 * count:
        return None
    starts = np.frombuffer(data, "<i4", 2 * count, 4).reshape(-1, 2)[:, 0]
    size = (count + 7) // 8
    out = np.zeros((count, size), np.uint8)
    for i in range(count):
        at, k = int(starts[i]), 0
        while k < size:
            if not 0 <= at < len(data) or (not data[at] and at + 1 >= len(data)):
                raise source.BadMap("the visibility data is damaged")
            if data[at]:
                out[i, k] = data[at]
                at, k = at + 1, k + 1
            else:  # a run of zeros
                k += data[at + 1]
                at += 2
    return np.unpackbits(out, axis=1, bitorder="little")[:, :count].astype(bool)
