"""Writes a built map as map.bmap plus its textures."""

import os
import shutil

import numpy as np

import bmap
import pack

PRESETS = bmap.PRESET
FLAGS = {"opaque": 0, "glass": bmap.MATERIAL_GLASS, "water": bmap.MATERIAL_WATER}


def link(source, target):
    """Hard link, or a copy across volumes. Built maps stay self-contained without using space."""
    target.unlink(missing_ok=True)
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def geometry(triangles, materials, atlas):
    """(vertex bytes, index bytes, draws, bounds)"""
    tiles = np.array([m.tile for m in materials])[triangles.material][:, None]
    uv = triangles.uv / tiles * [1, -1]
    texels = atlas.texels(triangles.chart, triangles.place) / [atlas.width, atlas.height]
    sign = np.ones((len(uv), 1))
    vertices, corner = pack.indexed([triangles.position, triangles.normal, triangles.tangent, sign,
                                     uv, texels])
    corner = corner.reshape(-1, 3)
    indices, draws = [], []
    position = 0
    for material, group in pack.draws(triangles):
        chosen = corner[group]
        points = vertices[chosen.ravel(), :3]
        draws.append({"first_index": position, "index_count": chosen.size, "material": material,
                      "bounds": (*map(float, points.min(0)), *map(float, points.max(0)))})
        indices.append(chosen.ravel())
        position += chosen.size
    index = np.concatenate(indices).astype(np.uint32)
    box = (*map(float, vertices[:, :3].min(0)), *map(float, vertices[:, :3].max(0)))
    return vertices.astype("<f4").tobytes(), index.astype("<u4").tobytes(), draws, box


def gameplay(game_map):
    planes, brushes, volumes = [], [], []
    def store(solid_planes):
        first = len(planes)
        planes.extend({"normal": n, "distance": d} for n, d in solid_planes)
        return {"first_plane": first, "plane_count": len(solid_planes)}
    for s in game_map.solids:
        if s.kind != "detail":
            brushes.append({**store(s.planes), "surface": bmap.SURFACE[s.surface]})
    for v in game_map.volumes:
        volumes.append({**store(v.planes), "kind": bmap.VOLUME[v.kind], "stage": v.stage,
                        "param": v.param})
    spawns = [{"origin": origin, "yaw": yaw} for _, (origin, yaw) in sorted(game_map.spawns.items())]
    return planes, brushes, volumes, spawns


def write(folder, game_map, triangles, names, atlas, lightmap, textures, sky_file, facts):
    folder.mkdir(parents=True, exist_ok=True)
    materials = [game_map.materials[n] for n in names]
    files, slots = [], {}

    def texture(source, file, width, height, layers, kind):
        if file not in slots:
            slots[file] = len(files)
            files.append({"file": file, "width": width, "height": height, "layers": layers,
                          "format": bmap.FORMAT[kind]})
            if source:
                link(source, folder / file)
        return slots[file]

    records = []
    for m in materials:
        own = [bmap.NO_TEXTURE] * 4
        if m.texture:
            for i, (path, kind) in enumerate(zip(textures[m.texture],
                                                 ("rgba8_srgb", "rgba8_linear", "rgba8_linear"))):
                own[i] = texture(path, path.name, 2048, 2048, 1, kind)
        records.append({"name": m.name, "base_color": (*m.color, m.alpha),
                        "emissive": [e + h for e, h in zip(m.emissive, m.haze)],
                        "roughness": m.roughness, "metallic": m.metallic, "normal_scale": m.normal,
                        "textures": own, "flags": FLAGS[m.kind]})

    rgba = np.ones((*lightmap.shape[:3], 4), np.float16)
    rgba[..., :3] = np.minimum(lightmap, 60000)
    rgba.tofile(folder / "lightmap.rgba16f")
    light = texture(None, "lightmap.rgba16f", atlas.width, atlas.height, 3, "rgba16f")
    sky = texture(sky_file, "sky.rgba16f", facts["width"], facts["height"], 1, "rgba16f")

    vertices, index, draws, box = geometry(triangles, materials, atlas)
    planes, brushes, volumes, spawns = gameplay(game_map)
    fog, water = game_map.fog_settings, game_map.water_settings
    bmap.write(folder / "map.bmap", {
        "META": [{"name": game_map.name, "title": game_map.title,
                  "preset": PRESETS[game_map.preset], "stage_count": len(spawns), "bounds": box}],
        "PLAN": planes, "BRSH": brushes, "VOLU": volumes, "SPWN": spawns,
        "VERT": vertices, "INDX": index, "DRAW": draws, "MATL": records, "TEXR": files,
        # A map without sun: one straight below, for which no surface looks up its shadow.
        "ENVI": [{"sun_direction": facts["sun_direction"] if any(facts["sun_radiance"]) else (0, 0, -1),
                  "sun_angular_radius": 0.00465,
                  "sun_radiance": facts["sun_radiance"], "exposure": game_map.exposure,
                  "fog_color": fog.color or facts["horizon"], "fog_density": fog.density,
                  "fog_height": fog.height, "fog_falloff": fog.falloff,
                  "water_height": water.z if water else -1e9, "lightmap_texture": light,
                  "sky_texture": sky}],
        "PROB": [{"position": p, "influence": (*lo, *hi)} for p, lo, hi in game_map.probes],
    })
    (folder / "route.txt").write_text(
        "".join("{:.2f} {:.2f} {:.2f} {:.0f}\n".format(*p) for p in game_map.route_points))
    wanted = {f["file"] for f in files} | {"map.bmap", "build.json", "cameras.json", "route.txt",
                                           "route.replay"}
    for old in folder.iterdir():
        if old.is_file() and old.name not in wanted:
            old.unlink()
