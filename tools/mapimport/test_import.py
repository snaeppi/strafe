"""Checks the reader of community maps with small maps, textures and materials that it writes itself.

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python tools/mapimport/test_import.py
"""

import http.server
import io
import json
import lzma
import pathlib
import socketserver
import struct
import sys
import tempfile
import threading
import types
import unittest
import unittest.mock
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "mapkit")]

import numpy as np  # noqa: E402

import bsp  # noqa: E402
import convert  # noqa: E402
import light  # noqa: E402
import play  # noqa: E402
import recipes  # noqa: E402
import relight  # noqa: E402
import solid  # noqa: E402
import vmt  # noqa: E402
import vtf  # noqa: E402
import web  # noqa: E402

NO_ZONES = {"tracks": {"main": {"zones": {"segments": [], "end": {"regions": []}}}}}


def row(kind, **values):
    out = np.zeros((), kind)
    for name, value in values.items():
        out[name] = value
    return out


class Map:
    """A map with one texture. Every brush is a box or a list of planes."""

    def __init__(self, version=20):
        self.version, self.wide = version, version == 25
        self.planes, self.sides, self.brushes, self.models, self.leafs, self.leafbrushes = [], [], [], [], [], []
        self.vertexes, self.edges, self.surfedges, self.faces = [], [], [], []
        self.disps, self.disp_verts, self.entities, self.lights, self.packed = [], [], [{"classname": "worldspawn"}], b"", ()

    def plane(self, normal, dist):
        self.planes.append(row(bsp.PLANE, normal=normal, dist=dist))
        return len(self.planes) - 1

    def brush(self, low=None, high=None, contents=bsp.SOLID, extra=(), bevels=(), sky=False):
        planes = [(n, d, 0) for n, d in zip(*solid.box(low, high)[:2])] + [(*p, 0) for p in extra] + [(*p, 1) for p in bevels]
        first = len(self.sides)
        self.sides += [row(bsp.SIDE_25 if self.wide else bsp.SIDE, planenum=self.plane(n, d), bevel=b, texinfo=int(sky)) for n, d, b in planes]
        self.brushes.append(row(bsp.BRUSH, firstside=first, numsides=len(planes), contents=contents))
        return len(self.brushes) - 1

    def model(self, brushes):
        self.leafs.append(row(bsp.LEAF_25 if self.wide else bsp.LEAF, firstleafbrush=len(self.leafbrushes), numleafbrushes=len(brushes)))
        self.leafbrushes += brushes
        self.models.append(row(bsp.MODEL, headnode=-len(self.leafs), numfaces=0))
        return f"*{len(self.models) - 1}"

    def face(self, corners, normal, **more):
        """Corners counter-clockwise from the front. The file wants them the other way round."""
        first, start = len(self.surfedges), len(self.vertexes)
        self.vertexes += corners[::-1]
        for i in range(len(corners)):
            self.edges.append((start + i, start + (i + 1) % len(corners)))
            self.surfedges.append(len(self.edges) - 1)
        self.faces.append(row(bsp.FACE_25 if self.wide else bsp.FACE, planenum=self.plane(normal, np.dot(normal, corners[0])), firstedge=first,
                              numedges=len(corners), dispinfo=-1, lightofs=-1, **more))
        return len(self.faces) - 1

    def displacement(self, corners, normal, power, heights):
        face = self.face(corners, normal)
        size = 232 if self.wide else 176
        info = bytearray(size)
        struct.pack_into("<3fiiiIfi", info, 0, *corners[0], len(self.disp_verts), 0, power, 0, 0, bsp.SOLID)
        struct.pack_into("<I" if self.wide else "<H", info, 36, face)
        self.disps.append(bytes(info))
        self.disp_verts += [row(bsp.DISP_VERT, vector=normal, dist=h) for h in np.ravel(heights)]

    def write(self, change=None):
        def join(items):
            return b"".join(np.asarray(i).tobytes() for i in items)
        archive = io.BytesIO()
        zipfile.ZipFile(archive, "w").close()
        text = "".join("{\n" + "".join(f'"{k}" "{v}"\n' for k, v in e.items()) + "}\n" for e in self.entities)
        index = np.dtype("<u4" if self.wide else "<u2")
        lumps = {
            bsp.ENTITIES: text.encode() + b"\0", bsp.PLANES: join(self.planes), bsp.TEXDATA: row(bsp.TEXDATA_T, width=64, height=64).tobytes(),
            bsp.VERTEXES: np.array(self.vertexes, "<f4").tobytes(),
            bsp.TEXINFO: join(row(bsp.TEXINFO_T, lightmap=[[1 / 16, 0, 0, 0], [0, 1 / 16, 0, 0]], flags=f) for f in (0, bsp.SURF_SKY)),
            bsp.FACES: join(self.faces),
            bsp.LIGHTING: self.lights, bsp.LEAFS: join(self.leafs), bsp.EDGES: np.array(self.edges, index).tobytes(),
            bsp.SURFEDGES: np.array(self.surfedges, "<i4").tobytes(), bsp.MODELS: join(self.models),
            bsp.LEAFBRUSHES: np.array(self.leafbrushes, index).tobytes(), bsp.BRUSHES: join(self.brushes), bsp.BRUSHSIDES: join(self.sides),
            bsp.DISPINFO: b"".join(self.disps), bsp.DISP_VERTS: join(self.disp_verts), bsp.PAKFILE: archive.getvalue(),
            bsp.TEXDATA_STRING_DATA: b"dev/floor\0", bsp.TEXDATA_STRING_TABLE: struct.pack("<i", 0),
        }
        for i in self.packed:
            body = lzma.compress(lumps[i], lzma.FORMAT_ALONE)
            lumps[i] = b"LZMA" + struct.pack("<II", len(lumps[i]), len(body) - 13) + body[:5] + body[13:]
        head, body = struct.pack("<4si", b"VBSP", self.version), b""
        for i in range(64):
            data = lumps.get(i, b"")
            head += struct.pack("<iiiI", 1036 + len(body), len(data), 1 if i == bsp.LEAFS else 0, 0)
            body += data
        return head + struct.pack("<i", 0) + body

    def read(self):
        return bsp.Bsp(self.write())

    def play(self, name="bhop_test", zones=NO_ZONES):
        game_map = self.read()
        return play.Reader(game_map, game_map.files(), {"name": name, "zones": zones}).read()


