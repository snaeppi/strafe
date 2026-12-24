#!/usr/bin/env python3
"""Downloads the CC0 source files listed in assets.json into build/cache/assets and checks them.

    python3 tools/mapkit/fetch_assets.py [asset ...]     default: everything missing
"""

import hashlib
import json
import pathlib
import sys

import places
import web

HERE = pathlib.Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "assets.json").read_text())


def path_of(asset):
    return places.CACHE / "assets" / asset / MANIFEST[asset]["url"].split("=")[-1].split("/")[-1]


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(asset):
    """Path of the verified local file, downloading it first if needed."""
    entry, path = MANIFEST[asset], path_of(asset)
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    print(f"fetching {asset} from {entry['url']}", flush=True)
    web.get(entry["url"], partial)
    found = digest(partial)
    if found != entry["sha256"]:
        partial.unlink()
        raise RuntimeError(f"{asset}: checksum is {found}, expected {entry['sha256']}")
    partial.rename(path)
    return path


if __name__ == "__main__":
    for name in sys.argv[1:] or MANIFEST:
        print(fetch(name))
