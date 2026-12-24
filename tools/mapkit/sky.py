"""Sky panoramas: real cloudscapes from Poly Haven (CC0) with the sun taken out.

The sun's energy is measured from the photograph and becomes the runtime sun, so direct light, sky
light and the visible sky belong together. Layout as in bmap.h: u = 0.5 looks along +x and grows
towards -y, the top row is straight up.
"""

import hashlib
import json
import math
import pathlib

import numpy as np

import fetch_assets
import images
import places

LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
SKIES = {
    "cumulus": "kloofendal_48d_partly_cloudy_puresky",      # sun 48 degrees high, crisp clouds
    "summer": "sunflowers_puresky",                         # 43 degrees, many small clouds
    "clear": "qwantani_late_afternoon_puresky",             # 19 degrees, warm, cloudless
    "golden": "table_mountain_1_puresky",                   # 13 degrees, large lit clouds
    "sunset": "wasteland_clouds_puresky",                   # 8 degrees, soft teal and yellow
    "dusk": "drackenstein_quarry_puresky",                  # 6 degrees, dim grey and orange
    "blue_hour": "drackenstein_quarry_puresky",             # painted, see TWILIGHT. A moon is its sun
}
# The two noon photographs have a colour cast and a dull violet horizon. They are graded: clouds and
# clear sky get the colours below, and the horizon fades into bright haze as in Blender's physical
# sky, where it is about five times as bright as the zenith and almost colourless.
GRADED = ("cumulus", "summer")
CLOUD, CLEAR = (1.0, 1.0, 0.98), (0.50, 1.0, 2.0)
NOON_SUN = (1.06, 1.0, 0.88)
HAZE, HAZE_LIGHT, HAZE_ANGLE = (0.93, 1.0, 1.06), 6.5, 6.5  # colour, times clear sky, degrees
# The hour after sunset. Only the clouds come from the photograph. Colours by height in degrees, towards
# the afterglow and opposite it, where the shadow of the earth lies under a band of rose.
TWILIGHT = ("blue_hour",)
AFTERGLOW = ((-1.5, (0.042, 0.062, 0.125)), (0.2, (0.36, 0.17, 0.17)), (1.4, (1.90, 0.62, 0.19)), (2.5, (1.62, 0.66, 0.26)), (6, (0.90, 0.56, 0.38)),
             (11, (0.45, 0.43, 0.46)), (18, (0.215, 0.315, 0.47)), (30, (0.110, 0.205, 0.39)),
             (50, (0.058, 0.120, 0.275)), (90, (0.034, 0.074, 0.190)))
SHADOW = ((-1.5, (0.042, 0.062, 0.125)), (0, (0.090, 0.125, 0.230)), (4, (0.105, 0.140, 0.255)), (9, (0.190, 0.170, 0.300)),
          (15, (0.170, 0.190, 0.335)), (25, (0.090, 0.148, 0.310)), (45, (0.052, 0.106, 0.255)),
          (90, (0.034, 0.074, 0.190)))
MOON, MOONLIGHT = (-128, 24), (0.74, 0.87, 1.0)  # degrees to the left of the afterglow and up, colour
MOON_SHARE = 1.7  # light on a surface that faces the moon, times what the sky gives level ground
DISC = 1.2            # degrees around the sun that count as direct light
FULL_SUN = 3.0        # brightest stored value of a white surface outdoors
SUN_RADIUS = 0.00465  # radians


def build(settings):
    """(file, facts). facts: size, sun_direction, sun_radiance, horizon."""
    if settings.name not in SKIES:
        raise ValueError(f"no sky '{settings.name}'. Have: {', '.join(SKIES)}")
    recipe = pathlib.Path(__file__).read_bytes() + repr(settings).encode()
    stem = places.CACHE / "sky" / f"{settings.name}-{hashlib.sha256(recipe).hexdigest()[:12]}"
    file, facts = stem.with_suffix(".rgba16f"), stem.with_suffix(".json")
    if not facts.exists():
        stem.parent.mkdir(parents=True, exist_ok=True)
        print(f"preparing sky {settings.name}", flush=True)
        pixels, found = _prepare(settings)
        rgba = np.ones((*pixels.shape[:2], 4), np.float16)
        rgba[..., :3] = pixels
        rgba.tofile(file)
        facts.write_text(json.dumps(found))
    return file, json.loads(facts.read_text())