def box_of(planes):
    points, _ = solid.corners(*planes[:2])
    return points.min(axis=0).round(3).tolist(), points.max(axis=0).round(3).tolist()


def holds(piece, point, slack=0.0):
    return (piece[0] @ np.asarray(point, float) <= piece[1] + slack).all()


class Solids(unittest.TestCase):
    def test_brushes_come_back_in_every_layout(self):
        for version, packed in ((20, ()), (20, (bsp.PLANES, bsp.BRUSHSIDES)), (21, ()), (25, ())):
            m = Map(version)
            m.packed = packed
            slope = (np.array([0.6, 0, 0.8]), 80.0)
            m.model([m.brush((0, 0, 0), (100, 200, 300), extra=[slope], bevels=[((0, 0, 1), 100.0)]),
                     m.brush((500, 0, 0), (600, 100, 10), contents=bsp.WATER)])
            found = m.play()
            self.assertEqual(len(found.solids), 1)  # nobody stands on water
            normals, dists, _ = found.solids[0]
            self.assertTrue(any(np.allclose(n, slope[0]) and abs(d - slope[1]) < 1e-4 for n, d in zip(normals, dists)))
            self.assertEqual(box_of(found.solids[0]), ([0, 0, 0], [100, 200, 100]))

    def test_player_clip_is_solid_and_brushes_that_are_no_obstacle_are_not(self):
        m = Map()
        m.model([m.brush((0, 0, 0), (10, 10, 10), contents=bsp.PLAYERCLIP), m.brush((20, 0, 0), (30, 10, 10), contents=bsp.MONSTERCLIP)])
        for kind, more in (("func_wall", {}), ("func_illusionary", {}), ("func_brush", {"solidity": 1}), ("func_brush", {"solidity": 2})):
            m.entities.append({"classname": kind, "model": m.model([m.brush((0, 0, 0), (1, 1, 1))]), "origin": "100 0 0", **more})
        found = m.play()
        self.assertEqual([box_of(s)[0] for s in found.solids], [[0, 0, 0], [100, 0, 0], [100, 0, 0]])

    def test_displacements_are_solid_behind_their_surface(self):
        corners = [(0, 0, 0), (128, 0, 0), (128, 128, 0), (0, 128, 0)]
        twisted = np.outer(np.arange(5), np.arange(5)) * 8
        for heights, version, count in ((twisted, 20, 32), (twisted, 25, 32), (np.zeros((5, 5)), 20, 1)):
            m = Map(version)
            m.model([])
            m.displacement(corners, (0, 0, 1), 2, heights)
            solids = m.play().solids
            self.assertEqual(len(solids), count)
            for x, y in ((40, 40), (70, 20), (100, 110)):
                # The surface lies between a point that is free and one that is not.
                column = [any(holds(s, (x + 0.01, y + 0.02, z / 8)) for s in solids) for z in range(-16, 1000)]
                top = (len(column) - 1 - column[::-1].index(True) - 16) / 8
                # A twisted cell bulges by up to 2 units over its triangles.
                self.assertAlmostEqual(top, x * y / 128 if count > 1 else 0, delta=2.1 if count > 1 else 0.13)

    def test_light_is_stopped_by_blocks_and_not_by_the_sky(self):
        m = Map()
        m.model([m.brush((0, 0, 0), (10, 20, 30)), m.brush((0, 0, 50), (10, 20, 60), sky=True),
                 m.brush((0, 0, 0), (10, 20, 30), contents=bsp.PLAYERCLIP)])
        (points, triangles), = solid.opaque_blocks(m.read())
        self.assertEqual((points.min(axis=0).tolist(), points.max(axis=0).tolist(), len(triangles)), ([0.5] * 3, [9.5, 19.5, 29.5], 12))
        a, b, c = points[triangles].transpose(1, 0, 2)
        self.assertTrue((np.einsum("ij,ij->i", np.cross(b - a, c - a), a - points.mean(axis=0)) > 0).all())  # seen from outside

    def test_faces_run_counter_clockwise_around_their_normal(self):
        m = Map()
        m.model([])
        m.face([(0, 0, 0), (64, 0, 0), (64, 64, 0), (0, 64, 0)], (0, 0, 1))
        game_map = m.read()
        p = game_map.polygon(0)
        self.assertGreater(np.cross(p[1] - p[0], p[2] - p[1]) @ game_map.normal(0), 0)


