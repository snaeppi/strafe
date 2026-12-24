"""Builds one map. Runs inside Blender, started by tools/build_maps.sh.

    blender -b --factory-startup --python build.py -- <map> [--draft] [--reference [camera ...]]
"""

import argparse
import hashlib
import json
import pathlib
import runpy
import sys
import time
import traceback

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import bake  # noqa: E402
import check  # noqa: E402
import export  # noqa: E402
import mesh  # noqa: E402
import pack  # noqa: E402
import sky  # noqa: E402
import textures  # noqa: E402
from mapkit import Map, MapError  # noqa: E402

BAKE_CACHE = ROOT / "build/cache/bake"
FINAL, DRAFT = {"samples": 1024, "coarse": 1.0}, {"samples": 256, "coarse": 2.0}


def load(name):
    script = ROOT / "maps" / name / "map.py"
    found = [v for v in runpy.run_path(str(script)).values() if isinstance(v, Map)]
    if len(found) != 1:
        raise MapError(f"{script} must create exactly one Map, found {len(found)}")
    if found[0].name != name:
        raise MapError(f"{script}: the Map is called '{found[0].name}', the folder '{name}'")
    return found[0]


def add_water(game_map, polygons):
    water = game_map.water_settings
    if not water:
        return
    up, right = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)
    columns, rows = (max(1, round((water.hi[k] - water.lo[k]) / 1024)) for k in (0, 1))
    xs = np.linspace(water.lo[0], water.hi[0], columns + 1).tolist()
    ys = np.linspace(water.lo[1], water.hi[1], rows + 1).tolist()
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            points = [(x, y, float(water.z)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            polygons.append(mesh.Polygon(points, [((x, y), (0.0, 0.0), up, right)
                                                  for x, y, _ in points], water.material, -1, -1))


def bake_key(triangles, receivers, atlas, materials, game_map, facts, settings):
    digest = hashlib.sha256()
    for t in (triangles, receivers):
        for part in (t.position, t.normal, t.tangent, t.uv, t.place, t.chart, t.material):
            digest.update(part.tobytes())
    digest.update(atlas.position.tobytes())
    digest.update(repr([(m.texture and textures.key(m.texture), m.color, m.emissive, m.roughness,
                         m.metallic, m.tile, m.kind) for m in materials]).encode())
    digest.update(repr((game_map.lamps, facts, settings, game_map.sky_settings)).encode())
    digest.update((HERE / "bake.py").read_bytes())
    return digest.hexdigest()[:16]


def build(options):
    begin = time.time()
    def log(message):
        bake.log(f"[{time.time() - begin:5.1f} s] {message}")
    settings = DRAFT if options.draft else FINAL
    game_map = load(options.map)
    check.script(game_map)
    polygons, charts = mesh.build(game_map)
    add_water(game_map, polygons)
    names = sorted({p.material for p in polygons})
    triangles = pack.visible(polygons, names)
    atlas = pack.Atlas(charts, settings["coarse"])
    receivers = pack.receivers(charts, atlas)
    log(f"{len(game_map.solids)} solids, {len(triangles.position) // 3} triangles, "
        f"{len(charts)} charts, lightmap {atlas.width} x {atlas.height}"
        + (f", {atlas.thinned:.2f} x coarser to fit" if atlas.thinned > 1 else ""))
    check.collision(game_map, triangles)
    check.islands(atlas)
    check.overlaps(charts, atlas, [s for s in game_map.solids if s.kind != "clip"])

    materials = [game_map.materials[n] for n in names]
    painted = {m.texture: textures.build(m.texture) for m in materials if m.texture}
    sky_file, facts = sky.build(game_map.sky_settings)
    panorama = sky.small(sky_file, facts)

    key = bake_key(triangles, receivers, atlas, materials, game_map, facts, settings)
    stored = BAKE_CACHE / f"{game_map.name}-{key}.npz"
    if stored.exists():
        data = np.load(stored)
        lightmap, valid = data["lightmap"].astype(np.float32), data["valid"]
        log("lightmap unchanged")
    else:
        log(f"baking {settings['samples']} samples")
        scene = bake.Scene(game_map, triangles, names, painted, panorama, facts)
        layers = scene.bake(receivers, atlas, settings["samples"], log)
        lightmap, valid = bake.finish(layers, atlas)
        BAKE_CACHE.mkdir(parents=True, exist_ok=True)
        for old in BAKE_CACHE.glob(f"{game_map.name}-*.npz"):
            old.unlink()
        np.savez(stored, lightmap=lightmap.astype(np.float16), valid=valid)
        log("lightmap finished")

    folder = ROOT / "build/maps" / game_map.name
    export.write(folder, game_map, triangles, names, atlas, lightmap, painted, sky_file, facts)
    (folder / "cameras.json").write_text(json.dumps([vars(c) for c in game_map.cameras], indent=1))
    check.lightmap(lightmap, valid, atlas, charts, game_map)
    check.file(folder / "map.bmap", ROOT)
    log(f"wrote {folder / 'map.bmap'}")

    if options.reference is not None:
        scene = bake.Scene(game_map, triangles, names, painted, sky.small(sky_file, facts, 4096),
                           facts, preview=True)
        out = ROOT / "build/reference" / game_map.name
        out.mkdir(parents=True, exist_ok=True)
        for camera in game_map.cameras:
            if options.reference and camera.name not in options.reference:
                continue
            scene.render(camera, out / f"{camera.name}.exr", 1512, 982, samples=512)
            log(f"wrote {out / camera.name}.exr")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="build_maps.sh")
    parser.add_argument("map")
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--reference", nargs="*")
    try:
        build(parser.parse_args(sys.argv[sys.argv.index("--") + 1:]))
    except (MapError, check.Problem) as problem:
        print(f"\nBUILD FAILED\n{problem}", flush=True)
        sys.exit(1)
    except Exception:
        traceback.print_exc()
        sys.exit(2)
