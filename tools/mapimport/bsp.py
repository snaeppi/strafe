"""Reads a compiled Source map (.bsp): versions 19 to 21, and 25 of Strata Source with its wider structs.

Written from the public description of the format: https://developer.valvesoftware.com/wiki/BSP_(Source).
Everything comes back as numpy arrays with the format's own names. What the file says is data only, so
every offset and index is checked before it is used.
"""

import io
import lzma
import re
import struct
import zipfile

import numpy as np

ENTITIES, PLANES, TEXDATA, VERTEXES, VISIBILITY, NODES, TEXINFO, FACES, LIGHTING = 0, 1, 2, 3, 4, 5, 6, 7, 8
LEAFS, EDGES, SURFEDGES, MODELS, WORLDLIGHTS, LEAFFACES, LEAFBRUSHES = 10, 12, 13, 14, 15, 16, 17
BRUSHES, BRUSHSIDES, DISPINFO, VERTNORMALS, VERTNORMALINDICES, DISP_VERTS = 18, 19, 26, 30, 31, 33
GAME_LUMP, PRIMITIVES, PRIMVERTS, PRIMINDICES, PAKFILE, CUBEMAPS = 35, 37, 38, 39, 40, 42
TEXDATA_STRING_DATA, TEXDATA_STRING_TABLE, OVERLAYS, DISP_TRIS, LIGHTING_HDR, WORLDLIGHTS_HDR = 43, 44, 45, 48, 53, 54
FACES_HDR = 58

# Contents of brushes and leaves that matter to a player.
SOLID, WINDOW, GRATE, MOVEABLE, PLAYERCLIP, MONSTERCLIP = 0x1, 0x2, 0x8, 0x4000, 0x10000, 0x20000
WATER, LADDER = 0x20, 0x20000000
PLAYER_SOLID = SOLID | WINDOW | GRATE | MOVEABLE | PLAYERCLIP

# Flags of a texinfo.
SURF_SKY2D, SURF_SKY, SURF_WARP, SURF_TRANS, SURF_TRIGGER, SURF_NODRAW = 0x2, 0x4, 0x8, 0x10, 0x40, 0x80
SURF_HINT, SURF_SKIP, SURF_NOLIGHT, SURF_BUMPLIGHT = 0x100, 0x200, 0x400, 0x800


class BadMap(Exception):
    pass


def _dt(*fields):
    return np.dtype([(name, *spec) for name, *spec in fields])


PLANE = _dt(("normal", "<f4", 3), ("dist", "<f4"), ("type", "<i4"))
TEXDATA_T = _dt(("reflectivity", "<f4", 3), ("name", "<i4"), ("width", "<i4"), ("height", "<i4"),
                ("view_width", "<i4"), ("view_height", "<i4"))
TEXINFO_T = _dt(("texture", "<f4", (2, 4)), ("lightmap", "<f4", (2, 4)), ("flags", "<i4"), ("texdata", "<i4"))
MODEL = _dt(("mins", "<f4", 3), ("maxs", "<f4", 3), ("origin", "<f4", 3), ("headnode", "<i4"),
            ("firstface", "<i4"), ("numfaces", "<i4"))
BRUSH = _dt(("firstside", "<i4"), ("numsides", "<i4"), ("contents", "<i4"))
FACE = _dt(("planenum", "<u2"), ("side", "u1"), ("onnode", "u1"), ("firstedge", "<i4"), ("numedges", "<i2"),
           ("texinfo", "<i2"), ("dispinfo", "<i2"), ("fog", "<i2"), ("styles", "u1", 4), ("lightofs", "<i4"),
           ("area", "<f4"), ("lm_mins", "<i4", 2), ("lm_size", "<i4", 2), ("origface", "<i4"),
           ("numprims", "<u2"), ("firstprim", "<u2"), ("smoothing", "<u4"))
FACE_25 = _dt(("planenum", "<u4"), ("side", "u1"), ("onnode", "u1"), ("pad", "u1", 2), ("firstedge", "<i4"),
              ("numedges", "<i4"), ("texinfo", "<i4"), ("dispinfo", "<i4"), ("fog", "<i4"), ("styles", "u1", 4),
              ("lightofs", "<i4"), ("area", "<f4"), ("lm_mins", "<i4", 2), ("lm_size", "<i4", 2),
              ("origface", "<i4"), ("numprims", "<u4"), ("firstprim", "<u4"), ("smoothing", "<u4"))
SIDE = _dt(("planenum", "<u2"), ("texinfo", "<i2"), ("dispinfo", "<i2"), ("bevel", "u1"), ("thin", "u1"))
SIDE_25 = _dt(("planenum", "<u4"), ("texinfo", "<i4"), ("dispinfo", "<i4"), ("bevel", "u1"), ("thin", "u1"),
              ("pad", "u1", 2))