class Entities(unittest.TestCase):
    def map(self):
        m = Map()
        m.model([m.brush((-1000, -1000, -10), (1000, 1000, 0))])
        m.entities.append({"classname": "info_teleport_destination", "targetname": "There", "origin": "10 20 30", "angles": "0 90 0"})
        return m

    def test_teleports_know_where_they_lead(self):
        for mode, rule in ((None, "keep"), (1, "stop"), (2, "keep_fall"), (3, "redirect")):
            m = self.map()
            m.entities.append({"classname": "trigger_teleport", "target": "there", "model": m.model([m.brush((0, 0, 0), (50, 60, 70))]),
                               **({} if mode is None else {"velocitymode": mode})})
            found = m.play()
            volume, = found.volumes
            self.assertEqual((volume.kind, volume.target, box_of(volume.planes)), ("reset", 1, ([0, 0, 0], [50, 60, 70])))
            self.assertEqual(found.teleports, [play.Teleport((10, 20, 30), 90, rule, turns_view=True)])
            self.assertEqual(len(found.solids), 1)

    def test_teleports_nobody_can_use_are_named_and_left_out(self):
        m = self.map()
        brush = m.model([m.brush((0, 0, 0), (50, 60, 70))])
        m.entities += [{"classname": "filter_activator_name", "targetname": "chosen", "filtername": "someone"},
                       {"classname": "trigger_teleport", "target": "there", "model": brush, "filtername": "chosen"},
                       {"classname": "trigger_teleport", "target": "nowhere", "model": brush},
                       {"classname": "trigger_teleport", "target": "there", "model": brush, "startdisabled": 1}]
        found = m.play()
        self.assertEqual((found.volumes, len(found.notes)), ([], 3))

    def test_hop_blocks_send_back_who_stays(self):
        m = self.map()
        m.entities.append({"classname": "func_bhop", "target": "there", "model": m.model([m.brush((0, 0, 0), (64, 64, 16))])})
        found = m.play()
        self.assertEqual(len(found.solids), 2)
        self.assertEqual([(v.kind, v.param[0], box_of(v.planes)) for v in found.volumes], [("linger", 0.25, ([0, 0, 15], [64, 64, 18]))])

    def test_pushes_point_where_the_map_says(self):
        m = self.map()
        m.entities.append({"classname": "trigger_push", "pushdir": "-90 0 0", "speed": 300, "model": m.model([m.brush((0, 0, 0), (64, 64, 16))])})
        volume, = m.play().volumes
        np.testing.assert_allclose(volume.param, (0, 0, 300), atol=1e-9)

    def test_portals_open_the_wall_they_stand_in(self):
        m = Map()
        m.model([m.brush((0, -500, 0), (200, 500, 500)), m.brush((2000, -500, 0), (2200, 500, 500))])
        for name, partner, at, yaw in (("a", "b", "0 0 100", 180), ("b", "a", "2200 0 100", 0)):
            m.entities.append({"classname": "linked_portal_door", "targetname": name, "partnername": partner, "origin": at, "angles": f"0 {yaw} 0",
                               "width": 50, "height": 100, "startactive": 1})
        found = m.play()
        warps = [v for v in found.volumes if v.kind == "warp"]
        self.assertEqual(len(warps), 2)
        self.assertFalse(any(holds(s, (60, 0, 100)) for s in found.solids))
        self.assertTrue(any(holds(s, (60, 60, 100)) for s in found.solids))
        first = found.teleports[warps[0].target - 1]
        self.assertEqual((first.from_, first.origin, first.yaw), ((0, 0, 100), (2200, 0, 100), 0))

    def test_zones_become_the_timer(self):
        def region(x, **more):
            return {"points": [[x, 0], [x + 100, 0], [x + 100, 100], [x, 100]], "bottom": 0, "height": 50, **more}
        m = self.map()
        zones = {"maxVelocity": 0, "tracks": {"main": {"zones": {
            "segments": [{"name": "One", "limitStartGroundSpeed": True, "checkpoints": [{"regions": [region(0, teleDestTargetname="there")]},
                                                                                        {"regions": [region(300)]}]},
                         {"name": "Two", "checkpoints": [{"regions": [region(600)]}]}],
            "end": {"regions": [region(900)]}}}}}
        found = m.play(zones=zones)
        self.assertEqual([(v.kind, v.stage) for v in found.volumes],
                         [("start", 0), ("speed_limit", 0), ("checkpoint", 1), ("checkpoint", 2), ("finish", 0)])
        self.assertEqual(found.stage_names, [("One", "stage"), ("One", "checkpoint"), ("Two", "stage")])
        self.assertEqual(found.spawns, [((10, 20, 30), 90), ((350, 50, 1), 0), ((650, 50, 1), 0)])
        self.assertEqual(found.max_velocity, 1e6)
        self.assertEqual(m.play("surf_test").max_velocity, 3500)


