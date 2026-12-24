#!/usr/bin/env python3
"""Prints the job list for plugin/probe.sp: every scripted input the real server is asked to run.

Usage: scenarios.py > jobs.txt
"""
import math
import random

JUMP, DUCK, WALK = 1, 2, 4
STOCK = {"sv_airaccelerate": 10, "sv_enablebunnyhopping": 0, "sv_autobunnyhopping": 0, "stamina": 1}
BHOP = {"sv_airaccelerate": 1000, "sv_enablebunnyhopping": 1, "sv_autobunnyhopping": 1, "stamina": 0}
SURF = {"sv_airaccelerate": 150, "sv_enablebunnyhopping": 1, "sv_autobunnyhopping": 1, "stamina": 0}
PRESETS = {"stock": STOCK, "bhop": BHOP, "surf": SURF}
REST = 0.03125


def scenario(preset, name, start, ticks, velocity=(0, 0, 0), settle=100, interval=0.015):
    print(f"scenario {preset}-{name}")
    print("interval", interval)
    for key, value in PRESETS[preset].items():
        print(f"stamina {value}" if key == "stamina" else f"cvar {key} {value}")
    print("start", *(round(v, 5) for v in start), *velocity, settle)
    for yaw, forward, side, buttons in ticks:
        yaw = (yaw + 180) % 360 - 180
        print(f"tick {yaw:.6f} 0 {forward} {side} {buttons}")


def hold(count, yaw=0.0, forward=0, side=0, buttons=0):
    return [(yaw, forward, side, buttons)] * count


def turn(count, yaw, rate, forward=0, side=0, buttons=0):
    return [(yaw + rate * i, forward, side, buttons) for i in range(count)]


