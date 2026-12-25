![Strafe](docs/images/banner.jpg)

Strafe is a native macOS game about bunny hopping and surfing with the movement of Counter-Strike: Source.
It is single-player. You race your own best time and its ghost.

| ![Hopping over the sea in Solstice](docs/images/solstice.jpg) | ![Blocks in the pool of Threshold](docs/images/threshold.jpg) |
|---|---|
| Solstice, a bhop map | Threshold, the map for beginners |

- **The movement is measured.** 183 recordings from a real CS:S server run as a test against the game's own movement
  code. One tick in all of them differs, on purpose. [docs/movement-spec.md](docs/movement-spec.md) describes the rules.
- **The picture is drawn for speed.** On an M4 Pro at 3024 x 1964, 99% of the frames took at most 7.2 ms on the
  graphics chip, and the display got 120 of them a second. The light in the maps is path-traced in advance.
- **Community maps can be added.** One command downloads a Counter-Strike surf or bhop map and converts it.

## Install

You need a Mac with Apple silicon and macOS 26 or newer.

1. Download [`Strafe.dmg`](https://github.com/snaeppi/strafe/releases/latest/download/Strafe.dmg) and open it.
2. Drag Strafe to the Applications folder, then open it from there.
3. macOS says that it could not verify Strafe. Click **Done**.
4. Open **System Settings > Privacy & Security**, scroll down to **Security**, and click **Open Anyway**.
5. macOS asks once more. Click **Open Anyway** again. The blue button would move the app to the Trash.

The window of `Strafe.dmg` shows these steps too. The [releases](https://github.com/snaeppi/strafe/releases) also have
`Strafe.zip`, which contains the same app without that window.

**Why does macOS warn you?** Apple only checks apps from members of its paid developer program, and Strafe is not one of
them. The message means that Apple has not checked the app, not that it found something. All of the code is in this
repository, and you can [build the app yourself](#build). macOS asks only the first time.

## Play

Run forward, then jump. In the air let go of W. Hold A while you turn the mouse left, and D while you turn it
right. Every hop that you strafe makes you faster. On a surf ramp, hold the key that points into the ramp and never jump.

| Key | Action |
|---|---|
| W, A, S, D | Move |
| Space or mouse wheel | Jump. Hold Space to keep hopping |
| Ctrl or Shift | Duck |
| R | Restart the run |
| T | Go back to the start of the stage |
| F and G | Save a position and return to it, for practice |
| Esc | Pause |

You can change the keys, the mouse sensitivity and the display settings in the game. Start with Threshold.

## Add community maps

Community maps belong to their authors, so Strafe does not contain any. Its importer downloads them from
[Momentum Mod](https://momentum-mod.org) and converts them on your Mac. You need [Blender](https://www.blender.org/download/)
5.2 or newer in the Applications folder.

Open Strafe once. Then run this in Terminal:

```bash
/Applications/Strafe.app/Contents/MacOS/Strafe --import surf_kitsune bhop_eazy
```

Most maps take less than a minute. For `bhop_eazy`, `bhop_emevaelx3`, `bhop_blue_shade`, and `bhop_egyptian_balls` the
importer also computes the light again, which takes up to five minutes each. The game lists the maps the next time you
start it. These eight are tested. A bot finishes each of them:

| Map | Author | Tier |
|---|---|---|
| `bhop_eazy` | 31K4L | 1 |
| `bhop_emevaelx3` | Sven | 1 |
| `bhop_blue_shade` | SomeGenericGuy | 2 |
| `bhop_egyptian_balls` | pcpie | 2 |
| `surf_boreas` | Syncronyze | 1 |
| `surf_deathstar` | DownyCat | 1 |
| `surf_kitsune` | Arblarg | 1 |
| `surf_cyberwave` | Mr.Cow | 2 |

Other maps may work too. [docs/importing-maps.md](docs/importing-maps.md) says what to do if one does not, or if it is
not on Momentum Mod. You can also give that page to a coding agent.

## Build

You need Xcode 26 with its Metal toolchain, CMake 3.28, Ninja, and Blender 5.2.

```bash
xcodebuild -downloadComponent MetalToolchain
```

```bash
tools/build_maps.sh --draft
```

```bash
cmake --preset release && cmake --build --preset release && ctest --preset release
```

The app is then in `build/release/app/Strafe.app`. The first command is needed once. The second one downloads textures and
skies, and bakes rough light, which takes about ten minutes. Leave out `--draft` for the final light, which takes much longer.

| Page | Content |
|---|---|
| [docs/design.md](docs/design.md) | Goals, modules, and decisions |
| [docs/movement-spec.md](docs/movement-spec.md) | How the movement works |
| [docs/performance.md](docs/performance.md) | Measurements, and what macOS does to frame times |
| [docs/maps.md](docs/maps.md) | How the maps are designed |
| [tools/mapkit/README.md](tools/mapkit/README.md) | How to write a map |

## Licence and credits

Strafe is under the [MIT licence](LICENSE). The work of others in it keeps its own licence, and
[THIRD_PARTY.md](THIRD_PARTY.md) lists it.

Strafe is not affiliated with Valve and contains no code or files by Valve. Counter-Strike is a trademark of Valve
Corporation. The importer uses the public map list of Momentum Mod, which is not affiliated with Strafe either.