class Damage(unittest.TestCase):
    def test_damaged_maps_are_refused_with_a_reason(self):
        m = Map()
        m.model([m.brush((0, 0, 0), (100, 200, 300))])
        m.face([(0, 0, 0), (64, 0, 0), (64, 64, 0)], (0, 0, 1))
        good = m.write()
        bsp.Bsp(good)
        table = {i: struct.unpack_from("<ii", good, 8 + 16 * i) for i in range(64)}

        def changed(lump, at, form, value):
            data = bytearray(good)
            struct.pack_into(form, data, table[lump][0] + at, value)
            return bytes(data)
        bad = {"empty": b"", "another file": b"PK\3\4" + good[4:], "another version": good[:4] + struct.pack("<i", 7) + good[8:],
               "cut off": good[:-200], "a brush with sides past the end": changed(bsp.BRUSHES, 4, "<i", 1000),
               "a side without a plane": changed(bsp.BRUSHSIDES, 0, "<H", 60000), "an edge without a corner": changed(bsp.EDGES, 4, "<H", 999),
               "a face with a negative start": changed(bsp.FACES, 4, "<i", -5)}
        for what, data in bad.items():
            with self.subTest(what), self.assertRaises(bsp.BadMap):
                bsp.Bsp(data)

    def test_no_damaged_byte_gives_another_error(self):
        m = Map()
        m.model([m.brush((0, 0, 0), (100, 200, 300))])
        m.displacement([(0, 0, 0), (128, 0, 0), (128, 128, 0), (0, 128, 0)], (0, 0, 1), 2, np.ones((5, 5)))
        good = m.write()
        random = np.random.default_rng(3)
        for _ in range(3000):
            data = bytearray(good)
            data[int(random.integers(len(data)))] = int(random.integers(256))
            try:
                bsp.Bsp(bytes(data))
            except bsp.BadMap:
                pass


