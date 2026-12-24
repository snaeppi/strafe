"""Bakes the light of a community map again with Cycles, from the light sources that the map stores.

What it adds over the map's own light: soft light that bounces as often as it likes, finer texels, and a sun
whose shadows the game draws itself.
"""

import dataclasses
import hashlib

import numpy as np

import bake
import bsp as source
import look
import pack

POINT, SPOT, SUN, AMBIENT = 1, 2, 3, 5
LIGHT_RADIUS = 8  # units. Source's lights have no size


@dataclasses.dataclass
class Lamp:
    position: tuple
    color: tuple  # irradiance / pi on a surface facing it from 100 units away
    radius: float
    direction: tuple | None
    cone: float


@dataclasses.dataclass
class Sources:
    sun: tuple        # irradiance / pi facing it
    sun_direction: tuple  # towards it
    ambient: np.ndarray
    lamps: list


def sources(game_map):
    """The light sources, in the lightmap's scale."""
    raw = game_map.lump(source.WORLDLIGHTS_HDR if game_map.hdr else source.WORLDLIGHTS) or game_map.lump(source.WORLDLIGHTS)
    kind = source.WORLDLIGHT
    if len(raw) % kind.itemsize or (np.frombuffer(raw, kind)["type"] > AMBIENT).any():
        kind = source.WORLDLIGHT_1
    lights = np.frombuffer(raw, kind, len(raw) // kind.itemsize)
    out = Sources((0, 0, 0), (0, 0, -1), np.zeros(3), [])
    for l in lights:
        color = np.maximum(l["intensity"].astype(float), 0)
        if l["type"] == SUN and color.max() > 0:
            out.sun = tuple(map(float, color))
            out.sun_direction = tuple(map(float, -l["normal"] / np.linalg.norm(l["normal"])))
        elif l["type"] == AMBIENT:
            out.ambient = color
        elif l["type"] in (POINT, SPOT) and l["style"] == 0 and color.max() > 0:
            fall = float(l["constant"] + 100 * l["linear"] + 1e4 * l["quadratic"]) or 1e4
            cone = 2 * np.degrees(np.arccos(np.clip(l["stopdot2"], -1, 1))) if l["type"] == SPOT else 360.0
            out.lamps.append(Lamp(tuple(map(float, l["origin"])), tuple(map(float, color / fall)), LIGHT_RADIUS,
                                  tuple(map(float, l["normal"])) if l["type"] == SPOT else None, float(cone)))
    return out


class Charts(pack.Atlas):
    """The charts of the map's own lightmap as the bake knows its own."""

    def __init__(self, lights):
        self.width, self.height, self.position = lights.width, lights.height, lights.places
        self.size = np.array([(high - low) * lights.finer + 1 for _, low, high, _ in lights.windows])
        self.turned = np.zeros(len(self.size), bool)

    def texels(self, chart, place):
        return place


@dataclasses.dataclass
class Corners:
    position: np.ndarray
    normal: np.ndarray
    tangent: np.ndarray
    uv: np.ndarray
    material: np.ndarray
    chart: np.ndarray
    place: np.ndarray


@dataclasses.dataclass
class Paint:
    """A material of which only the light it throws back counts."""
    name: str
    color: tuple
    emissive: tuple
    kind: str = "opaque"
    roughness: float = 1.0
    metallic: float = 0.0
    texture: None = None
    tile: float = 1.0


def _paints(looks, pictures, read):
    means = {}

    def mean(number):
        if number is None:
            return np.ones(4)
        if number not in means:
            image = read(pictures.folder / pictures.files[number]["file"])
            alpha = image[..., 3:] if image.shape[2] == 4 else np.ones((*image.shape[:2], 1))
            means[number] = np.concatenate([look.to_linear(image[..., :3]).mean(axis=(0, 1)), [float(alpha.mean())]])
        return means[number]
    out = []
    for i, m in enumerate(looks):
        color = np.array(m.color[:3]) * mean(m.color_map)[:3] * (1 - m.metallic)
        glow = np.zeros(3) if m.layered or not any(m.emissive) else np.array(m.emissive) * mean(m.emissive_map)[:3]
        out.append(Paint(f"m{i}", tuple(map(float, np.clip(color, 0, 0.9))), tuple(map(float, glow))))
    return out


class _Map:
    def __init__(self, paints, lamps):
        self.materials = {p.name: p for p in paints}
        self.lamps, self.water_settings = lamps, None


def _corners(pieces, shift, finer):
    columns = ([], [], [], [], [], [], [])
    for p in pieces:
        t = p.triangles.ravel()
        place = p.luxel[t] * finer + shift[p.chart] if p.chart >= 0 else np.zeros((len(t), 2))
        for column, values in zip(columns, (p.position[t], p.normal[t], p.tangent[t, :3], p.uv[t],
                                            np.full(len(t), p.look), np.full(len(t), p.chart), place)):
            column.append(values)
    return Corners(*map(np.concatenate, columns))


def lightmap(name, cache, pieces, looks, pictures, read, lights, panorama, found, samples, log):
    """Our own light for the charts that `lights` laid out, (3, rows, columns, 3) as bmap.h wants it."""
    pieces = [p for p in pieces if not p.backdrop]
    # What one can see through throws no shadow in the original either.
    scene_part = _corners([p for p in pieces if looks[p.look].kind not in ("paint", "glass")], lights.shift, lights.finer)
    receivers = _corners([p for p in pieces if p.chart >= 0], lights.shift, lights.finer)
    paints = _paints(looks, pictures, read)
    digest = hashlib.sha256(repr((paints, found.sun, found.sun_direction, found.lamps, samples, lights.finer, lights.width)).encode())
    for part in (scene_part, receivers):
        for values in dataclasses.astuple(part):
            digest.update(values.tobytes())
    digest.update(panorama.tobytes())
    stored = cache / f"{name}-{digest.hexdigest()[:16]}.npz"
    if stored.exists():
        return np.load(stored)["lightmap"].astype(np.float32)
    facts = {"sun_radiance": found.sun, "sun_direction": found.sun_direction}
    atlas = Charts(lights)
    scene = bake.Scene(_Map(paints, found.lamps), scene_part, [p.name for p in paints], {}, panorama, facts)
    layers = scene.bake(receivers, atlas, samples, log)
    # Where a texture is laid on mirrored the second and third direction change places.
    mirrored = {p.chart for p in pieces if p.chart >= 0 and p.tangent[0, 3] < 0}
    for (_, _, _, members), (x, y, w, h) in zip(lights.windows, atlas.boxes()):
        if members[0] in mirrored:
            at = slice(y, y + h), slice(x, x + w)
            layers[2][at], layers[3][at] = layers[3][at].copy(), layers[2][at].copy()
    result, _ = bake.finish(layers, atlas)
    cache.mkdir(parents=True, exist_ok=True)
    for old in cache.glob(f"{name}-*.npz"):
        old.unlink()
    np.savez(stored, lightmap=result.astype(np.float16))
    return result


def lit_sky(panorama, ambient):
    """The panorama with the brightness and tint that the map's ambient light has."""
    height = len(panorama) // 2
    theta = (np.arange(height) + 0.5) / len(panorama) * np.pi
    weight = (np.sin(theta) * np.cos(theta))[:, None, None]
    flat = (panorama[:height] * weight).sum(axis=(0, 1)) / (weight.sum() * panorama.shape[1])
    return (panorama * (ambient / np.maximum(flat, 1e-4))).astype(np.float32)
