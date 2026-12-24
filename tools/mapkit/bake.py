"""The Blender scene of a map, the lightmap bake and reference renders, all with Cycles.

The visible mesh with its final textures lights the scene. Light is measured on a second mesh, the
receivers, which no ray can hit. Its vertex normals point along one lightmap basis direction at a
time and its material is white and diffuse, so the baked value is irradiance / pi. Light linking
keeps the sun off the receivers, while its bounces still arrive.
"""

import math
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

import denoise
import pack

METRES = 1 / 40
BASIS = np.array([[0.81649658, 0, 0.57735027], [-0.40824829, 0.70710678, 0.57735027],
                  [-0.40824829, -0.70710678, 0.57735027]])


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    preferences = bpy.context.preferences.addons["cycles"].preferences
    preferences.compute_device_type = "METAL"
    preferences.get_devices()
    gpus = [d for d in preferences.devices if d.type == "METAL"]
    for device in preferences.devices:
        device.use = device.type == "METAL"
    scene.cycles.device = "GPU" if gpus else "CPU"
    cycles = scene.cycles
    cycles.max_bounces, cycles.diffuse_bounces, cycles.glossy_bounces = 10, 10, 6
    cycles.transparent_max_bounces, cycles.transmission_bounces = 16, 8
    cycles.sample_clamp_direct, cycles.sample_clamp_indirect = 0, 30
    cycles.caustics_reflective = cycles.caustics_refractive = False
    cycles.blur_glossy = 1.0
    cycles.use_light_tree = True
    cycles.use_denoising = False  # it also runs on bakes and mixes black gaps into small charts
    return scene


# ---- Scene ----

SHALLOW = (0.62, 0.86, 0.88)  # what one crossing of the water surface leaves of the light


def _mesh(name, positions, uv=None, normals=None, materials=None):
    count = len(positions) // 3
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(positions))
    mesh.vertices.foreach_set("co", (positions * METRES).astype(np.float32).ravel())
    mesh.loops.add(len(positions))
    mesh.loops.foreach_set("vertex_index", np.arange(len(positions), dtype=np.int32))
    mesh.polygons.add(count)
    mesh.polygons.foreach_set("loop_start", np.arange(0, len(positions), 3, dtype=np.int32))
    if materials is not None:
        mesh.polygons.foreach_set("material_index", materials.astype(np.int32))
    mesh.update(calc_edges=True)
    if uv is not None:
        layer = mesh.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", uv.astype(np.float32).ravel())
    if normals is not None:
        _set_normals(mesh, normals)
    item = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(item)
    return item


def _set_normals(mesh, normals):
    mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), bool))
    layer = mesh.attributes.get("custom_normal") or \
        mesh.attributes.new("custom_normal", "FLOAT_VECTOR", "CORNER")
    layer.data.foreach_set("vector", normals.astype(np.float32).ravel())
    mesh.update()


def _node(tree, kind, **inputs):
    node = tree.nodes.new(kind)
    for name, value in inputs.items():
        node.inputs[name.replace("_", " ")].default_value = value
    return node


