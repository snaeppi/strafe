"""Paints the material library: one function per entry of library.py.

Everything is periodic over one tile. Heights are in units and turn into normals, so relief has its
true physical size. Photographic sources are CC0, see assets.json.
"""

import functools
import hashlib
import pathlib

import numpy as np

import fetch_assets
import images
import places
from library import LIBRARY

SIZE = 2048
LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)


class Canvas:
    """One tile: pixel grids in units, seeded noise, and the maps being painted."""

    def __init__(self, name):
        self.name = name
        self.tile = LIBRARY[name].tile
        self.scale = SIZE / self.tile  # pixels per unit
        self.rng = np.random.default_rng(int(hashlib.sha256(name.encode()).hexdigest()[:8], 16))
        axis = (np.arange(SIZE, dtype=np.float32) + 0.5) / self.scale
        self.x, self.y = np.meshgrid(axis, axis)  # y grows down the image
        self.height = np.zeros((SIZE, SIZE), np.float32)
        self.slope = np.zeros((SIZE, SIZE, 2), np.float32)  # extra d(height)/d(right, up)
        self.color = np.ones((SIZE, SIZE, 3), np.float32)
        self.rough = np.full((SIZE, SIZE), 0.5, np.float32)
        self.metal = np.zeros((SIZE, SIZE), np.float32)
        self.ao = np.ones((SIZE, SIZE), np.float32)

    def noise(self, large, small, slope=1.0, stretch=(1, 1)):
        """Periodic noise with features between `small` and `large` units, zero mean, unit
        deviation. stretch lengthens the features along x or y."""
        f = np.fft.fftfreq(SIZE, 1 / self.scale).astype(np.float32)
        fx = np.fft.rfftfreq(SIZE, 1 / self.scale).astype(np.float32)
        k = np.hypot(fx[None, :] * stretch[0], f[:, None] * stretch[1])
        with np.errstate(divide="ignore", over="ignore"):
            gain = np.where(k > 0, k ** -(slope + 0.0), 0)
            gain = gain * np.exp(-(1 / np.maximum(k * large, 1e-6)) ** 4) * np.exp(-(k * small) ** 2)
        spectrum = np.fft.rfft2(self.rng.standard_normal((SIZE, SIZE), np.float32)) * gain
        out = np.fft.irfft2(spectrum, (SIZE, SIZE)).astype(np.float32)
        return (out - out.mean()) / out.std()

    def blur(self, field, radius):
        """Periodic Gaussian blur, radius in units."""
        f = np.fft.fftfreq(SIZE, 1 / self.scale)
        fx = np.fft.rfftfreq(SIZE, 1 / self.scale)
        gain = np.exp(-2 * (np.pi * radius) ** 2 * (fx[None, :] ** 2 + f[:, None] ** 2))
        return np.fft.irfft2(np.fft.rfft2(field) * gain, (SIZE, SIZE)).astype(np.float32)

    def slabs(self, width, height, stagger=0.0):
        """Rectangular grid. Returns (slab number, x and y inside the slab, distance to its edge)."""
        row = np.floor(self.y / height)
        shifted = (self.x + row * stagger * width) % self.tile
        column = np.floor(shifted / width)
        lx, ly = shifted - column * width, self.y - row * height
        edge = np.minimum(np.minimum(lx, width - lx), np.minimum(ly, height - ly))
        columns = round(self.tile / width)
        return (row * columns + column).astype(np.int32), lx, ly, edge

    def each(self, number, spread=1.0):
        """One random value per slab, uniform in -spread..spread."""
        return self.rng.uniform(-spread, spread, int(number.max()) + 1).astype(np.float32)[number]

    def dots(self, count, small, large):
        """Distance to the edge of random round spots in units, negative inside, and spot id."""
        out = np.full((SIZE, SIZE), 1e3, np.float32)
        centers = self.rng.uniform(0, self.tile, (count, 2))
        radii = small + (large - small) * self.rng.random(count) ** 3
        for (cx, cy), r in zip(centers, radii):
            reach = int((r + 1) * self.scale) + 2
            px, py = int(cx * self.scale), int(cy * self.scale)
            ix, iy = np.arange(px - reach, px + reach + 1), np.arange(py - reach, py + reach + 1)
            d = np.hypot((ix[None, :] + 0.5) / self.scale - cx,
                         (iy[:, None] + 0.5) / self.scale - cy) - r
            grid = np.ix_(iy % SIZE, ix % SIZE)
            out[grid] = np.minimum(out[grid], d)
        return out

    def chips(self, cell, keep):
        """Angular stone chips: (random number of the chip, distance to its edge in units, negative
        outside). `cell` is their typical spacing, `keep` the share of cells that hold one."""
        count = round(self.tile / cell)
        cell = self.tile / count
        seeds = (np.stack(np.meshgrid(np.arange(count), np.arange(count)), -1)
                 + self.rng.uniform(0.05, 0.95, (count, count, 2))).astype(np.float32) * cell
        column, row = (self.x / cell).astype(int), (self.y / cell).astype(int)
        around = [(i, j) for j in range(-2, 3) for i in range(-2, 3)]

        def offset(i, j):
            wrap = np.stack([(column + i) // count, (row + j) // count], -1) * self.tile
            seed = seeds[(row + j) % count, (column + i) % count] + wrap
            return (seed - np.stack([self.x, self.y], -1)).astype(np.float32)
        best = np.full((SIZE, SIZE), 1e9, np.float32)
        near, number = np.zeros((SIZE, SIZE, 2), np.float32), np.zeros((SIZE, SIZE), int)
        for i, j in around:
            d = offset(i, j)
            squared = (d ** 2).sum(-1)
            closer = squared < best
            best = np.where(closer, squared, best)
            near[closer] = d[closer]
            number = np.where(closer, (row + j) % count * count + (column + i) % count, number)
        edge = np.full((SIZE, SIZE), 1e9, np.float32)
        for i, j in around:
            d = offset(i, j)
            apart = np.sqrt(((d - near) ** 2).sum(-1))
            edge = np.minimum(edge, np.where(apart > 1e-3, ((d ** 2).sum(-1) - best)
                                             / (2 * np.maximum(apart, 1e-3)), 1e9))
        value = self.rng.random(count * count).astype(np.float32)[number]
        return value / keep, np.where(value < keep, edge, -1)

    def groove(self, edge, width, depth):
        """Rounded groove along slab edges. Returns 0..1 inside it and lowers the height."""
        inside = smooth(1 - edge / (width / 2))
        self.height -= inside * depth
        return inside

    def maps(self):
        h = self.height * self.scale
        dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2 + self.slope[..., 0]
        dy = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) / 2 + self.slope[..., 1]
        n = np.stack([-dx, -dy, np.ones_like(dx)], -1)
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
        orm = np.stack([self.ao, np.clip(self.rough, 0.04, 1), self.metal], -1)
        return images.to_srgb(self.color), n * 0.5 + 0.5, orm


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


@functools.lru_cache(maxsize=4)
def source(asset, pixels):
    """A photographic material scaled to `pixels` per repeat: colour divided by its mean, the mean,
    roughness, slopes. Band-limited, and still periodic."""
    if f"{asset}_color" in fetch_assets.MANIFEST:
        def load(kind):
            return images.read(fetch_assets.fetch(f"{asset}_{kind}"))
    else:
        archive = fetch_assets.fetch(asset)
        names = {"color": "_Color.jpg", "normal": "_NormalGL.jpg", "rough": "_Roughness.jpg"}

        def load(kind):
            return images.read(archive, names[kind])
    color = shrink(images.to_linear(load("color")), pixels)
    normal = load("normal") * 2 - 1
    slope = shrink(-normal[..., :2] / np.maximum(normal[..., 2:], 0.1), pixels)
    slope -= slope.mean((0, 1))
    average = color.mean((0, 1))
    return np.maximum(color / average, 0), average, shrink(load("rough")[..., :1], pixels)[..., 0], slope


def shrink(image, pixels):
    """Periodic resampling to a smaller or larger square through the Fourier transform."""
    h, w = image.shape[:2]
    keep = min(pixels, h, w)
    half = keep // 2
    out = np.empty((pixels, pixels, image.shape[2]), np.float32)
    for c in range(image.shape[2]):
        full = np.fft.fft2(image[..., c])
        part = np.zeros((pixels, pixels), complex)
        for a in (slice(0, half), slice(-half, None)):
            for b in (slice(0, half), slice(-half, None)):
                part[a, b] = full[a, b]
        out[..., c] = np.fft.ifft2(part).real * (pixels * pixels / (h * w))
    return out


def sample(maps, x, y):
    """Looks up periodic maps at integer pixel positions."""
    size = maps[0].shape[0]
    ix, iy = np.floor(x).astype(np.int64) % size, np.floor(y).astype(np.int64) % size
    return [m[iy, ix] for m in maps]


def per_slab(canvas, maps, number, lx, ly, mirror=True):
    """Gives every slab its own cut of the source, so neighbours never match."""
    count = int(number.max()) + 1
    size = maps[0].shape[0]
    ox, oy = canvas.rng.integers(0, size, (2, count))
    flip = canvas.rng.integers(0, 2, count) if mirror else np.zeros(count, int)
    x = np.where(flip[number], -lx, lx) * canvas.scale + ox[number]
    y = ly * canvas.scale + oy[number]
    out = sample(maps, x, y)
    slope = out[-1].copy()
    slope[..., 0] *= np.where(flip[number], -1, 1)
    return out[:-1] + [slope]


def detiled(canvas, maps, patch=40.0):
    """Covers the tile with the small source without repetition, by cross-fading between random
    shifts along the contours of a smooth noise field."""
    field = canvas.noise(patch * 3, patch, 1.0) * 2.2 + 40
    index = np.floor(field)
    blend = smooth((field - index - 0.35) / 0.3)
    shifts = canvas.rng.integers(0, maps[0].shape[0], (128, 2))
    px, py = canvas.x * canvas.scale, canvas.y * canvas.scale
    out = []
    first = sample(maps, px + shifts[index.astype(int) % 128, 0], py + shifts[index.astype(int) % 128, 1])
    second = sample(maps, px + shifts[(index.astype(int) + 1) % 128, 0],
                    py + shifts[(index.astype(int) + 1) % 128, 1])
    for a, b in zip(first, second):
        w = blend if a.ndim == 2 else blend[..., None]
        fade = np.sqrt((1 - w) ** 2 + w ** 2)
        middle = a.mean((0, 1))
        out.append(middle + ((a - middle) * (1 - w) + (b - middle) * w) / fade)
    return out


# ---- Materials. Colours are linear reflectance. ----

def concrete_panel(c):
    number, lx, ly, edge = c.slabs(128, 64)
    color, _, rough, slope = source("Concrete034", 1024)
    color, rough, slope = per_slab(c, [color, rough, slope], number, lx, ly)
    c.slope += slope * 0.55
    cloud = c.noise(90, 10, 1.4) * 0.030 + c.noise(12, 1, 1.0, (1, 0.35)) * 0.018
    streak = c.noise(200, 1.5, 0.6, (0.06, 1)) * 0.014
    tone = (1 + c.each(number, 0.06) + cloud + streak) * (color @ LUMA) ** 0.8
    c.color = tone[..., None] * np.array([0.43, 0.425, 0.41], np.float32)
    joint = c.groove(edge, 0.75, 0.32)
    pores = smooth(-c.dots(1500, 0.05, 0.42) / 0.12 + 0.3)
    c.height -= pores * 0.12
    tx, ty = np.abs(np.abs(lx - 64) - 40), np.abs(np.abs(ly - 32) - 16)
    hole = np.hypot(tx, ty)
    plug = smooth((1.15 - hole) / 0.2)
    ring = np.exp(-((hole - 1.35) / 0.3) ** 2)
    c.height -= plug * 0.5
    dark = np.clip(joint * 0.55 + pores * 0.35 + plug * 0.45 + ring * 0.08, 0, 0.8)
    c.color *= (1 - dark)[..., None]
    c.ao = 1 - np.clip(joint * 0.5 + plug * 0.5 + pores * 0.3, 0, 0.7)
    c.rough = 0.56 + (rough - rough.mean()) * 0.5 + cloud * 1.2 + joint * 0.2


def concrete_board(c):
    row_height, length = 8.0, 128.0
    row = np.floor(c.y / row_height).astype(int)
    shift = c.rng.integers(0, 16, 32) * 8.0
    lx = (c.x + shift[row]) % c.tile
    column = np.floor(lx / length).astype(int)
    number = row * 2 + column
    lx, ly = lx - column * length, c.y - row * row_height
    color, _, rough, slope = source("wood_textured_concrete", 576)
    # The boards stand upright in the photograph, so turn it on its side.
    turned = [np.rot90(color), np.rot90(rough), np.rot90(np.stack([-slope[..., 1], slope[..., 0]], -1))]
    color, rough, slope = per_slab(c, [np.ascontiguousarray(m) for m in turned], number, lx, ly, False)
    c.slope += slope * 0.8
    c.height += c.each(number, 0.11)
    grain = c.noise(40, 0.25, 0.7, (0.05, 1))
    c.height += grain * 0.012
    seam = smooth(1 - np.minimum(ly, row_height - ly) / 0.22)
    butt = smooth(1 - np.minimum(lx, length - lx) / 0.2)
    c.height += seam * 0.16 - butt * 0.12
    cloud = c.noise(110, 12, 1.4) * 0.035
    tone = (color @ LUMA) ** 0.7 * (1 + c.each(number, 0.075) + cloud + grain * 0.012)
    tone *= 1 - seam * 0.10 - butt * 0.3
    pores = smooth(-c.dots(900, 0.05, 0.35) / 0.12 + 0.3)
    c.height -= pores * 0.1
    c.color = (tone * (1 - pores * 0.4))[..., None] * np.array([0.40, 0.392, 0.372], np.float32)
    c.ao = 1 - np.clip(butt * 0.35 + pores * 0.3, 0, 0.6)
    c.rough = 0.68 + (rough - rough.mean()) * 0.4 - cloud


def concrete_floor(c):
    number, lx, ly, edge = c.slabs(128, 128)
    color, _, rough, slope = source("Concrete034", 1024)
    color, rough, slope = per_slab(c, [color, rough, slope], number, lx, ly)
    c.slope += slope * 0.12
    cloud = c.noise(80, 6, 1.5)
    speck = c.noise(1.2, 0.18, 0.0)
    tone = (color @ LUMA) ** 1.3 * (1 + c.each(number, 0.04) + cloud * 0.045)
    tone *= 1 + np.clip(speck - 1.2, 0, 2) * 0.10 - np.clip(-speck - 1.4, 0, 2) * 0.12
    cut = c.groove(edge, 0.35, 0.3)
    c.color = (tone * (1 - cut * 0.7))[..., None] * np.array([0.34, 0.335, 0.325], np.float32)
    c.ao = 1 - cut * 0.6
    c.rough = np.clip(0.27 + cloud * 0.035 + (rough - rough.mean()) * 0.5, 0.16, 0.6) + cut * 0.4


def travertine(c):
    number, lx, ly, edge = c.slabs(128, 64, stagger=0.5)
    color, average, rough, slope = source("Travertine009", 1024)
    color, rough, slope = per_slab(c, [color, rough, slope], number, lx, ly)
    c.slope += slope * 0.35
    c.color = color ** 0.9 * average * 0.86 * (1 + c.each(number, 0.05))[..., None]
    vein = c.noise(60, 0.4, 0.8, (0.12, 1))
    pits = smooth((c.noise(3, 0.25, 0.3, (0.35, 1)) + vein * 0.9 - 2.7) / 0.35)
    c.height -= pits * 0.10
    joint = c.groove(edge, 0.3, 0.22)
    c.color *= (1 - pits * 0.32 - joint * 0.45)[..., None]
    c.ao = 1 - np.clip(pits * 0.3 + joint * 0.5, 0, 0.7)
    c.rough = 0.36 + vein * 0.025 + pits * 0.3 + joint * 0.3


def plaster(c):
    maps = source("Plaster001", 512)
    color, rough, slope = detiled(c, [maps[0], maps[2], maps[3]])
    c.slope += slope * 0.22
    c.height += c.noise(60, 8, 1.6) * 0.06
    cloud = c.noise(120, 6, 1.4)
    tone = (color @ LUMA) ** 0.35 * (1 + cloud * 0.012)
    c.color = tone[..., None] * np.array([0.80, 0.785, 0.75], np.float32)
    c.rough = 0.74 + cloud * 0.02


def rock(c):
    color, _, rough, slope = source("cliff_side", 1024)
    color, rough, slope = detiled(c, [color, rough, slope], 90)
    broad = c.noise(500, 60, 1.2, (0.35, 1))
    tone = np.clip(color @ LUMA, 0.05, 2.2) ** 0.75 * (1 + broad * 0.10)
    warm = np.clip(0.5 + broad * 0.25, 0, 1)[..., None]
    c.color = tone[..., None] * (np.array([0.30, 0.285, 0.265], np.float32) * warm
                                 + np.array([0.265, 0.27, 0.275], np.float32) * (1 - warm))
    c.slope += slope * 0.9
    c.ao = np.clip(0.55 + 0.45 * smooth((tone - 0.4) / 0.5), 0, 1)
    c.rough = np.clip(0.80 + (rough - rough.mean()) * 0.5, 0.5, 1)


def basalt(c):
    number, lx, ly, edge = c.slabs(64, 64)
    color, _, rough, slope = source("Granite002A", 384)
    color, rough, slope = detiled(c, [color, rough, slope], 30)
    grain = np.clip(color @ LUMA, 0.2, 2)
    cloud = c.noise(70, 5, 1.4)
    tone = 0.040 * grain ** 0.9 * (1 + c.each(number, 0.22) + cloud * 0.06)
    joint = c.groove(edge, 0.55, 0.3)
    tone *= 1 - joint * 0.7
    c.color = tone[..., None] * np.array([0.97, 1.0, 1.05], np.float32)
    c.slope += slope * 0.2
    c.height += c.noise(1.5, 0.2, 0.5) * 0.004
    c.slope += np.stack([c.each(number, 0.003), c.each(number, 0.003)], -1)
    c.ao = 1 - joint * 0.5
    c.rough = 0.38 + c.each(number, 0.045) + cloud * 0.02 + (grain - 1) * 0.06 + joint * 0.3


def terrazzo(c):
    stones = np.array([[0.74, 0.72, 0.68], [0.74, 0.72, 0.68], [0.68, 0.64, 0.57], [0.40, 0.385, 0.36],
                       [0.30, 0.29, 0.28], [0.060, 0.060, 0.065], [0.46, 0.29, 0.13], [0.36, 0.135, 0.075],
                       [0.17, 0.22, 0.17]], np.float32)
    _, _, _, edge = c.slabs(128, 128)
    cloud, grain = c.noise(90, 8, 1.4), c.noise(1.5, 0.15, 0.2)
    c.color = (1 + cloud * 0.015 + grain * 0.03)[..., None] * np.array([0.64, 0.605, 0.54], np.float32)
    for cell, keep, gap in ((0.8, 0.45, 0.08), (1.6, 0.50, 0.12), (3.4, 0.42, 0.30)):
        value, inside = c.chips(cell, keep)
        cover = smooth((inside - gap + grain * 0.05) / 0.10)[..., None]
        stone = stones[(np.clip(value, 0, 0.999) * len(stones)).astype(int)]
        shade = 0.88 + 0.24 * (value * 97 % 1) + grain * 0.05
        c.color += (stone * shade[..., None] - c.color) * cover
    strip = smooth((0.3 - edge) / 0.08)
    c.color += (np.array([0.70, 0.50, 0.24], np.float32) - c.color) * strip[..., None]
    c.metal = strip
    c.rough = np.clip(0.20 + cloud * 0.012 + grain * 0.008, 0.12, 0.5) + strip * 0.08


def marble(c):
    number, lx, ly, edge = c.slabs(128, 128)
    color, average, rough, slope = source("Marble012", 1400)
    color, slope = per_slab(c, [color, slope], number, lx, ly)
    c.color = color ** 1.15 * average * (1 + c.each(number, 0.02))[..., None]
    joint = c.groove(edge, 0.4, 0.2)
    c.color = np.clip(c.color, 0, 0.88) * (1 - joint * 0.65)[..., None]
    c.slope += np.stack([c.each(number, 0.002), c.each(number, 0.002)], -1)
    c.ao = 1 - joint * 0.4
    c.rough = 0.13 + c.noise(60, 4, 1.3) * 0.015 + joint * 0.3


def oak(c):
    rows, height = 16, 12.0
    row = np.floor(c.y / height).astype(int)
    shift = c.rng.integers(0, 24, rows) * 8.0
    lx, ly = (c.x + shift[row]) % c.tile, c.y - row * height
    pixels = round(73 * c.scale)
    color, average, rough, slope = source("oak_veneer_01", pixels)
    turned = [np.rot90(color), np.rot90(rough), np.rot90(np.stack([-slope[..., 1], slope[..., 0]], -1))]
    color, rough, slope = per_slab(c, [np.ascontiguousarray(m) for m in turned], row, lx, ly, False)
    c.color = color ** 1.1 * average * (1 + c.each(row, 0.13))[..., None]
    c.color *= np.array([1.0, 0.93, 0.84], np.float32)
    c.slope += slope * 0.5
    edge = np.minimum(np.minimum(ly, height - ly), np.minimum(lx, c.tile - lx))
    gap = c.groove(edge, 0.32, 0.22)
    c.color *= (1 - gap * 0.75)[..., None]
    c.ao = 1 - gap * 0.6
    c.rough = 0.42 + (rough - rough.mean()) * 0.6 + c.each(row, 0.03) + gap * 0.2


def brass(c):
    fine = c.noise(30, 0.07, 0.35, (0.012, 1))
    broad = c.noise(60, 1.0, 0.8, (0.04, 1))
    cloud = c.noise(70, 5, 1.4)
    c.slope[..., 1] += fine * 0.030
    tone = 1 + fine * 0.03 + broad * 0.012 + cloud * 0.006
    c.color = tone[..., None] * np.array([0.74, 0.535, 0.245], np.float32)
    c.metal[:] = 1
    c.rough = 0.27 + fine * 0.02 + broad * 0.008 + cloud * 0.006


def steel(c):
    c.height += c.noise(1.6, 0.35, 0.8) * 0.0022
    cloud = c.noise(50, 3, 1.4)
    c.color = (1 + cloud * 0.012)[..., None] * np.full(3, 0.80, np.float32)
    c.rough = 0.36 + cloud * 0.022


def aluminium(c):
    grain = c.noise(0.5, 0.08, 0.0)
    cloud = c.noise(60, 4, 1.4)
    c.slope += np.stack([grain, np.roll(grain, 977, 1)], -1) * 0.02
    c.color = (1 + grain * 0.03 + cloud * 0.004)[..., None] * np.full(3, 0.86, np.float32)
    c.metal[:] = 1
    c.rough = 0.33 + cloud * 0.005


def ramp_tile(c):
    number, lx, ly, edge = c.slabs(32, 32)
    _, _, _, far = c.slabs(128, 128)
    joint = np.maximum(c.groove(edge, 0.6, 0.10), smooth((0.8 - far) / 0.12))  # bold every 128
    c.height -= smooth(1 - edge / 0.9) * 0.02
    cloud = c.noise(90, 4, 1.4)
    c.height += c.noise(10, 1.5, 1.2) * 0.0025
    c.slope += np.stack([c.each(number, 0.0022), c.each(number, 0.0022)], -1)
    tone = 0.68 * (1 + c.each(number, 0.035) + cloud * 0.006)
    tone += (0.24 - tone) * joint
    c.color = tone[..., None] * np.array([1.0, 0.995, 0.98], np.float32)
    c.ao = 1 - joint * 0.3
    c.rough = np.clip(0.20 + c.each(number, 0.02) + cloud * 0.010, 0.1, 0.5) + joint * 0.4


def glazed_tile(c):
    number, lx, ly, edge = c.slabs(8, 8)
    wobble = c.noise(5, 0.6, 1.2)
    edge = edge + wobble * 0.05
    grout = smooth((0.20 - edge) / 0.10)
    pillow = smooth(1 - edge / 0.9)
    c.height += wobble * 0.012 - pillow * 0.10 - grout * 0.12
    c.slope += np.stack([c.each(number, 0.022), c.each(number, 0.022)], -1)
    shade = np.clip(0.5 + c.each(number, 0.42) + c.noise(6, 0.5, 1.0) * 0.09 + pillow * 0.25, 0, 1.2)
    deep, light = np.array([0.008, 0.050, 0.135]), np.array([0.045, 0.240, 0.400])
    glaze = deep + (light - deep) * shade[..., None] ** 1.5
    c.color = (glaze + (np.array([0.42, 0.41, 0.39]) - glaze) * grout[..., None]).astype(np.float32)
    c.ao = 1 - grout * 0.35
    c.rough = 0.09 + c.each(number, 0.02) + grout * 0.6


def key(name):
    """Changes when the recipe could give a different result."""
    here = pathlib.Path(__file__).resolve()
    text = b"".join((here.parent / f).read_bytes() for f in ("textures.py", "library.py", "images.py"))
    return hashlib.sha256(name.encode() + text).hexdigest()[:12]


def build(name):
    """Paths of the colour, normal and ORM images of a library entry, painting them if needed."""
    folder = places.CACHE / "textures" / f"{name}-{key(name)}"
    paths = [folder / f"{name}_{kind}.png" for kind in ("color", "normal", "orm")]
    if not all(p.exists() for p in paths):
        print(f"painting {name}", flush=True)
        folder.mkdir(parents=True, exist_ok=True)
        canvas = Canvas(name)
        globals()[name](canvas)
        for path, pixels, seed in zip(paths, canvas.maps(), (None, 1, None)):
            images.write_png(path.with_suffix(".part"), pixels, seed)
            path.with_suffix(".part").rename(path)
    return paths
