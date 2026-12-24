"""Downloads community maps, converts them and puts them where the game finds them. Runs inside Blender.

The game starts this:

    Strafe.app/Contents/MacOS/Strafe --import surf_kitsune

With a copy of these scripts that you changed, start it yourself. Nothing has to be compiled:

    /Applications/Blender.app/Contents/MacOS/Blender -b -q --factory-startup --python-exit-code 2 \\
        --python tools/mapimport/import_maps.py -- surf_kitsune

docs/importing-maps.md explains the rest.
"""

import argparse
import dataclasses
import json
import pathlib
import shutil
import subprocess
import sys
import traceback

sys.dont_write_bytecode = True  # the scripts may lie inside the signed app
HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "mapkit")]

import bpy  # noqa: E402

import bsp  # noqa: E402
import convert  # noqa: E402
import momentum  # noqa: E402
import places  # noqa: E402
import recipes  # noqa: E402

OLDEST_BLENDER = (5, 2)
LIBRARY = pathlib.Path.home() / "Library"


def source_of(wanted, work):
    """(what is known about the map, its .bsp). `wanted` is a name on Momentum Mod or a .bsp on this Mac."""
    if not wanted.endswith(".bsp"):
        about = momentum.look_up(wanted.lower())
        file = work / about["name"] / f"{about['name']}.bsp"
        file.parent.mkdir(parents=True, exist_ok=True)
        convert.log(f"downloading {about['source']}")
        momentum.download(about, file)
        return about, file
    file = pathlib.Path(wanted).expanduser().resolve()
    if not file.is_file():
        raise bsp.BadMap(f"There is no file {file}.")
    if (beside := file.with_suffix(".json")).is_file():
        about = json.loads(beside.read_text())
        momentum.checked(about["name"])
        return about, file
    about = momentum.look_up(file.stem.lower())
    if momentum.sha1(file) != about["sha1"]:
        raise bsp.BadMap(f"{file.name} is not the version that Momentum Mod has, so its timer zones may not fit. Import {about['name']} by name, "
                         f"or write {beside.name} next to the file as docs/importing-maps.md describes.")
    return about, file


def recipe_for(name, options):
    recipe = recipes.of(name)
    if options.light:
        recipe = dataclasses.replace(recipe, relight=options.light == "baked")
    if options.exposure:
        recipe = dataclasses.replace(recipe, exposure=options.exposure)
    return recipe


def game(options, *arguments):
    done = subprocess.run([options.game, *map(str, arguments)], capture_output=True, text=True)
    if done.returncode:
        raise bsp.BadMap(f"The game cannot use the converted map.\n{done.stderr.strip()}")


def bring(wanted, options):
    work = options.cache / "import"
    about, file = source_of(wanted, work)
    name = about["name"]
    recipe = recipe_for(name, options)
    convert.convert(file, about, work / name / "built", recipe, work / name / "light")
    convert.log("packing")
    target = options.into / name
    game(options, "--pack", work / name / "built", target, work / name / "packed")
    try:
        # The picture for the map list is also the proof that the game can load the map.
        game(options, "--thumbnail", target / "thumbnail.png", "--map", target / "map.bmap")
    except bsp.BadMap:
        shutil.rmtree(target)
        raise
    if not options.keep:
        shutil.rmtree(work / name)
    return recipe.title


def main(arguments):
    parser = argparse.ArgumentParser(prog="Strafe --import", description="Adds community maps to the game.")
    parser.add_argument("maps", nargs="+", help="a map's name on Momentum Mod, or a .bsp file")
    parser.add_argument("--light", choices=("map", "baked"), help="use the light in the map's file, or bake it again, which takes minutes. "
                        "Without this, a few maps whose light is poor are baked")
    parser.add_argument("--exposure", type=float, help="brightness, 1 if not given")
    parser.add_argument("--into", type=pathlib.Path, default=LIBRARY / "Application Support/Strafe/maps", help="folder for the finished maps")
    parser.add_argument("--cache", type=pathlib.Path, default=LIBRARY / "Caches/Strafe", help="folder for downloads and unfinished work")
    parser.add_argument("--keep", action="store_true", help="keep the download and all steps in between")
    parser.add_argument("--game", default="/Applications/Strafe.app/Contents/MacOS/Strafe", help="the game's program")
    options = parser.parse_args(arguments)
    if bpy.app.version < OLDEST_BLENDER:
        sys.exit(f"This needs Blender {'.'.join(map(str, OLDEST_BLENDER))} or newer. This is Blender {bpy.app.version_string}.")
    places.CACHE = options.cache
    failed = 0
    for wanted in options.maps:
        print(f"\n{wanted}", flush=True)
        try:
            print(f"{bring(wanted, options)} is ready. The game lists it from its next start.", flush=True)
        except bsp.BadMap as problem:
            print(f"This map cannot be imported.\n{problem}", flush=True)
            failed = 1
        except Exception:
            traceback.print_exc()
            print("This is a fault of the importer. docs/importing-maps.md says what can be done.", flush=True)
            failed = 2
    sys.exit(failed)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
