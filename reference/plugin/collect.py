#!/usr/bin/env python3
"""Copies the probe's recordings to reference/data, keeping only the columns compare.cpp and a reader need.

Usage: collect.py <run output folder> <data folder>
"""
import csv
import pathlib
import sys

KEEP = "tick yaw forward side buttons x y z vx vy vz ground ducked ducking ducktime stamina viewz".split()


def short(value):
    return value.rstrip("0").rstrip(".") if "." in value else value


source, target = map(pathlib.Path, sys.argv[1:3])
target.mkdir(exist_ok=True)
for path in sorted(source.glob("*.csv")):
    with open(path) as src, open(target / path.name, "w") as out:
        if path.stem == "traces":
            out.write(src.read())
            continue
        rows = csv.DictReader(src)
        out.write(",".join(KEEP) + "\n")
        for row in rows:
            out.write(",".join(short(row[k]) for k in KEEP) + "\n")