def strafes(count, period, rate, buttons=0, yaw=0.0, forward=0):
    """Turns left while strafing left, then right while strafing right, `period` ticks each."""
    out = []
    for i in range(count):
        side = -1 if (i // period) % 2 == 0 else 1
        out.append((yaw, forward, side, buttons))
        yaw += -side * rate
    return out


def tapped(ticks, every, button=JUMP):
    """Presses the button on every nth tick."""
    return [(y, f, s, b | (button if i % every == 0 else 0)) for i, (y, f, s, b) in enumerate(ticks)]


def fuzz(seed, count):
    rng = random.Random(seed)
    out, yaw = [], rng.uniform(-180, 180)
    while len(out) < count:
        length, rate = rng.randint(2, 40), rng.choice([0, 0, rng.uniform(-5, 5)])
        forward, side = rng.choice([1, 1, 0, -1]), rng.choice([0, 0, -1, 1])
        buttons = sum(b for b, p in ((JUMP, 0.4), (DUCK, 0.25), (WALK, 0.1)) if rng.random() < p)
        out += turn(length, yaw, rate, forward, side, buttons)
        yaw += rate * length
    return out[:count]


def main():
    flat = (0, 0, REST)
    # Ground movement.
    scenario("stock", "run-stop", flat, hold(100, forward=1) + hold(80))
    scenario("stock", "walk-stop", flat, hold(100, forward=1, buttons=WALK) + hold(80))
    scenario("stock", "duckwalk-stop", flat, hold(40, buttons=DUCK) + hold(100, forward=1, buttons=DUCK) + hold(60, buttons=DUCK))
    scenario("stock", "duck-and-walk-key", flat, hold(40, buttons=DUCK) + hold(100, forward=1, buttons=DUCK | WALK))
    scenario("stock", "run-diagonal-back", flat, hold(80, forward=1, side=1) + hold(80, forward=-1) + hold(80, side=-1))
    scenario("stock", "ground-turns", flat, hold(80, forward=1) + hold(40, 90, 1) + hold(40, -90, 1) + hold(40, -45, 1)
             + turn(80, 0, 2.5, 1, -1) + turn(80, 200, -4, 1, 1))
    scenario("stock", "prestrafe", flat, hold(60, forward=1) + turn(150, 0, 1.5, 1, -1))
    scenario("stock", "overspeed-friction", flat, hold(40, forward=1) + hold(60), velocity=(900, 200, 0))
    # Duck timing.
    scenario("stock", "duck-hold", flat, hold(10) + hold(60, buttons=DUCK) + hold(40))
    scenario("stock", "duck-partial", flat, hold(5) + hold(10, buttons=DUCK) + hold(30) + hold(20, buttons=DUCK) + hold(5)
             + hold(40, buttons=DUCK) + hold(6) + hold(40, buttons=DUCK) + hold(40))
    scenario("stock", "duck-tap", flat, tapped(hold(80, forward=1), 4, DUCK) + hold(40))
    scenario("stock", "duck-while-running", flat, hold(60, forward=1) + hold(60, forward=1, buttons=DUCK) + hold(60, forward=1))
    # Jumps.
    scenario("stock", "jump-stand", flat, hold(5) + hold(1, buttons=JUMP) + hold(70))
    scenario("stock", "jump-held", flat, hold(5) + hold(150, buttons=JUMP))
    scenario("stock", "jump-ducked", flat, hold(50, buttons=DUCK) + hold(1, buttons=DUCK | JUMP) + hold(80, buttons=DUCK))
    scenario("stock", "jump-in-duck-transition", flat, hold(10, buttons=DUCK) + hold(3, buttons=DUCK | JUMP) + hold(70))
    scenario("stock", "jump-in-unduck-transition", flat, hold(50, buttons=DUCK) + hold(3) + tapped(hold(90), 2))
    scenario("stock", "jump-spam", flat, hold(60, forward=1) + tapped(hold(400, forward=1), 2))
    scenario("stock", "jump-then-duck-air", flat, hold(5) + hold(1, buttons=JUMP) + hold(10) + hold(20, buttons=DUCK) + hold(50))
    scenario("stock", "jump-duck-land-ducked", flat, hold(5) + hold(1, buttons=JUMP) + hold(10) + hold(60, buttons=DUCK) + hold(40))
    scenario("stock", "jump-duck-taps-air", flat, hold(5) + hold(1, buttons=JUMP) + tapped(hold(60), 7, DUCK) + hold(20))
    scenario("stock", "duck-with-jump", flat, hold(60, forward=1) + hold(50, forward=1, buttons=JUMP | DUCK) + hold(40))
    scenario("stock", "hop-limit", (0, 0, 20), tapped(hold(200, forward=1), 2), velocity=(500, 0, -100))
    scenario("bhop", "hop-no-limit", (0, 0, 20), hold(200, forward=1, buttons=JUMP), velocity=(500, 0, -100))
    scenario("bhop", "jump-held", flat, hold(5) + hold(300, buttons=JUMP))
    scenario("bhop", "duck-hops", flat, hold(60, forward=1) + tapped(hold(300, buttons=JUMP), 9, DUCK))
    # Air strafing, high above the floor, then as chained hops.
    for preset in PRESETS:
        for rate in (0.5, 1.5, 4):
            scenario(preset, f"air-strafe-{rate}", (-2000, -2600, 3000), strafes(120, 30, rate), velocity=(250, 0, 0))
        scenario(preset, "air-turn-w", (-2000, -2600, 3000), turn(100, 0, 2, 1), velocity=(300, 0, 0))
        scenario(preset, "air-half-sideways", (-2000, -2600, 3000), turn(100, 0, 2, 1, -1), velocity=(300, 0, 0))
    scenario("stock", "air-ducked-strafe", (-2000, -2600, 3000), strafes(100, 25, 1.5, DUCK), velocity=(250, 0, 0))
    scenario("bhop", "strafe-hops", (-3000, -2600, REST), hold(60, forward=1) + strafes(500, 45, 1.2, JUMP))
    scenario("surf", "strafe-hops", (-3000, -2600, REST), hold(60, forward=1) + strafes(500, 45, 1.2, JUMP))
    scenario("stock", "strafe-hops", (-3000, -2600, REST), hold(60, forward=1) + tapped(strafes(400, 24, 1.2), 2))
    # Falling, speed cap.
    scenario("stock", "long-fall", (500, 0, 7000), hold(330), velocity=(100, 0, 0))
    scenario("surf", "speed-cap", (-7000, -2600, 3000), hold(60), velocity=(3400, 3600, 0))
    # Steps, slopes, crates, walls.
    scenario("stock", "stairs-16-up-down", (900, 0, REST), hold(160, forward=1) + hold(160, 180, 1))
    scenario("stock", "stairs-18-up-down", (900, 640, REST), hold(160, forward=1) + hold(160, 180, 1))
    scenario("stock", "stairs-diagonal", (900, -60, REST), hold(200, 20, 1))
    scenario("bhop", "stairs-hops", (700, 0, REST), hold(300, forward=1, buttons=JUMP))
    scenario("stock", "ledge-19", (900, 1150, REST), hold(100, forward=1))
    scenario("stock", "slope-half", (900, -640, REST), hold(200, forward=1) + hold(160, 180, 1))
    scenario("stock", "slope-1-1", (900, -1024, REST), hold(120, forward=1) + hold(80) + hold(100, 180, 1))
    scenario("stock", "slope-steep", (900, -1408, REST), hold(120, forward=1) + hold(60, 20, 1))
    scenario("surf", "slope-land-fast", (700, -640, 300), hold(120), velocity=(900, 0, -500))
    scenario("bhop", "slope-hops", (600, -640, REST), hold(250, forward=1, buttons=JUMP))
    scenario("stock", "slope-side", (1200, -640, 100), hold(60) + hold(60, 90, 1) + hold(60, 60, 1))
    scenario("stock", "low-ceiling", (-1200, 0, REST), hold(40, buttons=DUCK) + hold(150, forward=1, buttons=DUCK)
             + hold(60) + hold(30, forward=1) + tapped(hold(60, forward=1), 6) + hold(400, forward=1))
    scenario("stock", "crate-56-jump", (-1650, 0, REST), hold(5, forward=1) + hold(1, forward=1, buttons=JUMP) + hold(80, forward=1))
    scenario("stock", "crate-64-duckjump", (-1700, 640, REST), hold(20, forward=1) + hold(1, forward=1, buttons=JUMP)
             + hold(60, forward=1, buttons=DUCK) + hold(40, forward=1))
    scenario("stock", "crate-64-no-duck", (-1700, 640, REST), hold(20, forward=1) + hold(1, forward=1, buttons=JUMP) + hold(80, forward=1))
    scenario("stock", "crate-drop", (-1400, 0, 56 + REST), hold(100, 30, 1))
    scenario("stock", "corner", (-1600, 0, REST), hold(150, 180, 1) + hold(60, 170, 1) + hold(60, -150, 1) + hold(60, 0, 1))
    scenario("surf", "corner-air", (-1300, 40, 150), hold(80), velocity=(-900, 30, 200))
    scenario("stock", "wall-slide", (-1000, 3900, REST), hold(100, 60, 1) + hold(60, 110, 1))
    scenario("surf", "wall-slide-air", (-1000, 3900, 1000), strafes(100, 100, 0, yaw=60), velocity=(700, 600, 0))
    # Surfing: ride the ridge's -y face, strafing into it. The face looks towards -y, so "right" of +x is away.
    for preset in ("stock", "bhop", "surf"):
        scenario(preset, "surf-ride", (-7000, 1840, 3850), hold(350, 0, 0, -1), velocity=(800, 0, -200))
        scenario(preset, "surf-turns", (-7000, 1840, 3850), turn(100, 0, -0.2, 0, -1) + turn(150, -20, 0.25, 0, -1),
                 velocity=(1200, 0, 0))
    scenario("surf", "surf-other-side", (7000, 2256, 3850), hold(300, 180, 0, -1), velocity=(-900, 0, -300))
    scenario("surf", "surf-hard-landing", (-3000, 1840, 4400), hold(200, 0, 0, -1), velocity=(600, 0, -900))
    scenario("surf", "surf-face-on", (-3000, 1500, 3700), hold(120, 0, 0, -1), velocity=(300, 900, 0))
    scenario("surf", "surf-jump-held", (-7000, 1840, 3850), hold(200, 0, 0, -1, JUMP), velocity=(800, 0, -200))
    scenario("surf", "surf-ducked", (-7000, 1840, 3850), hold(200, 0, 0, -1, DUCK), velocity=(800, 0, -200))
    scenario("surf", "surf-over-top", (-3000, 1700, 3700), hold(150, 60, 1), velocity=(500, 700, 700))
    # Random input near the obstacles.
    for i, start in enumerate([(800, 0), (800, 640), (900, -640), (900, -1024), (900, -1408), (-1650, 0), (-1700, 640),
                               (-1100, 0), (-1700, 0), (3000, -1100)]):
        for preset in ("stock", "bhop"):
            scenario(preset, f"fuzz-{i}", (*start, REST), fuzz(i, 500))
    # The same movement code run with 100 tick steps, for the bhop preset.
    fast = dict(interval=0.01, settle=150)
    scenario("bhop", "100tick-run-stop", flat, hold(150, forward=1) + hold(120), **fast)
    scenario("bhop", "100tick-duck", flat, hold(5) + hold(70, buttons=DUCK) + hold(40) + hold(20, buttons=DUCK) + hold(40), **fast)
    scenario("bhop", "100tick-jump-held", flat, hold(5) + hold(300, buttons=JUMP), **fast)
    scenario("bhop", "100tick-strafe-hops", (-3000, -2600, REST), hold(80, forward=1) + strafes(600, 60, 0.8, JUMP), **fast)
    scenario("bhop", "100tick-surf", (-7000, 1840, 3850), hold(300, 0, 0, -1), velocity=(800, 0, -200), **fast)
    scenario("stock", "100tick-jump-spam", flat, hold(90, forward=1) + tapped(hold(300, forward=1), 2), **fast)
    for i, start in enumerate([(800, 0), (900, -640), (-1700, 640)]):
        scenario("bhop", f"100tick-fuzz-{i}", (*start, REST), fuzz(300 + i, 500), **fast)
    # Random input dropped onto the surf ridge, and near the obstacles with other seeds.
    for i in range(4):
        for preset in ("stock", "surf", "bhop"):
            scenario(preset, f"fuzz-ridge-{i}", (-5000 + 700 * i, (1840, 2256)[i % 2], 3900), fuzz(100 + i, 300),
                     velocity=(700 - 500 * (i % 3), 50, -100))
    for i, start in enumerate([(800, 100), (1300, 640, 72), (1300, -640, 200), (1100, -1024, 120), (-1780, 0), (3100, -760)]):
        scenario("surf", f"fuzz-more-{i}", (*start[:2], (start[2] if len(start) > 2 else 0) + REST), fuzz(200 + i, 400))
    surf_seams()
    traces()


def surf_seams():
    """Controlled rides that stay on ridges with many seams, both faces, both directions."""
    for ridge, y, top in (("seams", -1000, lambda x: 4096), ("wavy", 3200, lambda x: 5000 + 600 * math.cos(math.pi * x / 3072))):
        for speed in (400, 1000, 1800, 2600, 3400):
            for face in (-1, 1):  # which side of the ridge
                for way in (1, -1):  # along +x or -x
                    x = -5900 * way
                    # Hull edge about 3 units off the face, a quarter of the way down it.
                    start = (x, y + face * (96 + 16 + 3), top(x) - 144 + 2)
                    side = face * way
                    ticks = [((0 if way > 0 else 180) + face * way * 10 * math.sin(i / 25), 0,
                              side if i % 70 < 60 else 0, 0) for i in range(min(320, int(11500 / (speed * 0.015))))]
                    scenario("surf", f"{ridge}-{speed}-{'ny' if face < 0 else 'py'}-{'px' if way > 0 else 'nx'}",
                             start, ticks, velocity=(speed * way, 0, 0), settle=20)
    for i in range(6):
        scenario(("surf", "bhop")[i % 2], f"fuzz-seams-{i}", (-5000, (-1100, -900)[i % 2], 4050), fuzz(400 + i, 250),
                 velocity=(900 + 300 * i, 0, 0), settle=20)
        scenario(("surf", "bhop")[i % 2], f"fuzz-wavy-{i}", (-5000, (3100, 3300)[i % 2], 5400), fuzz(500 + i, 250),
                 velocity=(900 + 300 * i, 0, 0), settle=20)
    scenario("bhop", "tiles-strafe-hops", (-5000, -3350, 1000 + REST), hold(60, forward=1) + strafes(600, 45, 1.2, JUMP))
    scenario("stock", "tiles-run", (-5000, -3350, 1000 + REST), hold(200, forward=1) + hold(100, 30, 1, 1))
    scenario("bhop", "100tick-seams-ride", (-5900, -1115, 3954), hold(500, 0, 0, -1), velocity=(1500, 0, 0), interval=0.01)
    scenario("bhop", "100tick-wavy-ride", (-5900, 3085, 5440), hold(500, 0, 0, -1), velocity=(1500, 0, 0), interval=0.01)


def traces():
    """Hull sweeps through every obstacle, to compare collision on its own."""
    rng = random.Random(7)
    print("scenario traces")
    areas = [((900, -160, -10), (1700, 160, 220)), ((900, -800, -10), (1650, -480, 330)),
             ((900, -1200, -10), (1400, -860, 330)), ((900, -1570, -10), (1400, -1240, 330)),
             ((-1100, -200, -10), (-450, 200, 180)), ((-2050, -550, -10), (-1150, 550, 300)),
             ((2950, -1050, -10), (3250, -750, 360)), ((-300, 1600, 3450), (300, 2500, 4200))]
    for i in range(800):
        lo, hi = areas[i % len(areas)]
        a, b = ([round(rng.uniform(l, h), 3) for l, h in zip(lo, hi)] for _ in range(2))
        print("trace", *a, *b, rng.choice([62, 45]))
    # Sweeps that end just before, inside the 1/32 margin of, or just past a surface.
    for i in range(300):
        gap = round(rng.uniform(-0.04, 0.06), 4)
        x, y, back = (round(rng.uniform(l, h), 2) for l, h in ((-400, 400), (-400, 400), (0.1, 6)))
        if i % 3 == 0:  # floor
            print("trace", x, y, round(gap + back, 4), x + 1, y, gap, 62)
        elif i % 3 == 1:  # wall at y = 4096
            print("trace", x, round(4080 - gap - back, 4), 500, x + 1, round(4080 - gap, 4), 499, 62)
        else:  # -y face of the surf ridge, touched by the hull's +y lower edge
            ny, nz, y0, z0 = -0.83205029, 0.55470020, 1850 - 16, 3799
            print("trace", x, round(y0 + ny * (gap + back), 4), round(z0 + nz * (gap + back), 4),
                  x + 1, round(y0 + ny * gap, 4), round(z0 + nz * gap, 4), 62)


if __name__ == "__main__":
    main()
