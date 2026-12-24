"""Turns one community map into the form our game reads. import_maps.py is the way in."""

import json
import time

import numpy as np

import bmap
import bsp
import heaven
import images
import light
import look
import play
import recipes
import relight
import shape
import sight
import vmt

BEGIN = time.time()
FINER, SAMPLES = 2, 512  # texels per luxel of the original, and rays per texel
CLOSE = 400  # a wall nearer than this fills the whole picture
KINDS = {"opaque": 0, "cutout": bmap.MATERIAL_CUTOUT, "paint": bmap.MATERIAL_PAINT, "glass": bmap.MATERIAL_GLASS, "water": bmap.MATERIAL_WATER | bmap.MATERIAL_POOL,
         "shadow": bmap.MATERIAL_SHADOW_ONLY}


def log(message):
    print(f"[{time.time() - BEGIN:5.1f} s] {message}", flush=True)


def rgb9e5(color):
    """Three floats in one word, as GPUs read them."""
    c = np.clip(color, 0, 65408).astype(np.float64)
    largest = c.max(axis=1)
    exponent = np.maximum(np.floor(np.log2(np.maximum(largest, 1e-12))).astype(int), -16) + 16
    exponent = np.where(np.rint(largest / 2.0 ** (exponent - 24)) >= 512, exponent + 1, exponent)
    m = np.rint(c / (2.0 ** (exponent - 24))[:, None]).astype(np.uint32)
    return m[:, 0] | m[:, 1] << 9 | m[:, 2] << 18 | exponent.astype(np.uint32) << 27


def group(pieces, looks, extent=2048.0, limit=12000):
    """Lists of pieces to draw together: one material, near each other."""
    middle = np.array([(p.position.min(axis=0) + p.position.max(axis=0)) / 2 for p in pieces])
    count = np.array([len(p.triangles) for p in pieces])
    out = []
    for key in sorted({(p.look, p.backdrop) for p in pieces}):
        stack = [np.array([i for i, p in enumerate(pieces) if (p.look, p.backdrop) == key])]
        while stack:
            chosen = stack.pop()
            spread = np.ptp(middle[chosen], axis=0)
            axis = int(spread.argmax())
            see_through = looks.list[key[0]].kind in ("paint", "glass")
            wide = spread[axis] > (extent / 4 if see_through else extent) and not key[1]
            if len(chosen) == 1 or not wide and count[chosen].sum() <= limit:
                out.append(chosen)
                continue
            order = chosen[np.argsort(middle[chosen, axis], kind="stable")]
            at = middle[order, axis]
            # Cut where the gap is widest if there is a clear one, else in the middle.
            gaps = np.diff(at)
            cut = int(gaps.argmax()) + 1 if gaps.max() > 0.3 * spread[axis] else len(order) // 2
            stack += [order[:cut], order[cut:]]
    return out


def geometry(pieces, looks, atlas, vision):
    """Vertex and index bytes, draws, bounds, and the visibility chunks."""
    width, height, shift, finer = atlas
    groups = group(pieces, looks)
    tables, indices, draws, clusters = [], [], [], []
    first_vertex = first_index = 0
    for chosen in groups:
        rows, triangles, start = [], [], 0
        for i in chosen:
            p = pieces[i]
            n = len(p.position)
            row = np.zeros((n, 14), np.float32)
            row[:, :3], row[:, 3:6], row[:, 6:10], row[:, 10:12] = p.position, p.normal, p.tangent, p.uv
            if p.light is not None:
                row[:, 12] = rgb9e5(p.light).view(np.float32)
            elif p.chart >= 0:
                row[:, 12:] = (p.luxel * finer + shift[p.chart]) / [width, height]
            else:
                row[:, 12:] = 1.0 / width, 1.0 / height  # a black corner
            rows.append(row)
            triangles.append(p.triangles + start)
            start += n
        table, index = _weld(np.vstack(rows), np.vstack(triangles))
        draws.append({"first_index": first_index, "index_count": index.size, "material": pieces[chosen[0]].look,
                      "bounds": (*map(float, table[:, :3].min(axis=0)), *map(float, table[:, :3].max(axis=0)))})
        backdrop = pieces[chosen[0]].backdrop
        clusters.append(None if backdrop else np.unique(np.concatenate([pieces[i].clusters for i in chosen])))
        tables.append(table)
        indices.append(index.ravel() + first_vertex)
        first_vertex += len(table)
        first_index += index.size
    vertices = np.vstack(tables)
    near = np.array([not pieces[g[0]].backdrop and looks.list[pieces[g[0]].look].kind != "shadow" for g in groups])
    inside = np.concatenate([t[:, :3] for t, n in zip(tables, near) if n])
    box = (*map(float, inside.min(axis=0)), *map(float, inside.max(axis=0)))
    nodes = vision.nodes()
    seen = vision.seen(clusters) if nodes else b""
    return vertices.tobytes(), np.concatenate(indices).astype("<u4").tobytes(), draws, box, \
        [{"normal": n[:3], "distance": n[3], "children": n[4:]} for n in nodes or ()], seen


