"""The sky behind a map: from the six pictures a Source sky is made of, or one of our own."""

import dataclasses

import numpy as np

import look
import sky
import vmt

# Right, up and forward of the six pictures as seen from the middle of the box, in the order rt lf bk ft up dn.
SIDES = {"rt": ((0, -1, 0), (0, 0, 1), (1, 0, 0)), "lf": ((0, 1, 0), (0, 0, 1), (-1, 0, 0)),
         "bk": ((1, 0, 0), (0, 0, 1), (0, 1, 0)), "ft": ((-1, 0, 0), (0, 0, 1), (0, -1, 0)),
         "up": ((0, -1, 0), (-1, 0, 0), (0, 0, 1)), "dn": ((0, -1, 0), (1, 0, 0), (0, 0, -1))}


@dataclasses.dataclass
class Heaven:
    pixels: np.ndarray  # equirect as bmap.h has it, linear
    note: str = ""


def build(files, looks, name, stand_in):
    """stand_in: (name of one of our skies, azimuth its sun would have, brightness)."""
    pictures = {side: _side(files, looks, f"skybox/{name}{side}") for side in SIDES}
    if sum(p is not None for p in pictures.values()) >= 5:
        largest = max(p.shape[0] for p in pictures.values() if p is not None)
        return Heaven(_panorama(pictures, int(np.clip(2 * largest, 512, 2048))))
    own, azimuth, brightness = stand_in
    file, facts = sky.build(dataclasses.make_dataclass("Settings", ["name", "sun_azimuth", "sun_strength", "sky_strength", "sun_color"])(
        own, azimuth, 1.0, 1.0, None))
    return Heaven(sky.small(file, facts, 4096) * brightness, f"the sky {name} is not in the map: our sky '{own}' stands in")


def _side(files, looks, name):
    found = vmt.load(files, name)
    body = found[1] if found else {}
    texture = looks.texture(body.get("$hdrbasetexture") or body.get("$basetexture") or name) or looks.texture(body.get("$basetexture") or name)
    if texture is None:
        return None
    p = texture.pixels
    color = p[..., :3].astype(np.float32) if p.dtype != np.uint8 else look.to_linear(p[..., :3] / 255).astype(np.float32)
    return color * vmt.color(body.get("$color"), (1, 1, 1))


def _panorama(pictures, height):
    theta, phi = sky.directions(height, 2 * height)
    sine = np.sin(theta)[:, None]
    direction = np.stack([sine * np.cos(phi)[None], sine * np.sin(phi)[None], np.repeat(np.cos(theta)[:, None], 2 * height, 1)], axis=-1)
    out = np.zeros((height, 2 * height, 3), np.float32)
    facing = np.stack([direction @ np.array(SIDES[s][2], float) for s in SIDES], axis=0)
    chosen = facing.argmax(axis=0)
    for i, side in enumerate(SIDES):
        picture = pictures[side]
        at = chosen == i
        if picture is None:
            continue
        d = direction[at]
        right, up, forward = (np.array(v, float) for v in SIDES[side])
        depth = d @ forward
        h, w = picture.shape[:2]
        # A texture may be a half with only the upper part of the side. It then covers that part.
        whole = max(h, w)
        x = np.clip((d @ right / depth * 0.5 + 0.5) * w - 0.5, 0, w - 1)
        y = np.clip((0.5 - d @ up / depth * 0.5) * whole - 0.5, 0, h - 1)
        x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
        x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
        fx, fy = (x - x0)[:, None], (y - y0)[:, None]
        out[at] = (picture[y0, x0] * (1 - fx) + picture[y0, x1] * fx) * (1 - fy) + (picture[y1, x0] * (1 - fx) + picture[y1, x1] * fx) * fy
    return out
