"""Turns Source materials into ours: which pictures, how rough, how bright, and how they are drawn."""

import dataclasses
import re

import numpy as np

import vmt
import vtf

# How a surface feels to the light where the material does not say: roughness and share of metal.
FEEL = {"metal": (0.42, 0.7), "solidmetal": (0.42, 0.7), "metalpanel": (0.42, 0.7), "metalgrate": (0.5, 0.7), "chainlink": (0.5, 0.7),
        "metalvent": (0.4, 0.7), "glass": (0.08, 0), "ice": (0.12, 0), "tile": (0.35, 0), "wood": (0.6, 0), "wood_plank": (0.65, 0),
        "wood_crate": (0.65, 0), "wood_panel": (0.55, 0), "concrete": (0.82, 0), "rock": (0.88, 0), "brick": (0.85, 0),
        "plaster": (0.9, 0), "plastic": (0.4, 0), "dirt": (0.95, 0), "grass": (0.95, 0), "snow": (0.85, 0), "sand": (0.95, 0),
        "gravel": (0.95, 0), "carpet": (1.0, 0), "computer": (0.4, 0), "default": (0.75, 0)}
# What the names of materials without a surface type tell.
WORDS = (("tile", "tile"), ("metal", "metal"), ("steel", "metal"), ("brick", "brick"), ("concrete", "concrete"), ("glass", "glass"),
         ("wood", "wood"), ("rock", "rock"), ("stone", "rock"), ("snow", "snow"), ("ice", "ice"), ("plaster", "plaster"), ("crate", "wood"))
NOT_DRAWN = re.compile(r"^tools/(?!toolsblack|toolswhite)")
UNLIT = ("unlitgeneric", "unlittwotexture", "sprite", "spritecard", "decalmodulate", "modulate", "monitorscreen", "worldtwotextureblend")


@dataclasses.dataclass
class Look:
    """A material of the built map. Pictures are numbers in Pictures.files, or None."""
    name: str
    kind: str = "opaque"  # opaque, cutout, paint, glass, water, shadow
    color: tuple = (1.0, 1.0, 1.0, 1.0)
    emissive: tuple = (0.0, 0.0, 0.0)
    roughness: float = 0.75
    metallic: float = 0.0
    normal_scale: float = 1.0
    color_map: int | None = None
    normal_map: int | None = None
    orm_map: int | None = None
    emissive_map: int | None = None  # or the second layer
    layered: bool = False
    two_sided: bool = False
    seamless: float = 0.0            # repeats per unit where the texture is laid on from three sides
    size: tuple = None               # of the texture in texels
    tile: float = 0.0                # units, for one of our own materials that stands in for a missing one
    backdrop: bool = False
    vertex_light: bool = False