def _weld(rows, triangles):
    """The same corners stored once, and triangles without area left out."""
    view = np.ascontiguousarray(rows).view(np.dtype((np.void, rows.shape[1] * 4))).ravel()
    _, first, inverse = np.unique(view, return_index=True, return_inverse=True)
    triangles = inverse.reshape(-1)[triangles]
    ok = (triangles[:, 0] != triangles[:, 1]) & (triangles[:, 1] != triangles[:, 2]) & (triangles[:, 0] != triangles[:, 2])
    return rows[first], triangles[ok]


def gameplay(found):
    planes, brushes, volumes = [], [], []

    def store(normals, dists):
        first = len(planes)
        n = np.asarray(normals, float)
        n = n / np.linalg.norm(n, axis=1, keepdims=True)
        planes.extend({"normal": tuple(map(float, a)), "distance": float(d)} for a, d in zip(n, dists))
        return {"first_plane": first, "plane_count": len(dists)}
    for normals, dists, surface in found.solids:
        brushes.append({**store(normals, dists), "surface": bmap.SURFACE.get(surface, 0)})
    for v in found.volumes:
        volumes.append({**store(*v.planes[:2]), "kind": bmap.VOLUME[v.kind], "stage": v.stage, "param": tuple(map(float, v.param)),
                        "target": v.target})
    spawns = [{"origin": tuple(map(float, origin)), "yaw": float(yaw)} for origin, yaw in found.spawns]
    teleports = [{"origin": t.origin, "yaw": float(t.yaw), "from": tuple(map(float, t.from_)), "velocity": bmap.VELOCITY[t.velocity],
                  "flags": bmap.TELEPORT_TURNS_VIEW if t.turns_view else 0} for t in found.teleports]
    return {"PLAN": planes, "BRSH": brushes, "VOLU": volumes, "SPWN": spawns, "TELE": teleports,
            "RULE": [{"max_velocity": float(found.max_velocity)}]}


def material(m, number):
    flags = KINDS[m.kind]
    if m.two_sided:
        flags |= bmap.MATERIAL_TWO_SIDED
    if m.vertex_light:
        flags |= bmap.MATERIAL_VERTEX_LIGHT
    if m.layered:
        flags |= bmap.MATERIAL_TWO_LAYERS
    slots = [bmap.NO_TEXTURE if t is None else t for t in (m.color_map, m.normal_map, m.orm_map, m.emissive_map)]
    return {"name": f"{number}_{m.name.split('/')[-1]}"[:63], "base_color": tuple(map(float, m.color)), "emissive": tuple(map(float, m.emissive)),
            "roughness": float(m.roughness), "metallic": float(m.metallic), "normal_scale": float(m.normal_scale), "textures": slots,
            "flags": flags}


def panorama_file(folder, pixels):
    rgba = np.ones((*pixels.shape[:2], 4), np.float16)
    rgba[..., :3] = np.minimum(pixels, 60000)
    rgba.tofile(folder / "sky.rgba16f")
    return {"file": "sky.rgba16f", "width": pixels.shape[1], "height": pixels.shape[0], "layers": 1, "format": "rgba16f"}


