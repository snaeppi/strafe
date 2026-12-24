# Import community maps

This page is for players whose map does not import, and for coding agents that help them.

## Import a map from Momentum Mod

1. Install [Blender](https://www.blender.org/download/) 5.2 or newer.
2. Find the map's name on [Momentum Mod](https://dashboard.momentum-mod.org/maps). Only surf and bhop maps work.
3. Run the importer with one or more names:

```bash
/Applications/Strafe.app/Contents/MacOS/Strafe --import surf_kitsune
```

4. Start the game again.

The importer downloads the `.bsp` file, checks it, converts it, and lets the game draw a picture of the result. Only
then does the map appear in `~/Library/Application Support/Strafe/maps/<name>`. If you import a map again, the new version replaces
the old one. To remove a map, delete its folder.

| Option | Effect |
|---|---|
| `--light baked` | Computes the light again. Use it if a map looks flat or blotchy. It takes minutes |
| `--light map` | Uses the light in the file. This is the default for every map without settings of its own |
| `--exposure 1.5` | Makes the map brighter. Use less than 1 to make it darker |
| `--into <folder>` | Writes the maps to another folder, to try something out |
| `--keep` | Keeps the download and all steps in between in `~/Library/Caches/Strafe/import` |

The importer prints what differs from the original, and writes the list to `info.json` next to the map.

## Import a map that is not on Momentum Mod

A `.bsp` file does not say where the timer starts and stops. Write that into a `.json` file with the same name next
to it. Then import the `.bsp`:

```bash
/Applications/Strafe.app/Contents/MacOS/Strafe --import ~/Downloads/bhop_example.bsp
```

This is a complete `bhop_example.json`:

```json
{
  "name": "bhop_example",
  "info": {"description": "Blocks above sand", "creationDate": "2015-06-01"},
  "credits": [{"role": 0, "name": "The author"}],
  "tier": 1,
  "source": "https://example.org/where-you-found-it",
  "sha1": "",
  "zones": {
    "tracks": {"main": {"zones": {
      "segments": [
        {"checkpoints": [
          {"regions": [{"points": [[-480, -224], [-224, -224], [-224, -480], [-480, -480]], "bottom": 64, "height": 160}]},
          {"regions": [{"points": [[2528, 384], [2720, 384], [2720, 640], [2528, 640]], "bottom": 64, "height": 160}]}
        ]}
      ],
      "end": {"regions": [{"points": [[2560, -1856], [2720, -1856], [2720, -1600], [2560, -1600]], "bottom": 64, "height": 160}]}
    }}}
  }
}
```

- `name` has to begin with `surf` or `bhop`. It decides between the two sets of movement settings.
- `role` is 0 for authors, 1 for contributors, 2 for testers, and 3 for thanks.
- Each segment is a stage. A map in one piece has one segment. A segment may have a `name`.
- The first checkpoint of the first segment is the start of the run. The first checkpoint of every other segment is
  the start of that stage.
- `points` are the corners of an area in the map's own units, seen from above. `bottom` and `height` give its vertical extent.
- A checkpoint region may have `teleDestTargetname`, the name of the `info_teleport_destination` where a player starts again.
  Without it, the importer takes a destination inside the region.
- A segment may have `"limitStartGroundSpeed": true`. The player then cannot leave its start faster than 350 units a second.
- `zones` may have `"globalRegions": {"cancel": [region, ...]}`. A run ends in such a region.

To find coordinates, list what the map contains. Run this in a copy of this repository:

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b -q --factory-startup --python-expr "
import pathlib, sys
sys.path.insert(0, 'tools/mapimport')
import bsp
for e in bsp.Bsp(pathlib.Path('/path/to/bhop_example.bsp').read_bytes()).entities():
    if e['classname'].startswith(('trigger_', 'info_')):
        print(e['classname'], *(f'{k}={e[k]}' for k in ('targetname', 'origin', 'model', 'target') if k in e))
"
```

Teleport destinations usually mark the starts of the stages. A trigger near the last one usually marks the end.

## Change the importer

The importer is a set of Python scripts that run inside Blender. You do not have to build the game to change them.

1. Get a copy of this repository.
2. Change the scripts in `tools/mapimport`.
3. Run your version, and let the installed game pack the result:

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b -q --factory-startup --python-exit-code 2 --python tools/mapimport/import_maps.py -- surf_kitsune --into /tmp/maps --keep
```

4. Look at `/tmp/maps/<name>/thumbnail.png`.
5. Run the tests of the importer:

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python-exit-code 2 --python tools/mapimport/test_import.py
```

6. Import the map again without `--into`.

If the game is not in `/Applications`, add `--game <path to Strafe.app>/Contents/MacOS/Strafe`.

| File | What it does |
|---|---|
| `import_maps.py` | The command: reads the options, calls the other files and the game |
| `momentum.py` | Looks maps up on Momentum Mod and downloads them |
| `recipes.py` | Settings for single maps: title, brightness, sky, fog, light, the place of the picture, and replacements for missing textures |
| `bsp.py`, `vtf.py`, `vmt.py` | Read maps, textures, and materials of the Source engine |
| `solid.py`, `play.py` | Build the collision, and everything that acts on the player |
| `look.py`, `shape.py`, `heaven.py` | Build materials, visible shapes, and the sky |
| `light.py`, `relight.py`, `sight.py` | Read the light, bake it again, and find out what is visible from where |
| `convert.py` | Puts the parts together and writes the map |

These are the usual problems:

| Problem | Where to look |
|---|---|
| "is not a surf or bhop map", "no timer zones" | Write the `.json` file by hand, as above |
| A texture or the sky is wrong or missing | The map uses a file of the original game, which it does not contain. Choose a replacement in `recipes.py` |
| The map is too dark or too bright | `--exposure`, or a line in `recipes.py` |
| The picture in the map list shows a wall | `view` in `recipes.py`: x, y, z, direction, and pitch |
| A trigger does nothing | `play.py` handles each kind of entity on its own. The importer prints most kinds it leaves out |
| "This is a fault of the importer" | The lines above the message name the file and the line |

Strafe leaves out sounds, particles, lasers, turning decorations, moving textures, and bonus stages.
Portals do not show the other side.

Do not commit a community map, and do not pass on a converted one without its author's permission.
