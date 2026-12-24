"""Where downloaded and generated files are kept. The game's importer chooses a folder of the player's instead."""

import pathlib

CACHE = pathlib.Path(__file__).resolve().parents[2] / "build/cache"
