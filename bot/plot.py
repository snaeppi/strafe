"""Plots how a replay moves: yaw, yaw rate, speed, height, keys, and the path from above.

    python3 bot/plot.py <map folder> <replay> <out.png> [--from SECONDS] [--to SECONDS] [--simulate PATH]

Needs matplotlib, and the `simulate` tool from core/.
"""

import argparse
import csv
import math
import pathlib
import struct
import subprocess
import tempfile

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

TICK = {0: 0.015, 1: 0.01, 2: 0.015}  # by preset
INK, MUTED, GRID = "#1f2430", "#6b7280", "#e5e7eb"
BLUE, ORANGE = "#2563c9", "#d9622b"


def read_replay(path):
    data = pathlib.Path(path).read_bytes()
    _, _, preset, ticks, name_length, count = struct.unpack_from("<6I", data)
    commands = list(struct.iter_unpack("<ffbbBB", data[24 + name_length:]))
    assert len(commands) == count
    return TICK[preset], ticks, commands


def trace(simulate, folder, replay):
    with tempfile.TemporaryDirectory() as scratch:
        out = pathlib.Path(scratch) / "trace.csv"
        subprocess.run([simulate, "--trace", str(pathlib.Path(folder) / "map.bmap"), replay, str(out)],
                       check=True, stdout=subprocess.DEVNULL)
        return [{k: float(v) for k, v in row.items()} for row in csv.DictReader(out.open())]


def main():
    here = pathlib.Path(__file__).resolve().parents[1]
    p = argparse.ArgumentParser()
    p.add_argument("folder"), p.add_argument("replay"), p.add_argument("out")
    p.add_argument("--from", dest="start", type=float, default=0)
    p.add_argument("--to", dest="end", type=float, default=1e9)
    p.add_argument("--simulate", default=str(here / "build/release/core/simulate"))
    a = p.parse_args()

    tick, finish, commands = read_replay(a.replay)
    rows = trace(a.simulate, a.folder, a.replay)[1:]
    picked = [i for i in range(len(rows)) if a.start <= i * tick <= a.end]
    time = [i * tick for i in picked]
    yaw = [c[0] for c in commands]
    rate = [0] + [(b - a_) / tick for a_, b in zip(yaw, yaw[1:])]
    accel = [0, 0] + [(b - a_) / tick for a_, b in zip(rate[1:], rate[2:])]  # from the first known rate
    heading = [math.degrees(math.atan2(r["vy"], r["vx"])) for r in rows]
    heading = [y + math.remainder(h - y, 360) for h, y in zip(heading, yaw)]  # next to the view

    plt.rcParams.update({"font.size": 9, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
                         "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True,
                         "grid.color": GRID, "axes.spines.top": False, "axes.spines.right": False})
    figure, axes = plt.subplots(8, 1, figsize=(16, 21), height_ratios=[3, 2, 1.6, 2, 2, 1.2, 1.2, 4])
    pick = lambda values: [values[i] for i in picked]
    axes[0].plot(time, pick(heading), color=ORANGE, lw=1, label="direction of travel")
    axes[0].plot(time, pick(yaw), color=BLUE, lw=1.5, label="view")
    axes[0].legend(loc="upper right", frameon=False)
    axes[1].plot(time, pick(rate), color=BLUE, lw=1)
    axes[2].plot(time, pick(accel), color=BLUE, lw=0.8)
    axes[3].plot(time, pick([math.hypot(r["vx"], r["vy"]) for r in rows]), color=BLUE, lw=1.5)
    axes[4].plot(time, pick([r["z"] for r in rows]), color=BLUE, lw=1.5)
    names = ("forward", "right", "left", "jump", "duck")
    held = (lambda c: c[2] > 0, lambda c: c[3] > 0, lambda c: c[3] < 0, lambda c: c[4] & 1, lambda c: c[4] & 2)
    for lane, down in enumerate(held):
        axes[5].fill_between(time, lane + 0.1, lane + 0.9, where=[bool(down(commands[i])) for i in picked],
                             color=BLUE, lw=0, step="post")
    axes[5].set_yticks([k + 0.5 for k in range(5)], names)
    axes[6].plot(time, pick([c[1] for c in commands]), color=BLUE, lw=1.5)
    axes[6].invert_yaxis()
    labels = ("yaw, degrees", "yaw rate, deg/s", "yaw accel, deg/s²", "speed, u/s", "feet height",
              "keys", "pitch (down is down)")
    for axis, label in zip(axes, labels):
        axis.set_ylabel(label)
        axis.margins(x=0)
        axis.sharex(axes[0])
    axes[6].set_xlabel("seconds")

    path = axes[7]
    path.plot(pick([r["x"] for r in rows]), pick([r["y"] for r in rows]), color=BLUE, lw=1.5)
    route = [tuple(map(float, l.split())) for l in (pathlib.Path(a.folder) / "route.txt").read_text().splitlines() if l.strip()]
    path.scatter([r[0] for r in route], [r[1] for r in route], s=14, color=ORANGE, label="route points", zorder=3)
    path.set_aspect("equal", adjustable="datalim")
    path.legend(loc="best", frameon=False)
    path.set_ylabel("from above")
    figure.suptitle(f"{pathlib.Path(a.replay).name}: {finish * tick:.2f} s", color=INK, y=0.995)
    figure.tight_layout()
    figure.savefig(a.out, dpi=80)
    peak = max(map(abs, rate)), max(map(abs, accel))
    print(f"wrote {a.out}. Peak yaw rate {peak[0]:.0f} deg/s, peak yaw acceleration {peak[1]:.0f} deg/s²")


main()
