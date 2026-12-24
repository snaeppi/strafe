"""Untextured test map: a floor, hop blocks and one surf ramp. Needs only plain Python.

    python3 maps/testroom/make.py [output folder]
"""

import math
import pathlib
import struct
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mapkit"))
import bmap  # noqa: E402


def sub(a, b): return tuple(x - y for x, y in zip(a, b))
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def unit(a): return tuple(x / math.sqrt(dot(a, a)) for x in a)
def bounds(points): return tuple(min(p[i] for p in points) for i in range(3)) + \
                           tuple(max(p[i] for p in points) for i in range(3))


planes, brushes, volumes, vertices, indices, draws = [], [], [], [], [], []


def solid(faces, material, surface="stone"):
    """faces: convex polygons, counter-clockwise seen from outside"""
    first_plane, first_index = len(planes), len(indices)
    for face in faces:
        n = unit(cross(sub(face[1], face[0]), sub(face[2], face[0])))
        t = unit(sub(face[1], face[0]))
        b = cross(n, t)
        planes.append({"normal": n, "distance": dot(n, face[0])})
        base = len(vertices)
        for p in face:
            d = sub(p, face[0])
            vertices.append({"position": p, "normal": n, "tangent": t + (1.0,),
                             "uv": (dot(d, t) / 64, dot(d, b) / 64), "lightmap_uv": (0, 0)})
        for i in range(1, len(face) - 1):
            indices.extend({"index": base + k} for k in (0, i, i + 1))
    brushes.append({"first_plane": first_plane, "plane_count": len(faces),
                    "surface": bmap.SURFACE[surface]})
    draws.append({"first_index": first_index, "index_count": len(indices) - first_index,
                  "material": material, "bounds": bounds([p for f in faces for p in f])})


def box_faces(lo, hi):
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    return [[(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
            [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],
            [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
            [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
            [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)]]


def ramp_faces(x0, x1, y, z_top, half_width, height):
    """Triangular prism along x: a ridge with a surfable face on both sides."""
    a, b, c = (y - half_width, z_top - height), (y + half_width, z_top - height), (y, z_top)
    p = lambda x, yz: (x, *yz)
    return [[p(x0, a), p(x1, a), p(x1, c), p(x0, c)], [p(x1, b), p(x0, b), p(x0, c), p(x1, c)],
            [p(x0, b), p(x1, b), p(x1, a), p(x0, a)], [p(x1, a), p(x1, b), p(x1, c)],
            [p(x0, b), p(x0, a), p(x0, c)]]


def volume(kind, lo, hi, stage=0, param=(0, 0, 0)):
    first = len(planes)
    for face in box_faces(lo, hi):
        n = unit(cross(sub(face[1], face[0]), sub(face[2], face[0])))
        planes.append({"normal": n, "distance": dot(n, face[0])})
    volumes.append({"first_plane": first, "plane_count": 6, "kind": bmap.VOLUME[kind],
                    "stage": stage, "param": param})


solid(box_faces((-512, -512, -32), (1024, 512, 0)), 0)
for i in range(6):  # hop blocks
    solid(box_faces((1200 + i * 220, -48, -32), (1296 + i * 220, 48, 0)), 1)
solid(box_faces((2500, -256, -32), (3000, 256, 0)), 0)
solid(ramp_faces(3100, 5100, 200, -100, 200, 300), 2, "metal")
solid(box_faces((5300, -400, -600), (6100, 800, -568)), 0)
volume("start", (-512, -512, 0), (1024, 512, 128))
volume("checkpoint", (2500, -256, 0), (3000, 256, 128), stage=1)
volume("finish", (5300, -400, -568), (6100, 800, -440))
volume("reset", (-4000, -4000, -1200), (10000, 4000, -1000))


def material(name, color, roughness, metallic=0.0):
    return {"name": name, "base_color": color + (1,), "emissive": (0, 0, 0), "roughness": roughness,
            "metallic": metallic, "normal_scale": 1, "textures": (bmap.NO_TEXTURE,) * 4}


out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build/maps/testroom")
out.mkdir(parents=True, exist_ok=True)
W, H = 64, 32
sky = b""
for row in range(H):
    up = math.cos(math.pi * (row + 0.5) / H)
    t = max(up, 0) ** 0.5
    rgb = [a + (b - a) * t for a, b in zip((0.75, 0.82, 0.9), (0.18, 0.36, 0.75))] if up > 0 \
        else [0.25, 0.24, 0.23]
    sky += struct.pack("<4e", *rgb, 1) * W
(out / "sky.rgba16f").write_bytes(sky)
sun = unit((-0.4, -0.5, 0.75))
bmap.write(out / "map.bmap", {
    "META": [{"name": "testroom", "title": "Test Room", "preset": bmap.PRESET["bhop"],
              "stage_count": 2, "bounds": bounds([v["position"] for v in vertices])}],
    "PLAN": planes, "BRSH": brushes, "VOLU": volumes,
    "SPWN": [{"origin": (-300, 0, 1), "yaw": 0}, {"origin": (2560, 0, 1), "yaw": 0}],
    "VERT": vertices, "INDX": indices, "DRAW": draws,
    "MATL": [material("floor", (0.55, 0.53, 0.5), 0.7), material("block", (0.7, 0.3, 0.12), 0.5),
             material("ramp", (0.15, 0.3, 0.5), 0.25)],
    "TEXR": [{"file": "sky.rgba16f", "width": W, "height": H, "layers": 1,
              "format": bmap.FORMAT["rgba16f"]}],
    "ENVI": [{"sun_direction": sun, "sun_angular_radius": 0.0047, "sun_radiance": (3, 2.8, 2.5),
              "exposure": 0.6, "fog_color": (0.6, 0.7, 0.85), "fog_density": 1e-5, "fog_height": 0,
              "fog_falloff": 1e-3, "water_height": -1e9, "lightmap_texture": bmap.NO_TEXTURE,
              "sky_texture": 0}],
    "PROB": [{"position": (200, 0, 200), "influence": (-600, -600, -100, 2400, 600, 800)}],
})
print("wrote", out / "map.bmap")