NODE = _dt(("planenum", "<i4"), ("children", "<i4", 2), ("mins", "<i2", 3), ("maxs", "<i2", 3),
           ("firstface", "<u2"), ("numfaces", "<u2"), ("area", "<i2"), ("pad", "<i2"))
NODE_25 = _dt(("planenum", "<i4"), ("children", "<i4", 2), ("mins", "<f4", 3), ("maxs", "<f4", 3),
              ("firstface", "<u4"), ("numfaces", "<u4"), ("area", "<i4"))
LEAF = _dt(("contents", "<i4"), ("cluster", "<i2"), ("area", "<i2"), ("mins", "<i2", 3), ("maxs", "<i2", 3),
           ("firstleafface", "<u2"), ("numleaffaces", "<u2"), ("firstleafbrush", "<u2"),
           ("numleafbrushes", "<u2"), ("water", "<i2"), ("pad", "<i2"))
LEAF_V0 = np.dtype(LEAF.descr[:-1] + [("ambient", "u1", 24), ("pad", "<i2")])
LEAF_25 = _dt(("contents", "<i4"), ("cluster", "<i4"), ("area", "<i4"), ("mins", "<f4", 3), ("maxs", "<f4", 3),
              ("firstleafface", "<u4"), ("numleaffaces", "<u4"), ("firstleafbrush", "<u4"),
              ("numleafbrushes", "<u4"), ("water", "<i4"))
DISP_VERT = _dt(("vector", "<f4", 3), ("dist", "<f4"), ("alpha", "<f4"))
WORLDLIGHT = _dt(("origin", "<f4", 3), ("intensity", "<f4", 3), ("normal", "<f4", 3), ("cluster", "<i4"),
                 ("type", "<i4"), ("style", "<i4"), ("stopdot", "<f4"), ("stopdot2", "<f4"), ("exponent", "<f4"),
                 ("radius", "<f4"), ("constant", "<f4"), ("linear", "<f4"), ("quadratic", "<f4"),
                 ("flags", "<i4"), ("texinfo", "<i4"), ("owner", "<i4"))
WORLDLIGHT_1 = np.dtype(WORLDLIGHT.descr[:3] + [("shadow", "<f4", 3)] + WORLDLIGHT.descr[3:])
PRIMITIVE = _dt(("type", "u1"), ("pad", "u1"), ("firstindex", "<u2"), ("indexcount", "<u2"), ("firstvert", "<u2"),
                ("vertcount", "<u2"))
PRIMITIVE_25 = _dt(("type", "u1"), ("pad", "u1", 3), ("firstindex", "<u4"), ("indexcount", "<u4"),
                   ("firstvert", "<u4"), ("vertcount", "<u4"))
OVERLAY = _dt(("id", "<i4"), ("texinfo", "<i2"), ("facecount", "<u2"), ("faces", "<i4", 64), ("u", "<f4", 2),
              ("v", "<f4", 2), ("uvpoints", "<f4", (4, 3)), ("origin", "<f4", 3), ("normal", "<f4", 3))
OVERLAY_25 = np.dtype([("id", "<i4"), ("texinfo", "<i4")] + [("facecount", "<u4")] + OVERLAY.descr[3:])


def unpack(data):
    """The bytes of a lump, which may be packed with LZMA behind a header of Valve's own."""
    if data[:4] != b"LZMA":
        return data
    size, packed = struct.unpack_from("<II", data, 4)
    if size > 1 << 30:
        raise BadMap("a lump claims to be larger than 1 GB")
    # The size is not in the place where the format wants it, so it is left open and the output is limited.
    try:
        out = lzma.LZMADecompressor(lzma.FORMAT_ALONE).decompress(data[12:17] + b"\xff" * 8 + data[17:17 + packed], size)
    except lzma.LZMAError:
        out = b""
    if len(out) != size:
        raise BadMap("a packed lump is damaged")
    return out