def settle_water(pieces, looks):
    """Height of the map's water. There can be only one, so other water becomes tinted glass."""
    area = {}
    for p in pieces:
        if looks[p.look].kind == "water":
            z = round(float(p.position[:, 2].mean()), 2)
            a, b, c = p.position[p.triangles].transpose(1, 0, 2)
            area[z] = area.get(z, 0) + np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()
    level = max(area, key=area.get, default=-1e9)
    for p in pieces:
        if looks[p.look].kind == "water" and abs(p.position[:, 2].mean() - level) > 1:
            looks[p.look].kind = "glass"
    return level


def probes_of(game_map, vision, found):
    """Places to catch reflections: where the original does, else the start of every stage."""
    marks = np.frombuffer(game_map.lump(bsp.CUBEMAPS), "<i4").reshape(-1, 4)[:, :3].astype(float).tolist()
    marks = marks or [(x, y, z + 64) for (x, y, z), _ in found.spawns]
    return [{"position": tuple(at), "influence": tuple(map(float, vision.room(np.array(at))))} for at in marks]


def fog_of(entities, horizon):
    """Even haze that hides half of what the original's hides half of."""
    for e in entities:
        if e.get("classname") == "env_fog_controller" and vmt.number(e.get("fogenable")):
            start, end = vmt.number(e.get("fogstart")), vmt.number(e.get("fogend"), 1e5)
            most = vmt.number(e.get("fogmaxdensity"), 1)
            color = look.to_linear(play.vector(e.get("fogcolor")) / 255)
            return tuple(map(float, color)), float(-np.log(1 - 0.5 * most) / max(start + 0.5 * (end - start), 100))
    return horizon, 0.0


def convert(source, about, folder, recipe, baked):
    """Writes the map in the file `source` into `folder`. `about` is what momentum.describe returns, and the folder
    `baked` keeps light that has been baked."""
    game_map = bsp.Bsp(source.read_bytes())
    files, entities = game_map.files(), game_map.entities()
    notes = []

    def note(text):
        if text not in notes:
            notes.append(text)

    found = play.Reader(game_map, files, about).read()
    for text in found.notes:
        note(text)
    log(f"{len(found.solids)} solids, {len(found.volumes)} volumes, {len(found.spawns)} starts and checkpoints")

    folder.mkdir(parents=True, exist_ok=True)
    pictures = look.Pictures(folder, images.write_png)
    looks = look.Looks(game_map, files, pictures, recipes.StandIn(folder, pictures), note)
    lights, vision = light.Light(game_map), sight.Sight(game_map)
    shapes = shape.Shapes(game_map, files, looks, lights, vision, entities, note)
    recipe.adjust(looks.list)
    level = settle_water(shapes.pieces, looks.list)
    log(f"{len(shapes.pieces)} pieces with {sum(len(p.triangles) for p in shapes.pieces)} triangles, {len(looks.list)} materials")

    heavens = heaven.build(files, looks, entities[0].get("skyname", ""), recipe.sky)
    if heavens.note:
        note(heavens.note)
    found_light = relight.sources(game_map)
    ours = recipe.relight
    finer = FINER if ours else 1
    width, height, shift = lights.finish(finer)
    if ours:
        looks.list.append(look.Look("blocks", kind="shadow", color=(0, 0, 0, 1)))
        shapes.add_blocks(len(looks.list) - 1)
        panorama = relight.lit_sky(heavens.pixels[::2, ::2], found_light.ambient)
        layers = relight.lightmap(about["name"], baked, shapes.pieces, looks.list, pictures, images.read,
                                  lights, panorama, found_light, SAMPLES, log)
    else:
        layers = lights.image()
    rgba = np.ones((*layers.shape[:3], 4), np.float16)
    rgba[..., :3] = np.minimum(layers * recipe.light, 60000)
    rgba.tofile(folder / "lightmap.rgba16f")
    log(f"lightmap {width} x {height}, {len(lights.windows)} charts for {len(lights.requests)} faces, "
        f"median light {np.round(lights.typical, 2).tolist()}")

    vertices, index, draws, box, nodes, seen = geometry(shapes.pieces, looks, (width, height, shift, finer), vision)
    log(f"{len(vertices) // 56} vertices, {len(draws)} draws, {len(nodes)} nodes, {len(seen)} bytes of visibility")

    textures = pictures.files + [
        {"file": "lightmap.rgba16f", "width": width, "height": height, "layers": 3, "format": "rgba16f"},
        panorama_file(folder, heavens.pixels * recipe.sky_light)]
    middle = heavens.pixels.shape[0] // 2
    horizon = tuple(map(float, heavens.pixels[middle - 20:middle].mean(axis=(0, 1)) * recipe.sky_light))
    fog, density = fog_of(entities, horizon)
    chunks = {
        "META": [{"name": about["name"], "title": recipe.title, "preset": bmap.PRESET["surf" if about["name"].startswith("surf") else "bhop"],
                  "stage_count": len(found.spawns), "bounds": box}],
        **gameplay(found),
        "VERT": vertices, "INDX": index, "DRAW": draws, "MATL": [material(m, i) for i, m in enumerate(looks.list)],
        "TEXR": [{**t, "format": bmap.FORMAT[t["format"]]} for t in textures],
        "ENVI": [{"sun_direction": found_light.sun_direction if ours and any(found_light.sun) else (0, 0, -1), "sun_angular_radius": 0.00465,
                  "sun_radiance": found_light.sun if ours else (0, 0, 0), "exposure": recipe.exposure,
                  "fog_color": fog, "fog_density": density * recipe.fog, "fog_height": recipe.fog_height, "fog_falloff": recipe.fog_falloff,
                  "water_height": level, "lightmap_texture": len(textures) - 2, "sky_texture": len(textures) - 1,
                  "steadiness": recipe.steadiness}],
        "PROB": probes_of(game_map, vision, found),
    }
    if nodes:
        chunks.update(NODE=nodes, SEEN=seen)
    bmap.write(folder / "map.bmap", chunks)
    write_info(folder, about, found, notes, recipe)
    wanted = {t["file"] for t in textures} | {"map.bmap", "info.json"}
    for old in folder.iterdir():
        if old.is_file() and old.name not in wanted:
            old.unlink()
    log(f"wrote {folder / 'map.bmap'}")
    for text in notes:
        print("  -", text)