def directions(h, w):
    """Unit direction of every pixel, as separate polar and azimuth arrays."""
    theta = (np.arange(h, dtype=np.float32) + 0.5) / h * np.pi
    phi = np.pi - (np.arange(w, dtype=np.float32) + 0.5) / w * 2 * np.pi
    return theta, phi


def _prepare(settings):
    sky = images.read(fetch_assets.fetch(SKIES[settings.name])).copy()
    h, w = sky.shape[:2]
    light = sky @ LUMA
    row, column = np.unravel_index(light[:h // 2].argmax(), (h // 2, w))
    theta, phi = directions(h, w)
    if settings.sun_azimuth is not None:
        shift = round((phi[column] - math.radians(settings.sun_azimuth)) / (2 * np.pi) * w)
        sky, light = np.roll(sky, shift, 1), np.roll(light, shift, 1)
        column = (column + shift) % w
    sun = np.array([math.sin(theta[row]) * math.cos(phi[column]),
                    math.sin(theta[row]) * math.sin(phi[column]), math.cos(theta[row])])
    sine, cosine = np.sin(theta)[:, None], np.cos(theta)[:, None]
    toward = sine * (np.cos(phi) * sun[0] + np.sin(phi) * sun[1])[None, :] + cosine * sun[2]
    away = np.degrees(np.arccos(np.clip(toward, -1, 1)))
    solid_angle = (np.pi / h) * (2 * np.pi / w) * sine
    ring = float(light[(away > DISC) & (away < 1.6 * DISC)].mean())
    near = away < 1.6 * DISC
    kept = sky.copy()
    kept[near] *= np.minimum(1, ring / np.maximum(light[near], 1e-6))[:, None]
    direct = ((sky - kept) * (solid_angle * toward)[..., None])[near].sum(0) / np.pi

    if settings.name in TWILIGHT:
        kept = _twilight(sky, theta, np.degrees(phi - phi[column]))
        turn, height = phi[column] + math.radians(MOON[0]), math.radians(MOON[1])
        sun = np.array([math.cos(height) * math.cos(turn), math.cos(height) * math.sin(turn), math.sin(height)])
    if settings.name in GRADED:
        kept = _grade(kept, theta, away)
        direct = _luminous(NOON_SUN) * float(direct @ LUMA)

    upper = h // 2
    flat = (kept[:upper] * (solid_angle * cosine)[:upper, :, None]).sum((0, 1)) / np.pi
    if settings.name in TWILIGHT:
        direct = _luminous(MOONLIGHT) * float(flat @ LUMA) * MOON_SHARE
    scale = FULL_SUN / max(float(direct @ LUMA), float((flat + direct * sun[2]) @ LUMA))
    direct = direct * scale * settings.sun_strength
    if settings.sun_color:
        tint = np.array(settings.sun_color)
        direct = tint / float(tint @ LUMA) * float(direct @ LUMA)
    kept *= scale * settings.sky_strength
    band = kept[upper - round(h * 4 / 180):upper].mean((0, 1))
    return kept, {"width": w, "height": h, "sun_direction": [float(c) for c in sun],
                  "sun_radiance": [float(c) for c in direct], "horizon": [float(c) for c in band]}


def _luminous(color):
    return np.array(color, np.float32) / float(np.array(color) @ LUMA)


def _grade(sky, theta, away):
    """Moves the photograph's cloud and clear-sky colours to CLOUD and CLEAR and adds haze."""
    height = 90 - np.degrees(theta)
    rows = np.flatnonzero((height > 25) & (height < 65))[::4]
    picked = sky[rows][:, ::4][away[rows][:, ::4] > 50]
    light = picked @ LUMA
    clear = picked[light < np.percentile(light, 15)].mean(0)
    cloud = picked[light > np.percentile(light, 92)].mean(0)
    keep = np.array([1.0, 0.45, 0.10])  # a warm third colour that the grading leaves alone
    before = np.stack([_luminous(cloud), _luminous(clear), _luminous(keep)], 1)
    after = np.stack([_luminous(CLOUD), _luminous(CLEAR), _luminous(keep)], 1)
    sky = np.maximum(sky @ (after @ np.linalg.inv(before)).T.astype(np.float32), 0)
    haze = _luminous(HAZE) * float(clear @ LUMA) * HAZE_LIGHT
    amount = 0.92 * np.exp(-np.maximum(height, 0) / HAZE_ANGLE)[:, None, None]
    return (sky + (haze - sky) * amount).astype(np.float32)


def _twilight(photo, theta, turn):
    """Paints a clear twilight and puts the photograph's clouds into it. turn: degrees to the left of
    the afterglow, per column."""
    height, turn = 90 - np.degrees(theta), (turn + 180) % 360 - 180
    def bands(knots):
        at, colors = np.array([k[0] for k in knots]), np.array([k[1] for k in knots])
        return np.stack([np.interp(height, at, c) for c in colors.T], -1)[:, None].astype(np.float32)
    near = np.exp(-(turn / 65) ** 2).astype(np.float32)[None, :, None]
    clear = bands(SHADOW) * (1 - near) + bands(AFTERGLOW) * near
    light = np.log(np.maximum(photo @ LUMA, 1e-4))
    cloud = np.clip(light - _blurred(light, 9), -1.2, 1.2)
    # Condensation trails cross the photograph here.
    cloud *= 1 - 0.92 * np.outer(_window(height, 16, 41, 5), _window(turn, -72, 34, 10))
    low = near * np.exp(-np.maximum(height, 0) / 24)[:, None, None]  # clouds the afterglow still reaches
    lit = np.array([1.10, 0.46, 0.46]) * low + np.array([0.19, 0.24, 0.39]) * (1 - low)
    dark, bright = np.maximum(-cloud, 0)[..., None], np.maximum(cloud, 0)[..., None]
    out = clear * np.exp(np.array([-1.45, -1.2, -0.85]) * dark) + lit * (1 - np.exp(-0.8 * bright))
    dice = np.random.default_rng(5)
    count, (h, w) = 2600, light.shape
    rows = np.arccos(dice.uniform(0.25, 0.999, count)) / np.pi * h
    stars = np.zeros((h, w), np.float32)
    stars[rows.astype(int), dice.integers(0, w, count)] = 0.10 + 1.1 * dice.random(count) ** 7
    veil = np.exp(-4 * np.abs(cloud)) * (1 - near[..., 0] * 0.8) * \
        np.clip((height - 14) / 40, 0, 1)[:, None]
    return (out + (stars * veil)[..., None] * [0.9, 0.95, 1.1]).astype(np.float32)


def _window(x, lo, hi, soft):
    """1 between lo and hi, fading to 0 over `soft` outside."""
    return np.clip(1 - np.maximum(lo - x, x - hi) / soft, 0, 1).astype(np.float32)


def _blurred(field, radius):
    """Gaussian blur of a panorama, radius in degrees."""
    h, w = field.shape
    both = np.vstack([field, field[::-1]])
    fy, fx = np.fft.fftfreq(2 * h) * h / 180, np.fft.rfftfreq(w) * w / 360
    gain = np.exp(-2 * (np.pi * radius) ** 2 * (fx[None, :] ** 2 + fy[:, None] ** 2))
    return np.fft.irfft2(np.fft.rfft2(both) * gain, both.shape)[:h].astype(np.float32)


def small(file, facts, width=2048):
    """Reduced panorama for the light bake, as float RGB."""
    full = np.memmap(file, np.float16, "r", shape=(facts["height"], facts["width"], 4))
    step = facts["width"] // width
    h, w = facts["height"] // step, facts["width"] // step
    return np.asarray(full[..., :3], np.float32).reshape(h, step, w, step, 3).mean((1, 3))