def to_linear(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((np.maximum(c, 0.04045) + 0.055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)


def tidy_name(name):
    name = re.sub(r"/+", "/", name.strip().lower().replace("\\", "/")).strip("/")
    return re.sub(r"\.vtf$", "", name)


class Pictures:
    """Writes the pictures a map uses. The same picture is written once."""

    def __init__(self, folder, write_png):
        self.folder, self.write_png = folder, write_png
        self.files, self._known = [], {}

    def add(self, name, pixels, kind):
        """pixels: 0..255 or 0..1, rows x columns x 3 or 4."""
        pixels = np.asarray(pixels)
        values = pixels if pixels.dtype == np.uint8 else np.rint(np.clip(pixels, 0, 1) * 255).astype(np.uint8)
        key = (values.shape, kind, hash(values.tobytes()))
        if key not in self._known:
            stem = re.sub(r"[^a-z0-9_]+", "_", name.split("/")[-1])[:40]
            file = f"{len(self.files):03}_{stem}.png"
            self.write_png(self.folder / file, values.astype(np.float32) / 255)
            self._known[key] = self.link(file, values.shape[1], values.shape[0], kind)
        return self._known[key]

    def link(self, file, width, height, kind):
        self.files.append({"file": file, "width": width, "height": height, "layers": 1, "format": kind})
        return len(self.files) - 1


class Looks:
    def __init__(self, game_map, files, pictures, stand_in, note):
        """stand_in(name, reflectivity) gives the Look of one of our own materials for a missing one."""
        self.map, self.files, self.pictures, self.stand_in, self.note = game_map, files, pictures, stand_in, note
        self.reflectivity = {}
        for i, name in enumerate(game_map.names):
            self.reflectivity.setdefault(tidy_name(name), tuple(map(float, game_map.texdata[i]["reflectivity"])))
        self.list, self._known, self._textures = [], {}, {}

    def of(self, name, tint=(1, 1, 1), alpha=1.0, blend=None, backdrop=False, vertex_light=False):
        """Number of the material for a texture as an entity draws it, or None if nothing is drawn."""
        name = tidy_name(name)
        key = (name, tuple(tint), alpha, blend, backdrop, vertex_light)
        if key not in self._known:
            look = None if NOT_DRAWN.match(name) else self._make(name, tint, alpha, blend, vertex_light)
            if look:
                look.backdrop, look.vertex_light = backdrop, vertex_light
                self.list.append(look)
            self._known[key] = len(self.list) - 1 if look else None
        return self._known[key]

    def texture(self, name):
        name = tidy_name(name or "")
        if name not in self._textures:
            data = self.files.get(f"materials/{name}.vtf")
            try:
                self._textures[name] = vtf.Texture(data) if data else None
            except vtf.BadTexture as problem:
                self.note(f"the texture {name} cannot be read: {problem}")
                self._textures[name] = None
        return self._textures[name]

    # ---- One material ----

    def _make(self, name, tint, alpha, blend, vertex_light):
        if name in ("tools/toolsblack", "tools/toolswhite"):
            level = 0.0 if name.endswith("black") else 0.9
            return Look(name, color=(level, level, level, 1), roughness=1.0, metallic=1.0 - level)
        found = vmt.load(self.files, name)
        body = found[1] if found else {}
        shader = found[0] if found else "missing"
        if name.endswith("beneath") or "$abovewater" in body and not vmt.flag(body, "$abovewater"):
            return None  # the underside of water, which our water has of its own
        if "water" in shader or shader == "missing" and "water" in name:
            return self._water(name, body)
        if shader == "refract":
            return Look(name, kind="glass", color=(0.9, 0.95, 0.97, 0.05), roughness=0.05)
        base = self.texture(body.get("$basetexture") or (name if not found else ""))
        if base is None and shader not in UNLIT:
            return self._missing(name, tint, alpha, blend, body)
        unlit = shader in UNLIT
        additive = vmt.flag(body, "$additive") or blend == "add"
        own_alpha = min(max(vmt.number(body.get("$alpha"), 1.0), 0.0), 1.0)
        see_through = vmt.flag(body, "$translucent") or own_alpha < 1 or additive or blend == "alpha"
        cutout = (vmt.flag(body, "$alphatest") or blend == "cutout") and not see_through
        shade = to_linear(vmt.color(body.get("$color"))) if body.get("$color") else np.ones(3)
        if body.get("$color2"):
            shade = shade * to_linear(vmt.color(body.get("$color2")))
        shade = shade * to_linear(tint)
        kind = "paint" if see_through else "cutout" if cutout else "opaque"
        look = Look(name, kind=kind, two_sided=vmt.flag(body, "$nocull"))
        if base is None:  # a plain colour
            pixels, look.size = np.full((8, 8, 4), 255, np.uint8), (8, 8)
        else:
            pixels, look.size = self._bytes(base), (base.width, base.height)
        opacity = alpha * own_alpha if see_through else 1.0
        if unlit:
            self._glow(look, name, pixels, shade, opacity, additive, see_through)
            return look
        rough, metal = self._feel(name, body)
        look.roughness, look.metallic = rough, metal
        look.color = (*map(float, np.minimum(shade, 4)), float(opacity))
        look.color_map = self.pictures.add(name, pixels if see_through or cutout else pixels[..., :3], "rgba8_srgb")
        look.seamless = vmt.number(body.get("$seamless_scale"), 0.0)
        self._feel_of_light(look, name, body, pixels, None if vertex_light else self._relief(body))
        second = self.texture(body.get("$basetexture2")) if shader == "worldvertextransition" else None
        if second is not None:
            look.emissive_map = self.pictures.add(body["$basetexture2"], self._bytes(second)[..., :3], "rgba8_srgb")
            look.layered = True
        elif vmt.flag(body, "$selfillum"):
            mask = self.texture(body.get("$selfillummask"))
            share = pixels[..., 3:] / 255 if mask is None else _resized(self._bytes(mask)[..., :1], pixels.shape) / 255
            light = to_srgb(to_linear(pixels[..., :3] / 255) * share)
            look.emissive = tuple(map(float, shade))
            look.emissive_map = self.pictures.add(name + "_glow", light, "rgba8_srgb")
        return look

    def _glow(self, look, name, pixels, shade, opacity, additive, see_through):
        """Unlit surfaces shine with their own picture."""
        color = to_linear(pixels[..., :3] / 255)
        cover = pixels[..., 3:] / 255
        if see_through:
            color = color * (cover if not additive or cover.min() < 1 else 1)
        look.emissive = tuple(map(float, shade * opacity))
        look.emissive_map = self.pictures.add(name, to_srgb(color), "rgba8_srgb")
        # Nothing of it is paint, so no light from elsewhere falls on it. A black metal reflects nothing.
        look.metallic, look.roughness = 1.0, 1.0
        look.color = (0.0, 0.0, 0.0, 0.0 if additive else float(opacity))
        if see_through and not additive or look.kind == "cutout":
            black = np.zeros_like(pixels)
            black[..., 3] = pixels[..., 3]
            look.color_map = self.pictures.add(name + "_cover", black, "rgba8_srgb")

    def _feel(self, name, body):
        prop = body.get("$surfaceprop", "")
        prop = prop.lower() if isinstance(prop, str) else ""
        if prop in FEEL and prop != "default":
            return FEEL[prop]
        for word, kind in WORDS:
            if word in name:
                return FEEL[kind]
        return FEEL["default"]

    def _relief(self, body):
        """The normal map, 0 to 1."""
        bump = self.texture(body.get("$bumpmap") or body.get("$normalmap"))
        if bump is None:
            return None
        pixels = self._bytes(bump)[..., :3] / 255
        if vmt.flag(body, "$ssbump"):
            # Three numbers say how much light arrives from the three directions of the lightmap.
            basis = np.array([[0.81649658, 0, 0.57735027], [-0.40824829, 0.70710678, 0.57735027], [-0.40824829, -0.70710678, 0.57735027]])
            n = pixels @ basis
        else:
            n = pixels * 2 - 1
        n[..., 2] = np.maximum(n[..., 2], 0.05)
        n = n / np.linalg.norm(n, axis=-1, keepdims=True)
        n[..., 1] *= -1  # Source has the green axis down
        return n * 0.5 + 0.5

    def _feel_of_light(self, look, name, body, pixels, normals):
        """Relief, and smoothness where the original reflects its surroundings. The packed form wants both in one size."""
        rough = self._shine(look, body, pixels)
        if rough is not None and normals is not None:
            shape = tuple(np.maximum(rough.shape[:2], normals.shape[:2]))
            rough, normals = _resized(rough, shape), _resized(normals, shape)
        if normals is not None:
            look.normal_map = self.pictures.add(name + "_normal", normals, "rgba8_linear")
        if rough is not None:
            look.roughness = float(rough.max())
            orm = np.ones((*rough.shape, 3))
            orm[..., 1] = rough / max(rough.max(), 1e-3)
            look.orm_map = self.pictures.add(name + "_orm", orm, "rgba8_linear")

    def _shine(self, look, body, pixels):
        if not body.get("$envmap") and not vmt.flag(body, "$phong"):
            return None
        strength = float(np.mean(np.clip(vmt.color(body.get("$envmaptint"), (1, 1, 1)), 0, 1))) if body.get("$envmap") else 0.3
        smooth = 0.5 - 0.35 * strength ** 0.5
        mask = self.texture(body.get("$envmapmask")) if body.get("$envmapmask") else None
        if mask is not None:
            share = self._bytes(mask)[..., 1] / 255.0
        elif vmt.flag(body, "$basealphaenvmapmask"):
            share = 1 - pixels[..., 3] / 255.0
        elif vmt.flag(body, "$normalmapalphaenvmapmask") and self.texture(body.get("$bumpmap")) is not None:
            share = self._bytes(self.texture(body.get("$bumpmap")))[..., 3] / 255.0
        else:
            share = np.ones((4, 4))
        return look.roughness + (min(smooth, look.roughness) - look.roughness) * np.clip(share, 0, 1)

    def _water(self, name, body):
        fog = to_linear(vmt.color(body.get("$fogcolor"), (0.1, 0.25, 0.3)))
        return Look(name, kind="water", color=(*map(float, np.clip(fog, 0.004, 0.6)), 0.6), roughness=0.05, normal_scale=0.25)

    def _missing(self, name, tint, alpha, blend, body):
        mean = self.reflectivity.get(name, (0.18, 0.18, 0.18))
        if "glass" in name:
            self.note(f"{name} is missing in the map: clear glass with a trace of the colour the map remembers stands in")
            return Look(name, kind="glass", color=(*(0.5 + 0.5 * np.array(mean) / max(*mean, 1e-3)), 0.1), roughness=0.05)
        look = self.stand_in(name, mean)
        self.note(f"{name} is missing in the map: {look.name} stands in, tinted with the colour the map remembers")
        look.color = (*(np.array(look.color[:3]) * to_linear(tint)), alpha)
        look.kind = {"add": "paint", "alpha": "paint", "cutout": "opaque", None: "opaque"}[blend]
        if vmt.flag(body, "$translucent"):
            look.kind = "paint"
        return look

    @staticmethod
    def _bytes(texture):
        p = texture.pixels
        return p if p.dtype == np.uint8 else np.rint(np.clip(np.concatenate([to_srgb(p[..., :3]), p[..., 3:]], axis=-1), 0, 1) * 255).astype(np.uint8)


def _resized(image, shape):
    y = np.arange(shape[0]) * image.shape[0] // shape[0]
    x = np.arange(shape[1]) * image.shape[1] // shape[1]
    return image[y][:, x]
