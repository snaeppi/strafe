"""Maps from Momentum Mod's public list: the file, the people who made it, its difficulty and its timer zones."""

import hashlib
import json
import re

import bsp
import web

LIST = "https://api.momentum-mod.org/v1/maps/"
WANTED = "?expand=currentVersionWithZones,info,credits,leaderboards"
MODES = {1: "surf", 2: "bhop"}
MAIN_TRACK = 0


def checked(name):
    """The name if it is one. It becomes a part of paths and addresses."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise bsp.BadMap(f"'{name}' is not a map's name. Names look like surf_kitsune.")
    return name


def look_up(name):
    """What the list says about a map, in the form that lies next to a .bsp."""
    try:
        return describe(json.loads(web.get(LIST + checked(name) + WANTED)))
    except web.Unreachable as problem:
        if problem.status == 404:
            raise bsp.BadMap(f"Momentum Mod has no map named {name}. Names look like surf_kitsune.") from None
        raise bsp.BadMap(f"Momentum Mod's map list cannot be read now: {problem}") from None


def describe(entry):
    version = entry["currentVersion"]
    tiers = [b["tier"] for b in entry["leaderboards"] if b["gamemode"] in MODES and b["trackType"] == MAIN_TRACK and b["tier"]]
    if not tiers:
        raise bsp.BadMap(f"{entry['name']} is not a surf or bhop map.")
    if not version.get("zones") or not version.get("downloadURL"):
        raise bsp.BadMap(f"Momentum Mod offers no file or no timer zones for {entry['name']}.")
    return {"name": checked(entry["name"]), "info": entry["info"],
            "credits": [{"role": c["type"], "name": c["user"]["alias"], "for": c["description"]} for c in entry["credits"]],
            "zones": version["zones"], "source": version["downloadURL"], "sha1": version["bspHash"], "tier": tiers[0]}


def download(about, path):
    """The map's file at `path`, checked. A file that is already there and right is kept."""
    if path.exists() and sha1(path) == about["sha1"]:
        return
    partial = path.with_name(path.name + ".part")
    try:
        web.get(about["source"], partial)
    except web.Unreachable as problem:
        raise bsp.BadMap(f"The download of {about['name']} failed: {problem}") from None
    if sha1(partial) != about["sha1"]:
        partial.unlink()
        raise bsp.BadMap(f"The download of {about['name']} arrived damaged. Try again.")
    partial.rename(path)


def sha1(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha1").hexdigest()
