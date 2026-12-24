#!/usr/bin/env python3
"""Screenshots of a built map from its own cameras, taken by the game renderer.

    python3 tools/mapkit/shots.py <map> [camera ...] [--size W H] [--exposure stops] [--fixed]

The exposure adapts to dark places as it does in the game. --fixed keeps the map's own exposure.

Needs the `shot` tool (SHOT, default build/mapkit/render/shot). Writes build/shots/<map>/<camera>.png.
"""

import argparse
import json
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
SHOT = os.environ.get("SHOT", ROOT / "build/mapkit/render/shot")

parser = argparse.ArgumentParser()
parser.add_argument("map")
parser.add_argument("cameras", nargs="*")
parser.add_argument("--size", nargs=2, type=int, default=(1512, 982))
parser.add_argument("--exposure", type=float, default=0)
parser.add_argument("--fixed", action="store_true")
options = parser.parse_args()
source, target = ROOT / "build/maps" / options.map, ROOT / "build/shots" / options.map
target.mkdir(parents=True, exist_ok=True)
for camera in json.loads((source / "cameras.json").read_text()):
    if options.cameras and camera["name"] not in options.cameras:
        continue
    picture = target / f"{camera['name']}{'-fixed' if options.fixed else ''}.png"
    command = [SHOT, source / "map.bmap", "--eye", *camera["eye"], "--yaw", camera["yaw"],
               "--pitch", camera["pitch"], "--fov", camera["fov"], "--size", *options.size,
               "--exposure", options.exposure, "-o", picture] + ([] if options.fixed else ["--adapt"])
    subprocess.run([str(c) for c in command], check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    print(picture)