def _material(m, textures, preview):
    """Cycles version of a game material. textures: colour, normal and ORM files or None."""
    result = bpy.data.materials.new(m.name)
    tree = result.node_tree
    tree.nodes.clear()
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    link = tree.links.new
    color = (*m.color, 1.0)
    if m.kind != "opaque":
        clear = tuple(1 + (c - 1) * 0.85 for c in m.color) if m.kind == "glass" else SHALLOW
        through = _node(tree, "ShaderNodeBsdfTransparent", Color=(*clear, 1))
        mirror = _node(tree, "ShaderNodeBsdfGlossy", Color=(1, 1, 1, 1), Roughness=m.roughness)
        fresnel = _node(tree, "ShaderNodeFresnel", IOR=1.33 if m.kind == "water" else 1.5)
        mix = tree.nodes.new("ShaderNodeMixShader")
        link(fresnel.outputs[0], mix.inputs[0])
        link(through.outputs[0], mix.inputs[1])
        link(mirror.outputs[0], mix.inputs[2])
        if m.kind == "glass" and m.alpha:
            frost = tree.nodes.new("ShaderNodeMixShader")
            frost.inputs[0].default_value = m.alpha
            link(mix.outputs[0], frost.inputs[1])
            link(_node(tree, "ShaderNodeBsdfDiffuse", Color=color).outputs[0], frost.inputs[2])
            mix = frost
        link(mix.outputs[0], out.inputs[0])
        return result
    shader = _node(tree, "ShaderNodeBsdfPrincipled", Base_Color=color, Roughness=m.roughness,
                   Metallic=m.metallic if not m.texture else 1.0)
    link(shader.outputs[0], out.inputs[0])
    if any(m.emissive):
        shader.inputs["Emission Color"].default_value = (*m.emissive, 1.0)
        shader.inputs["Emission Strength"].default_value = 1.0
    if textures:
        images = []
        for path, space in zip(textures, ("sRGB", "Non-Color", "Non-Color")):
            node = tree.nodes.new("ShaderNodeTexImage")
            node.image = bpy.data.images.load(str(path), check_existing=True)
            node.image.colorspace_settings.name = space
            images.append(node)
        tint = tree.nodes.new("ShaderNodeMix")
        tint.data_type, tint.blend_type = "RGBA", "MULTIPLY"
        tint.inputs[0].default_value = 1.0
        link(images[0].outputs[0], tint.inputs[6])
        tint.inputs[7].default_value = color
        link(tint.outputs[2], shader.inputs["Base Color"])
        parts = tree.nodes.new("ShaderNodeSeparateColor")
        link(images[2].outputs[0], parts.inputs[0])
        for output, factor, target in ((1, m.roughness, "Roughness"), (2, m.metallic, "Metallic")):
            scale = tree.nodes.new("ShaderNodeMath")
            scale.operation, scale.use_clamp = "MULTIPLY", True
            scale.inputs[1].default_value = factor
            link(parts.outputs[output], scale.inputs[0])
            link(scale.outputs[0], shader.inputs[target])
        if preview:  # relief is lost in the size of a lightmap texel and only costs noise
            relief = _node(tree, "ShaderNodeNormalMap", Strength=m.normal)
            link(images[1].outputs[0], relief.inputs["Color"])
            link(relief.outputs[0], shader.inputs["Normal"])
    return result


