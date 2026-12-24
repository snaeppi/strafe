"""Decodes Valve texture files (.vtf) into numpy arrays.

The low-resolution copy is skipped, and of the main picture the largest mip of the first frame is read.
"""

import struct

import numpy as np

_NAMES = ["RGBA8888", "ABGR8888", "RGB888", "BGR888", "RGB565", "I8", "IA88", "P8", "A8", "RGB888_BLUESCREEN",
          "BGR888_BLUESCREEN", "ARGB8888", "BGRA8888", "DXT1", "DXT3", "DXT5", "BGRX8888", "BGR565", "BGRX5551",
          "BGRA4444", "DXT1_ONEBITALPHA", "BGRA5551", "UV88", "UVWQ8888", "RGBA16161616F", "RGBA16161616"]
_BITS = {"RGBA8888": 32, "ABGR8888": 32, "RGB888": 24, "BGR888": 24, "RGB565": 16, "I8": 8, "IA88": 16, "A8": 8,
         "ARGB8888": 32, "BGRA8888": 32, "DXT1": 4, "DXT3": 8, "DXT5": 8, "BGRX8888": 32, "BGR565": 16,
         "BGRX5551": 16, "BGRA4444": 16, "DXT1_ONEBITALPHA": 4, "BGRA5551": 16, "UV88": 16, "UVWQ8888": 32,
         "RGBA16161616F": 64, "RGBA16161616": 64}
# Order of the bytes in memory, by channel of the result.
_BYTES = {"RGBA8888": (0, 1, 2, 3), "ABGR8888": (3, 2, 1, 0), "RGB888": (0, 1, 2), "BGR888": (2, 1, 0),
          "ARGB8888": (1, 2, 3, 0), "BGRA8888": (2, 1, 0, 3), "BGRX8888": (2, 1, 0), "UVWQ8888": (0, 1, 2, 3)}


class BadTexture(Exception):
    pass


class Texture:
    """pixels: rows x columns x 4, uint8, or float32 for half floats. reflectivity: linear mean colour."""

    def __init__(self, data):
        if len(data) < 64 or data[:4] != b"VTF\0":
            raise BadTexture("not a Valve texture")
        major, minor, header = struct.unpack_from("<3I", data, 4)
        self.width, self.height, self.flags, self.frames = struct.unpack_from("<2HI H", data, 16)
        self.reflectivity = struct.unpack_from("<3f", data, 32)
        code, mips, low, low_w, low_h = struct.unpack_from("<iBi2B", data, 52)
        if not 0 <= code < len(_NAMES) or _NAMES[code] not in _BITS or not 0 < self.width <= 8192 or \
                not 0 < self.height <= 8192 or not 1 <= mips <= 14:
            raise BadTexture(f"format {code}, {self.width} x {self.height} is not supported")
        self.format = _NAMES[code]
        start = header + (_size("DXT1", low_w, low_h) if low >= 0 and low_w and low_h else 0)
        if minor >= 3:  # the picture is one of several resources, listed behind the header
            count, = struct.unpack_from("<I", data, 68)
            for i in range(min(count, 32)):
                tag, offset = struct.unpack_from("<4sI", data, 80 + 8 * i)
                if tag[:3] == b"\x30\0\0":
                    start = offset
        faces = 6 if self.flags & 0x4000 else 1
        # Mips lie from small to large, and in a mip one frame after the other.
        size = _size(self.format, self.width, self.height)
        for level in range(1, mips):
            start += _size(self.format, max(self.width >> level, 1), max(self.height >> level, 1)) * max(self.frames, 1) * faces
        body = data[start:start + size]
        if len(body) < size:
            raise BadTexture("the picture is cut off")
        self.pixels = _decode(body, self.format, self.width, self.height)

    @property
    def opaque(self):
        return self.pixels.shape[2] < 4 or self.pixels[..., 3].min() >= (250 if self.pixels.dtype == np.uint8 else 0.98)


def _size(name, width, height):
    if name.startswith("DXT"):
        return max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * _BITS[name] * 2
    return width * height * _BITS[name] // 8