class Light(unittest.TestCase):
    def test_luxels_keep_their_value_and_place(self):
        m = Map()
        m.model([])
        # 5 x 3 luxels, 16 units apart, brighter to the right: 255 * 2^e / 255.
        m.lights = b"".join(struct.pack("<3Bb", 255, 0, 128, x - 2) for _ in range(3) for x in range(5))
        corners = [(0, 0, 0), (64, 0, 0), (64, 32, 0), (0, 32, 0)]
        face = m.face(corners, (0, 0, 1), lm_mins=(0, 0), lm_size=(4, 2), styles=(0, 255, 255, 255))
        m.faces[face]["lightofs"] = 0
        lights = light.Light(m.read())
        chart, luxel = lights.face(face)
        width, height, shift = lights.finish()
        picture = lights.image()
        self.assertEqual(picture.shape, (3, height, width, 3))
        for x, value in ((0, 0.25), (2, 1.0), (4, 4.0)):
            column, line = (luxel(np.array([[x * 16.0, 16.0, 0]]))[0] + shift[chart] - 0.5).round().astype(int)
            np.testing.assert_allclose(picture[:, line, column].mean(axis=0), np.array([1, 0, 128 / 255]) * value, rtol=0.02, atol=1e-3)

    def test_stored_light_sources(self):
        m = Map()
        m.model([])
        sun = row(bsp.WORLDLIGHT, type=3, intensity=(2, 1, 0.5), normal=(0, 0, -1))
        lamp = row(bsp.WORLDLIGHT, type=1, intensity=(1e4, 2e4, 3e4), origin=(1, 2, 3), quadratic=1)
        game_map = m.read()
        game_map._lumps[bsp.WORLDLIGHTS] = sun.tobytes() + lamp.tobytes()
        found = relight.sources(game_map)
        self.assertEqual((found.sun, found.sun_direction[2]), ((2, 1, 0.5), 1))
        self.assertEqual((found.lamps[0].position, found.lamps[0].color), ((1, 2, 3), (1, 2, 3)))


class Pictures(unittest.TestCase):
    @staticmethod
    def file(code, width, height, body, mips=1):
        head = struct.pack("<4s3I2HI2Hxxxx3fxxxxfiBi2B", b"VTF\0", 7, 2, 80, width, height, 0, 1, 0, 0.5, 0.5, 0.5, 1, code, mips, -1, 0, 0)
        return head.ljust(80, b"\0") + body

    def test_plain_pixels(self):
        for code, stored in ((0, (10, 20, 30, 40)), (12, (30, 20, 10, 40)), (11, (40, 10, 20, 30))):
            picture = vtf.Texture(self.file(code, 2, 2, bytes(stored) * 4))
            self.assertEqual(picture.pixels[1, 1].tolist(), [10, 20, 30, 40])
        self.assertEqual(vtf.Texture(self.file(3, 2, 2, bytes((3, 2, 1)) * 4)).pixels[0, 0, :3].tolist(), [1, 2, 3])

    def test_block_pictures(self):
        # Red and blue at the ends. The first row uses all four colours of the block, the rest the first one.
        block = struct.pack("<HH4B", 0xF800, 0x001F, 0b11100100, 0, 0, 0)
        for code, body in ((13, block), (15, struct.pack("<BB6B", 200, 0, 0, 0, 0, 0, 0, 0) + block)):
            pixels = vtf.Texture(self.file(code, 4, 4, body)).pixels
            self.assertEqual(pixels[0, :, 0].tolist(), [255, 0, 170, 85])
            self.assertEqual(pixels[0, :, 2].tolist(), [0, 255, 85, 170])
            self.assertEqual(pixels[3, 3, :3].tolist(), [255, 0, 0])
        self.assertEqual(pixels[2, 2, 3], 200)

    def test_the_largest_mip_is_the_last(self):
        body = bytes((9, 9, 9, 9)) + bytes((7, 7, 7, 7)) * 4
        self.assertEqual(vtf.Texture(self.file(0, 2, 2, body, mips=2)).pixels[0, 0].tolist(), [7, 7, 7, 7])

    def test_cut_off_pictures_are_refused(self):
        for data in (b"", b"VTF\0", self.file(0, 64, 64, b"123"), self.file(99, 4, 4, b"")):
            with self.assertRaises(vtf.BadTexture):
                vtf.Texture(data)

    def test_materials_build_on_each_other(self):
        files = {"materials/a.vmt": b'"LightmappedGeneric" // comment\n{ $basetexture "x\\Y" "$alpha" .5 }',
                 "materials/b.vmt": b'patch { include "materials/a.vmt" replace { "$alpha" 1 } }'}
        shader, body = vmt.load(files, "b")
        self.assertEqual(shader.lower(), "lightmappedgeneric")
        self.assertEqual(vmt.number(body["$alpha"]), 1)
        self.assertEqual(body["$basetexture"].lower().replace("\\", "/"), "x/y")
        loop = {"materials/c.vmt": b'patch { include "materials/c.vmt" }'}
        vmt.load(loop, "c")