class Bsp:
    def __init__(self, data):
        magic, self.version = struct.unpack_from("<4si", data, 0) if len(data) >= 1036 else (b"", 0)
        if magic != b"VBSP" or self.version not in (19, 20, 21, 25):
            raise BadMap(f"not a Source map this converter knows (version {self.version})")
        self._lumps, self._versions = [], []
        for i in range(64):
            offset, length, version, _ = struct.unpack_from("<iiiI", data, 8 + 16 * i)
            if offset < 0 or length < 0 or offset + length > len(data):
                raise BadMap(f"lump {i} lies outside the file")
            self._lumps.append(data[offset:offset + length])
            self._versions.append(version)
        self._whole = data
        wide = self.version == 25
        self.wide = wide
        read = self._array
        self.planes = read(PLANES, PLANE)
        self.vertexes = read(VERTEXES, np.dtype(("<f4", 3)))
        self.edges = read(EDGES, np.dtype(("<u4" if wide else "<u2", 2))).astype(np.int64)
        self.surfedges = read(SURFEDGES, np.dtype("<i4"))
        self.texdata = read(TEXDATA, TEXDATA_T)
        self.texinfo = read(TEXINFO, TEXINFO_T)
        self.models = read(MODELS, MODEL)
        self.brushes = read(BRUSHES, BRUSH)
        self.sides = read(BRUSHSIDES, SIDE_25 if wide else SIDE)
        self.nodes = read(NODES, NODE_25 if wide else NODE)
        self.leafs = read(LEAFS, LEAF_25 if wide else LEAF_V0 if self._versions[LEAFS] == 0 else LEAF)
        self.leafbrushes = read(LEAFBRUSHES, np.dtype("<u4" if wide else "<u2")).astype(np.int64)
        self.leaffaces = read(LEAFFACES, np.dtype("<u4" if wide else "<u2")).astype(np.int64)
        self.primitives = read(PRIMITIVES, PRIMITIVE_25 if wide else PRIMITIVE)
        self.primindices = read(PRIMINDICES, np.dtype("<u4" if wide else "<u2")).astype(np.int64)
        self.disp_verts = read(DISP_VERTS, DISP_VERT)
        # HDR light has more range. A map without it has only the older kind.
        self.hdr = len(self.lump(LIGHTING_HDR)) > 0
        self.faces = read(FACES_HDR if self.hdr and self._lumps[FACES_HDR] else FACES, FACE_25 if wide else FACE)
        self.lighting = np.frombuffer(self.lump(LIGHTING_HDR if self.hdr else LIGHTING), np.uint8)
        lights = LIGHTING_HDR if self.hdr else LIGHTING
        self.light_version = self._versions[lights]
        self.dispinfo = self._displacements()
        self.names = self._texture_names()
        self._check()

    def lump(self, index):
        return unpack(self._lumps[index])

    def _array(self, index, dtype):
        data = self.lump(index)
        if len(data) % dtype.itemsize:
            raise BadMap(f"lump {index} is {len(data)} bytes, not a multiple of {dtype.itemsize}")
        return np.frombuffer(data, dtype)

    def _displacements(self):
        """Start corner, first vertex, flags, power, contents and face of every displacement."""
        data = self.lump(DISPINFO)
        size = 232 if self.wide else 176
        if len(data) % size:
            raise BadMap("the displacements have an unknown layout")
        out = []
        for at in range(0, len(data), size):
            x, y, z, first, _, power, flags, _, contents = struct.unpack_from("<3fiiiIfi", data, at)
            face, = struct.unpack_from("<I" if self.wide else "<H", data, at + 36)
            if not 1 <= power <= 4:
                raise BadMap("a displacement has an impossible size")
            out.append(((x, y, z), first, flags, power, contents, face))
        return out

    def _texture_names(self):
        table = self._array(TEXDATA_STRING_TABLE, np.dtype("<i4"))
        text = self.lump(TEXDATA_STRING_DATA)
        names = []
        if len(self.texdata) and not 0 <= self.texdata["name"].min() <= self.texdata["name"].max() < len(table):
            raise BadMap("textures without a name")
        for at in table[self.texdata["name"]] if len(self.texdata) else ():
            end = text.find(b"\0", at)
            names.append(text[at:end].decode("latin1").replace("\\", "/").lower())
        return names

    def _check(self):
        def inside(what, first, count, size):
            first, count = np.asarray(first, np.int64), np.asarray(count, np.int64)
            if len(first) and (first.min() < 0 or count.min() < 0 or (first + count).max() > size):
                raise BadMap(f"{what} point past the end of their list")
        inside("faces", self.faces["firstedge"], self.faces["numedges"], len(self.surfedges))
        inside("faces", self.faces["planenum"], np.zeros(len(self.faces)), len(self.planes))
        inside("faces", np.maximum(self.faces["texinfo"], 0), np.ones(len(self.faces)), len(self.texinfo))
        inside("texinfos", self.texinfo["texdata"], np.ones(len(self.texinfo)), len(self.texdata))
        inside("brushes", self.brushes["firstside"], self.brushes["numsides"], len(self.sides))
        inside("brush sides", self.sides["planenum"], np.ones(len(self.sides)), len(self.planes))
        inside("models", self.models["firstface"], self.models["numfaces"], len(self.faces))
        inside("leaves", self.leafs["firstleafbrush"], self.leafs["numleafbrushes"], len(self.leafbrushes))
        inside("edges", np.abs(self.surfedges), np.ones(len(self.surfedges)), len(self.edges))
        inside("edges", self.edges.ravel(), np.ones(self.edges.size), len(self.vertexes))
        for _, first, _, power, _, face in self.dispinfo:
            inside("displacements", [first], [((1 << power) + 1) ** 2], len(self.disp_verts))
            inside("displacements", [face], [1], len(self.faces))

    # ---- Entities and files ----

    def entities(self):
        """One dict per entity. A key that occurs more than once, as outputs do, is under `outputs`."""
        text = self.lump(ENTITIES).decode("latin1").rstrip("\0")
        found = []
        for block in re.findall(r"\{([^{}]*)\}", text):
            pairs = [(k.lower(), v) for k, v in re.findall(r'"([^"]*)"\s+"([^"]*)"', block)]
            entity = dict(reversed(pairs))
            entity["outputs"] = [(k, re.split("[\x1b,]", v)) for k, v in pairs if re.match("on[a-z]", k) and
                                 re.search("[\x1b,]", v)]
            found.append(entity)
        return found

    def files(self):
        """The files packed into the map, by lower-case path."""
        out = {}
        with zipfile.ZipFile(io.BytesIO(self.lump(PAKFILE))) as archive:
            for item in archive.infolist():
                if item.file_size < 1 << 28:
                    try:
                        out[item.filename.replace("\\", "/").lower()] = archive.read(item)
                    except NotImplementedError:
                        out[item.filename.replace("\\", "/").lower()] = _lzma_member(archive, item)
        return out

    def game_lumps(self):
        """{id: (version, bytes)}"""
        data = self.lump(GAME_LUMP)
        count, = struct.unpack_from("<i", data, 0) if len(data) >= 4 else (0,)
        entries = [struct.unpack_from("<4sHHii", data, 4 + 16 * i) for i in range(min(count, 64))]
        out = {}
        for i, (tag, flags, version, offset, length) in enumerate(entries):
            if flags & 1:  # packed. The length is that of the unpacked bytes
                later = [e[3] for e in entries[i + 1:] if e[3] > offset]
                length = (min(later) if later else len(self._whole)) - offset
            if offset < 0 or length < 0 or offset + length > len(self._whole):
                continue
            out[tag[::-1].decode("latin1")] = (version, unpack(self._whole[offset:offset + length]))
        return out

    # ---- Geometry ----

    def polygon(self, face):
        """Corners of a face, counter-clockwise for someone who looks at its front."""
        f = self.faces[face]
        run = self.surfedges[f["firstedge"]:f["firstedge"] + f["numedges"]]
        ids = np.where(run >= 0, self.edges[np.abs(run), 0], self.edges[np.abs(run), 1])
        return self.vertexes[ids][::-1].astype(np.float64)

    def normal(self, face):
        # The number is of the plane that looks to the front. `side` only repeats whether it is odd.
        return self.planes[self.faces[face]["planenum"]]["normal"].astype(np.float64)

    def brushes_of(self, model):
        """Numbers of the brushes under a model's part of the tree."""
        found, stack = set(), [int(self.models[model]["headnode"])]
        while stack:
            node = stack.pop()
            if node >= 0:
                stack.extend(int(c) for c in self.nodes[node]["children"])
                continue
            leaf = self.leafs[-1 - node]
            first = int(leaf["firstleafbrush"])
            found.update(int(b) for b in self.leafbrushes[first:first + int(leaf["numleafbrushes"])])
        return sorted(found)

    def brush_planes(self, brush, bevels=False):
        """(normals, distances) of a brush's own faces, or with the planes the compiler added."""
        b = self.brushes[brush]
        sides = self.sides[b["firstside"]:b["firstside"] + b["numsides"]]
        if not bevels:
            sides = sides[sides["bevel"] == 0]
        planes = self.planes[sides["planenum"]]
        return planes["normal"].astype(np.float64), planes["dist"].astype(np.float64), sides


def _lzma_member(archive, item):
    """Zip members packed with LZMA, whose size field Python's zipfile wants to see."""
    archive.fp.seek(item.header_offset)
    head = archive.fp.read(30)
    name, extra = struct.unpack_from("<HH", head, 26)
    archive.fp.seek(item.header_offset + 30 + name + extra)
    data = archive.fp.read(item.compress_size)
    size, = struct.unpack_from("<H", data, 2)
    return lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[
        lzma._decode_filter_properties(lzma.FILTER_LZMA1, data[4:4 + size])]).decompress(data[4 + size:], item.file_size)
