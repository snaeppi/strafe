"""Compares the game renderer with path-traced references from the same cameras.

    blender -b --factory-startup --python tools/mapkit/compare.py -- <map> [camera ...]

Needs references (tools/build_maps.sh <map> --reference) and the `shot` tool (SHOT, default
build/mapkit/render/shot). Writes build/reference/<map>/<camera>-compare.png with the game on the
left, the reference in the middle and their ratio on the right: grey is equal, red is where the game
is brighter, blue where it is darker, full colour at a factor of 2. The game's fog is left out,
because the reference has none.
"""

import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import images  # noqa: E402

SHOT = os.environ.get("SHOT", ROOT / "build/mapkit/render/shot")
LUMA = np.array([0.2126, 0.7152, 0.0722])
P3 = np.array([[0.8224622, 0.1775380, 0.0], [0.0331942, 0.9668058, 0.0],
               [0.0170826, 0.0723974, 0.9105199]])
STOPS = -1.5  # darker than in the game, so that little reaches the bent part of the tone curve


def tone(x):
    """The curve of render/shaders/post.metal at headroom 1."""
    s = np.clip(x / 0.2, 0, 1)
    s = s * s * (3 - 2 * s)
    toe = x * ((np.maximum(x, 1e-6) / 0.2) ** 0.3 * (1 - s) + s)
    t = np.maximum(x - 0.5, 0) / 0.5
    return np.where(x < 0.5, toe, 0.5 + 0.5 * t / (1 + t ** 1.5) ** (1 / 1.5))


def vignette(h, w):
    y, x = np.mgrid[0:h, 0:w]
    x, y = ((x + 0.5) / w - 0.5) * w / h, (y + 0.5) / h - 0.5
    t = np.clip((x * x + y * y - 0.05) / 1.05, 0, 1)
    return (1 - 0.28 * t * t * (3 - 2 * t))[..., None]


def to_scene(picture, exposure):
    """Linear scene radiance from a screenshot."""
    shown = np.linspace(0, 6, 6000)
    display = images.to_linear(picture) @ P3.T
    bent = np.interp(display, tone(shown), shown)
    return np.maximum(bent @ np.linalg.inv(P3).T, 0) / vignette(*picture.shape[:2]) / exposure


def to_picture(scene, exposure):
    display = tone(np.maximum(scene * exposure * vignette(*scene.shape[:2]) @ P3.T, 0))
    return images.to_srgb(display @ np.linalg.inv(P3).T)


def run(name, chosen):
    folder, out = ROOT / "build/maps" / name, ROOT / "build/reference" / name
    data = bytearray((folder / "map.bmap").read_bytes())
    import bmap
    import struct
    entry = {}
    for i in range(struct.unpack_from("<4I", data)[2]):
        tag, _, offset, _ = struct.unpack_from("<4sIQQ", data, 16 + 24 * i)
        entry[tag.decode()] = offset
    exposure = struct.unpack_from(bmap.LAYOUT["ENVI"][0], data, entry["ENVI"])[7]
    struct.pack_into("<f", data, entry["ENVI"] + 44, 0.0)  # fog_density
    fogless = folder / "compare.bmap"
    fogless.write_bytes(data)
    for camera in json.loads((folder / "cameras.json").read_text()):
        path = out / f"{camera['name']}.exr"
        if chosen and camera["name"] not in chosen or not path.exists():
            continue
        reference = images.read(path)
        h, w = reference.shape[:2]
        pictures = []
        for stops in (STOPS, 0):
            shot = out / f"{camera['name']}-game{'' if stops == 0 else '-dark'}.png"
            command = [SHOT, fogless, "--eye", *camera["eye"], "--yaw", camera["yaw"],
                       "--pitch", camera["pitch"], "--fov", camera["fov"], "--size", w, h,
                       "--exposure", stops, "-o", shot] + (["--no-bloom"] if stops else [])
            subprocess.run([str(c) for c in command], check=True, stderr=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL)
            pictures.append(images.read(shot))
        game = to_scene(pictures[0], exposure * 2 ** STOPS)
        a, b = game @ LUMA, reference @ LUMA
        ratio = a / np.maximum(b, 1e-4)
        fair = (b > 0.02) & (b * exposure * 2 ** STOPS < 0.9)
        middle = np.exp(np.median(np.log(np.maximum(ratio[fair], 1e-3))))
        spread = np.percentile(ratio[fair], (5, 25, 75, 95))
        print(f"{name}/{camera['name']}: game / reference median {middle:.3f}, middle half "
              f"{spread[1]:.3f} to {spread[2]:.3f}, 5-95% {spread[0]:.3f} to {spread[3]:.3f}",
              flush=True)
        t = np.clip(np.log2(np.maximum(ratio, 1e-3)), -1, 1)[..., None]
        heat = 0.5 + 0.5 * np.where(t > 0, t * [1, -1, -1], -t * [-1, -1, 1])
        sheet = np.hstack([pictures[1], to_picture(reference, exposure), heat])
        images.write_png(out / f"{camera['name']}-compare.png", sheet.astype(np.float32))
        np.savez_compressed(out / f"{camera['name']}-linear.npz", game=game.astype(np.float16),
                            reference=reference.astype(np.float16))
    fogless.unlink()


if __name__ == "__main__":
    arguments = sys.argv[sys.argv.index("--") + 1:]
    run(arguments[0], arguments[1:])
