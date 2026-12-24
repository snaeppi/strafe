"""Image files as numpy arrays, top row first. Runs inside Blender, which decodes the inputs."""

import struct
import zipfile
import zlib

import bpy
import numpy as np


def read(path, member=None):
    """Values as stored in the file (8-bit files give 0..1, not linearised), shape (h, w, 3)."""
    if member:
        with zipfile.ZipFile(path) as archive:
            data = archive.read(next(n for n in archive.namelist() if n.endswith(member)))
        path = path.parent / member.lstrip("_")
        path.write_bytes(data)
    image = bpy.data.images.load(str(path))
    image.colorspace_settings.name = "Non-Color"
    w, h = image.size
    pixels = np.empty(w * h * 4, np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(h, w, 4)[::-1, :, :3]


def to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def write_png(path, pixels, seed=None):
    """8-bit PNG from 0..1 values. A seed adds sub-step noise, which hides banding in normals."""
    values = np.clip(pixels, 0, 1) * 255
    if seed is not None:
        values = values + np.random.default_rng(seed).random(values.shape, np.float32) - 0.5
    raw = np.clip(np.rint(values), 0, 255).astype(np.uint8)
    h, w, channels = raw.shape
    rows = raw.reshape(h, w * channels)
    up = np.vstack([rows[:1], rows[1:] - rows[:-1]])
    data = np.hstack([np.full((h, 1), 2, np.uint8), up]).tobytes()

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    header = struct.pack(">2I5B", w, h, 8, {1: 0, 3: 2, 4: 6}[channels], 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
                     chunk(b"IDAT", zlib.compress(data, 6)) + chunk(b"IEND", b""))
