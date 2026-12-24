# Code by others in the renderer

## astcenc

Arm ASTC Encoder, the reference encoder for ASTC textures.

- Origin: https://github.com/ARM-software/astc-encoder, tag 5.7.1 (commit 0affb51, November 2026). The library
  sources from its `Source/` folder, unchanged.
- Licence: Apache 2.0, in `astcenc/LICENSE.txt`. `astcenc_vecmathlib.h` names further authors
  of single functions in its header.
- Used by: the app's `--pack` command, which compresses the textures of a finished map. The map importer calls it. While you
  play, the graphics chip reads the compressed textures directly.