def _decode(body, name, width, height):
    raw = np.frombuffer(body, np.uint8)
    out = np.full((height, width, 4), 255, np.uint8)
    if name.startswith("DXT"):
        return _blocks(raw, name, width, height)
    if name in _BYTES:
        order = _BYTES[name]
        out[..., :len(order)] = raw.reshape(height, width, -1)[..., list(order)]
    elif name == "I8":
        out[..., :3] = raw.reshape(height, width, 1)
    elif name == "A8":
        out[..., 3] = raw.reshape(height, width)
    elif name == "IA88":
        out[..., :3], out[..., 3] = raw.reshape(height, width, 2)[..., :1], raw.reshape(height, width, 2)[..., 1]
    elif name == "UV88":
        out[..., :2] = raw.reshape(height, width, 2)
    elif name == "RGBA16161616F":
        return raw.view("<f2").reshape(height, width, 4).astype(np.float32)
    elif name == "RGBA16161616":
        # Light with 4096 for full, as skies store it.
        return raw.view("<u2").reshape(height, width, 4).astype(np.float32) / [4096, 4096, 4096, 65535]
    else:
        v = raw.view("<u2").reshape(height, width).astype(np.uint32)
        def bits(shift, count):
            return ((v >> shift) & ((1 << count) - 1)) * 255 // ((1 << count) - 1)
        if name in ("RGB565", "BGR565"):
            channels = [bits(0, 5), bits(5, 6), bits(11, 5)]
        elif name == "BGRA4444":
            channels = [bits(0, 4), bits(4, 4), bits(8, 4), bits(12, 4)]
        else:
            channels = [bits(0, 5), bits(5, 5), bits(10, 5)] + ([bits(15, 1)] if name == "BGRA5551" else [])
        if name.startswith("BGR"):
            channels[0], channels[2] = channels[2], channels[0]
        for i, c in enumerate(channels):
            out[..., i] = c
    return out


def _blocks(raw, name, width, height):
    """DXT1, DXT3 and DXT5: 4 x 4 pixels at a time."""
    across, down = max(1, (width + 3) // 4), max(1, (height + 3) // 4)
    blocks = raw.reshape(across * down, -1)
    color = blocks[:, -8:]
    ends = color[:, :4].copy().view("<u2").astype(np.int32)
    palette = np.zeros((len(blocks), 4, 4), np.int32)
    for i in range(2):
        c = ends[:, i]
        r, g, b = c >> 11, (c >> 5) & 63, c & 31
        palette[:, i, :3] = np.stack([(r * 255 + 15) // 31, (g * 255 + 31) // 63, (b * 255 + 15) // 31], axis=1)
    palette[..., 3] = 255
    four = (ends[:, 0] > ends[:, 1])[:, None] if name.startswith("DXT1") else np.ones((len(blocks), 1), bool)
    a, b = palette[:, 0, :3], palette[:, 1, :3]
    palette[:, 2, :3] = np.where(four, (2 * a + b) // 3, (a + b) // 2)
    palette[:, 3, :3] = np.where(four, (a + 2 * b) // 3, 0)
    palette[:, 3, 3] = np.where(four[:, 0], 255, 0)
    index = color[:, 4:].copy().view("<u4")[:, 0]
    choice = (index[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    pixels = np.take_along_axis(palette, choice[..., None].astype(np.int64), axis=1).astype(np.uint8)
    if name == "DXT3":
        words = blocks[:, :8].copy().view("<u8")[:, 0]
        pixels[..., 3] = ((words[:, None] >> (4 * np.arange(16, dtype=np.uint64))) & np.uint64(15)).astype(np.uint8) * 17
    elif name == "DXT5":
        a0, a1 = blocks[:, 0].astype(np.int32), blocks[:, 1].astype(np.int32)
        eight = a0 > a1
        ramp = np.zeros((len(blocks), 8), np.int32)
        ramp[:, 0], ramp[:, 1] = a0, a1
        for i in range(2, 8):
            ramp[:, i] = np.where(eight, ((8 - i) * a0 + (i - 1) * a1) // 7,
                                  ((6 - i) * a0 + (i - 1) * a1) // 5 if i < 6 else (0 if i == 6 else 255))
        padded = np.zeros((len(blocks), 8), np.uint8)
        padded[:, :6] = blocks[:, 2:8]
        words = padded.view("<u8")[:, 0]
        choice = ((words[:, None] >> (3 * np.arange(16, dtype=np.uint64))) & np.uint64(7)).astype(np.int64)
        pixels[..., 3] = np.take_along_axis(ramp, choice, axis=1)
    grid = pixels.reshape(down, across, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(down * 4, across * 4, 4)
    return grid[:height, :width].copy()