class Downloads(unittest.TestCase):
    def test_a_missing_page_is_an_error_and_a_busy_server_is_asked_again(self):
        asked = []

        class Server(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                code = 404 if self.path == "/missing" else 503 if len(asked) < 2 else 200
                self.send_response(code)
                self.end_headers()
                self.wfile.write(b"here" if code == 200 else b"")

            def log_message(self, *_):
                pass

        server = socketserver.TCPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        address = f"http://127.0.0.1:{server.server_address[1]}"
        with self.assertRaises(web.Unreachable):
            web.get(address + "/busy")  # only https
        self.assertEqual(asked, [])
        with unittest.mock.patch.object(web, "PROTOCOLS", "=http"), unittest.mock.patch.object(web.time, "sleep"):
            self.assertEqual(web.get(address + "/busy"), b"here")
            self.assertEqual(asked, ["/busy", "/busy"])
            with self.assertRaises(web.Unreachable) as caught:
                web.get(address + "/missing")
        self.assertEqual(caught.exception.status, 404)
        self.assertEqual(asked[2:], ["/missing"])
        server.shutdown()
        server.server_close()


class Facts(unittest.TestCase):
    def test_the_info_names_people_stages_and_difficulty(self):
        about = {"name": "surf_test", "info": {"description": "Two ramps", "creationDate": "2020-02-03T10:00:00Z"}, "tier": 3, "sha1": "0", "source": "here",
                 "credits": [{"name": "Ada", "role": 0}, {"name": "Bo", "role": 2}]}
        found = types.SimpleNamespace(stage_names=[("Red", "stage"), ("Middle", "checkpoint")], spawns=[((0, 0, 1), 90), ((5, 0, 1), 0)], solids=[])
        with tempfile.TemporaryDirectory() as folder:
            convert.write_info(pathlib.Path(folder), about, found, ["one thing"], recipes.Recipe("Test"))
            info = json.loads((pathlib.Path(folder) / "info.json").read_text())
        self.assertEqual((info["title"], info["tier"], info["created"], info["differences"]), ("Test", 3, "2020-02-03", ["one thing"]))
        self.assertEqual((info["authors"], info["testers"]), (["Ada"], ["Bo"]))
        self.assertEqual(info["stages"], [{"name": "Red", "kind": "stage"}, {"name": "Middle", "kind": "checkpoint"}])
        self.assertEqual(info["view"], [0, 0, 65, 90, 8])

    def test_the_picture_does_not_show_a_wall(self):
        eye = np.array([0, 0, 64.0])
        ahead, behind = solid.box((100, -900, 0), (120, 900, 200)), solid.box((-2000, -900, 0), (-1990, 900, 200))
        sides = [solid.box((-2000, y, 0), (120, y + 10, 200)) for y in (-300, 300)]
        self.assertEqual(convert.open_view([ahead, behind, *sides], eye, 0), 180)
        self.assertEqual(convert.open_view([behind, *sides], eye, 0), 0)
        overhead = solid.box((100, -900, 100), (120, 900, 200))
        self.assertEqual(convert.open_view([overhead, behind, *sides], eye, 0), 0)


if __name__ == "__main__":
    unittest.main(argv=["test_import"])