class Scene:
    """Everything Cycles needs from a map. The receiver object is added by bake()."""

    def __init__(self, game_map, triangles, names, textures, panorama, facts, preview=False):
        self.scene = reset()
        materials = [game_map.materials[n] for n in names]
        tiles = np.array([m.tile for m in materials])[triangles.material][:, None]
        kinds = np.array([m.kind != "opaque" for m in materials])[triangles.material[::3]]
        built = [_material(m, m.texture and textures[m.texture], preview) for m in materials]
        for name, chosen in (("world", ~kinds), ("clear", kinds)):
            if not chosen.any():
                continue
            corner = np.repeat(chosen, 3)
            item = _mesh(name, triangles.position[corner], triangles.uv[corner] / tiles[corner],
                         triangles.normal[corner], triangles.material[::3][chosen])
            for material in built:
                item.data.materials.append(material)
            item.cycles.shadow_terminator_offset = 0
            item.cycles.shadow_terminator_geometry_offset = 0
        if game_map.water_settings:
            self._sea_bed(game_map.water_settings, game_map.materials["water"].color,
                          float(triangles.position[:, 2].min()))
        self._sky(panorama)
        self.sun = self._sun(facts)
        for lamp in game_map.lamps:
            self._lamp(lamp)

    def _sea_bed(self, water, color, lowest):
        """Sends back the light that bmap.h says deep water does. Without it the sky below the
        horizon would shine up through the open sea."""
        (x0, y0), (x1, y1), z = water.lo, water.hi, min(lowest, water.z - 400) - 1
        corners = np.array([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y0, z), (x1, y1, z), (x0, y1, z)],
                           np.float32)
        bed = bpy.data.materials.new("sea bed")
        bed.node_tree.nodes.clear()
        back = [min(c / s ** 2, 0.9) for c, s in zip(color, SHALLOW)]
        shader = _node(bed.node_tree, "ShaderNodeBsdfDiffuse", Color=(*back, 1))
        out = bed.node_tree.nodes.new("ShaderNodeOutputMaterial")
        bed.node_tree.links.new(shader.outputs[0], out.inputs[0])
        _mesh("sea bed", corners).data.materials.append(bed)

    def _sky(self, panorama):
        h, w = panorama.shape[:2]
        image = bpy.data.images.new("sky", w, h, float_buffer=True)
        image.colorspace_settings.name = "Non-Color"
        rgba = np.ones((h, w, 4), np.float32)
        rgba[..., :3] = panorama[::-1]
        image.pixels.foreach_set(rgba.ravel())
        world = bpy.data.worlds.new("sky")
        self.scene.world = world
        node = world.node_tree.nodes.new("ShaderNodeTexEnvironment")
        node.image = image
        world.node_tree.links.new(node.outputs[0], world.node_tree.nodes["Background"].inputs[0])
        world.cycles.sampling_method = "MANUAL"
        world.cycles.sample_map_resolution = 1024

    def _sun(self, facts):
        color = np.array(facts["sun_radiance"])
        light = bpy.data.lights.new("sun", "SUN")
        light.energy = math.pi * float(color.max())
        light.color = color / max(float(color.max()), 1e-6)
        light.angle = 2 * 0.00465
        return self._place(light, (0, 0, 0), Vector(facts["sun_direction"]))

    def _place(self, light, position, backwards=None):
        item = bpy.data.objects.new(light.name, light)
        item.location = Vector(position) * METRES
        if backwards is not None:
            item.rotation_mode = "QUATERNION"
            item.rotation_quaternion = Vector(backwards).to_track_quat("Z", "Y")
        self.scene.collection.objects.link(item)
        return item

    def _lamp(self, lamp):
        spot = lamp.direction is not None
        light = bpy.data.lights.new("lamp", "SPOT" if spot else "POINT")
        peak = max(lamp.color)
        # A point light of P watts has intensity P / (4 pi^2), and irradiance / pi is stored.
        light.energy = peak * (100 * METRES) ** 2 * 4 * math.pi ** 3
        light.color = [c / peak for c in lamp.color]
        light.shadow_soft_size = lamp.radius * METRES
        if spot:
            light.spot_size, light.spot_blend = math.radians(lamp.cone), 0.4
        self._place(light, lamp.position, -Vector(lamp.direction) if spot else None)

    # ---- Lightmap ----

    def bake(self, receivers, atlas, samples, log=print):
        """Raw layers: flat, then the three basis directions. Each (h, w, 4), alpha marks texels."""
        frame = (receivers.tangent, np.cross(receivers.normal, receivers.tangent), receivers.normal)
        texels = atlas.texels(receivers.chart, receivers.place)
        uv = np.stack([texels[:, 0] / atlas.width, 1 - texels[:, 1] / atlas.height], 1)
        item = _mesh("receivers", receivers.position + receivers.normal * pack.LIFT, uv,
                     receivers.normal)
        item.visible_camera = item.visible_diffuse = item.visible_glossy = False
        item.visible_transmission = item.visible_shadow = False
        item.cycles.shadow_terminator_offset = 0
        item.cycles.shadow_terminator_geometry_offset = 0
        image = bpy.data.images.new("lightmap", atlas.width, atlas.height, alpha=True,
                                    float_buffer=True)
        image.colorspace_settings.name = "Non-Color"
        item.data.materials.append(self._white(image))
        others = bpy.data.collections.new("no sun")
        others.objects.link(item)
        self.sun.light_linking.receiver_collection = others
        others.collection_objects[0].light_linking.link_state = "EXCLUDE"
        item.select_set(True)
        bpy.context.view_layer.objects.active = item

        layers = []
        for number, direction in enumerate([np.array([0, 0, 1.0]), *BASIS]):
            begin = time.time()
            _set_normals(item.data, sum(d * axis for d, axis in zip(direction, frame)))
            self.scene.cycles.samples = samples if number == 0 else max(samples // 2, 16)
            self.scene.cycles.seed = number
            bpy.ops.object.bake(type="COMBINED", margin=0, use_clear=True)
            pixels = np.empty(atlas.width * atlas.height * 4, np.float32)
            image.pixels.foreach_get(pixels)
            layers.append(pixels.reshape(atlas.height, atlas.width, 4)[::-1])
            log(f"  layer {number + 1}/4 in {time.time() - begin:.0f} s")
        self.sun.light_linking.receiver_collection = None
        bpy.data.objects.remove(item)
        return layers

    def _white(self, image):
        result = bpy.data.materials.new("receiver")
        tree = result.node_tree
        tree.nodes.clear()
        out = tree.nodes.new("ShaderNodeOutputMaterial")
        white = _node(tree, "ShaderNodeBsdfDiffuse", Color=(1, 1, 1, 1))
        tree.links.new(white.outputs[0], out.inputs[0])
        target = tree.nodes.new("ShaderNodeTexImage")
        target.image = image
        tree.nodes.active = target
        return result

    # ---- Reference pictures ----

    def render(self, camera, path, width, height, samples):
        """Path-traced picture from a map camera, as linear EXR and as PNG."""
        data = bpy.data.cameras.new(camera.name)
        data.sensor_fit = "VERTICAL"
        data.angle = math.radians(camera.fov)
        data.clip_start, data.clip_end = 0.01, 5000
        item = bpy.data.objects.new(camera.name, data)
        item.location = Vector(camera.eye) * METRES
        yaw, pitch = math.radians(camera.yaw), math.radians(camera.pitch)
        forward = Vector((math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw),
                          -math.sin(pitch)))
        item.rotation_mode = "QUATERNION"
        item.rotation_quaternion = forward.to_track_quat("-Z", "Y")
        scene = self.scene
        scene.collection.objects.link(item)
        scene.camera = item
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.cycles.samples = samples
        scene.cycles.use_denoising = True
        scene.view_settings.view_transform = "Raw"
        scene.render.image_settings.file_format = "OPEN_EXR"
        scene.render.image_settings.color_depth = "32"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        bpy.data.objects.remove(item)