def open_view(solids, eye, yaw):
    """The yaw for a picture from here: the given one, or the one with the longest view if a wall is close."""
    yaws = (yaw + np.arange(16) * 22.5) % 360
    ways = np.stack([np.cos(np.radians(yaws)), np.sin(np.radians(yaws)), np.zeros(16)])
    clear = np.full(16, np.inf)
    for normals, dists, _ in solids:
        outside, speed = (normals @ eye - dists)[:, None], normals @ ways
        with np.errstate(divide="ignore", invalid="ignore"):
            at = -outside / speed
        enter = np.where(speed < 0, at, np.where((speed == 0) & (outside > 0), np.inf, -np.inf)).max(axis=0)
        leave = np.where(speed > 0, at, np.inf).min(axis=0)
        clear = np.where((enter > 0) & (enter < leave), np.minimum(clear, enter), clear)
    return float(yaw if clear[0] > CLOSE else yaws[np.argmax(clear)])


def write_info(folder, about, found, notes, recipe):
    people = {0: "authors", 1: "contributors", 2: "testers", 3: "thanks"}
    info = {"title": recipe.title, "description": about["info"].get("description") or "", "community": True,
            **{people[role]: [c["name"] for c in about["credits"] if c["role"] == role] for role in people},
            "tier": about.get("tier"), "source": about["source"], "sha1": about["sha1"], "created": (about["info"].get("creationDate") or "")[:10],
            "stages": [{"name": name, "kind": kind} for name, kind in found.stage_names], "differences": notes}
    origin, yaw = found.spawns[0]
    eye = np.array([*origin[:2], origin[2] + 64], float)
    info["view"] = [float(v) for v in recipe.view or (*eye, open_view(found.solids, eye, yaw), 8)]
    (folder / "info.json").write_text(json.dumps(info, indent=1, ensure_ascii=False))