# ---- From raw layers to the stored lightmap ----

def finish(layers, atlas):
    """Denoised, border-filled (3, h, w, 3) lightmap in the layout of bmap.h.

    The renderer shows the mean of the layers on an unbent normal. Irradiance arriving at the tilted
    basis directions averages to less than at the surface normal, because the surface hides part of
    their hemisphere. One factor per texel and channel brings the mean to the flat bake."""
    if not len(atlas.size):
        return np.zeros((3, atlas.height, atlas.width, 3), np.float32), \
            np.zeros((atlas.height, atlas.width), bool)
    valid = layers[0][..., 3] > 0.5
    for layer in layers:
        valid &= np.isfinite(layer).all(-1)
    border = 12
    position, width, height = atlas.spread_layout(border)
    clean = []
    for layer in layers:
        wide = np.zeros((height, width, 3), np.float32)
        mask = np.zeros((height, width), bool)
        _move(layer[..., :3], valid, atlas, atlas.position, wide, mask, position, 0)
        wide = fill(wide, mask, _regions(atlas, position, (height, width), border))
        wide = denoise.lightmap(wide)
        out = np.zeros((*valid.shape, 3), np.float32)
        _move(wide, None, atlas, position, out, None, atlas.position, pack.BORDER)
        clean.append(np.maximum(out, 0))
    flat, raw = clean[0], clean[1:]
    average = sum(raw) / 3
    factor = np.where(average > 1e-5, flat / np.maximum(average, 1e-5), 0)
    # Where the tilted directions see next to nothing, keep the flat value without a direction.
    trusted = (average > 1e-5) & (factor < 4)
    return np.stack([np.where(trusted, r * factor, flat) for r in raw]), valid


def _move(source, source_mask, atlas, source_at, target, target_mask, target_at, border):
    sizes = atlas.boxes()[:, 2:]
    for (sx, sy), (tx, ty), (w, h) in zip(source_at, target_at, sizes):
        a = (slice(sy - border, sy + h + border), slice(sx - border, sx + w + border))
        b = (slice(ty - border, ty + h + border), slice(tx - border, tx + w + border))
        target[b] = source[a]
        if target_mask is not None:
            target_mask[b] = source_mask[a]


def _regions(atlas, position, shape, border):
    """Chart number of every texel including its border, -1 between charts."""
    region = np.full(shape, -1, np.int32)
    for number, ((x, y), (w, h)) in enumerate(zip(position, atlas.boxes()[:, 2:])):
        region[y - border:y + h + border, x - border:x + w + border] = number
    return region


def fill(image, valid, region, steps=48):
    """Spreads valid texels into the holes and borders of their own chart."""
    image = np.where(valid[..., None], image, 0).astype(np.float32)
    known = valid.copy()
    offsets = [(0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]
    for _ in range(steps):
        todo = np.argwhere(~known & (region >= 0) & _near(known))
        if not len(todo):
            break
        total, weight = np.zeros((len(todo), 3), np.float32), np.zeros(len(todo), np.float32)
        own = region[todo[:, 0], todo[:, 1]]
        for dy, dx in offsets:
            y = np.clip(todo[:, 0] + dy, 0, image.shape[0] - 1)
            x = np.clip(todo[:, 1] + dx, 0, image.shape[1] - 1)
            good = known[y, x] & (region[y, x] == own)
            total[good] += image[y[good], x[good]]
            weight[good] += 1
        good = weight > 0
        if not good.any():
            break
        todo = todo[good]
        image[todo[:, 0], todo[:, 1]] = total[good] / weight[good][:, None]
        known[todo[:, 0], todo[:, 1]] = True
    return image


def _near(mask):
    grown = mask.copy()
    for axis in (0, 1):
        for shift in (1, -1):
            grown |= np.roll(mask, shift, axis)
    for a, b in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        grown |= np.roll(mask, (a, b), (0, 1))
    return grown


def log(message):
    print(message, flush=True)
    sys.stdout.flush()
