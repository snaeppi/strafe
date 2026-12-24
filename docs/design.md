# Design

A native macOS game with Counter-Strike: Source bunny hopping and surfing, high-end visuals, and a
locked 120 fps at 3024 x 1964 on an M4 Pro (16-core GPU). Single-player, original maps. The
player should not be able to tell the movement from CS:S.

## Done means

1. **Movement.** Core tests pass. Behaviour matches `movement-spec.md`, and matches a real CS:S
   server where we can get measurements.
2. **Maps.** At least one training map, one bhop map and one surf map. A recorded bot run finishes
   each of them from Start to Finish using only legal player input.
3. **Performance.** Replaying those runs at 3024 x 1964, 99% of frames finish GPU and CPU work in
   under 8.33 ms, and the app presents at 120 Hz with under 0.5% missed frames.
4. **Looks.** Baked global illumination, crisp sun shadows, reflections, HDR output, no visible
   aliasing, seams, light leaks or placeholder art in the screenshots of any map.
5. **Product.** Launches as a normal `.app`. Main menu, map select with personal bests, settings that
   persist, rebindable keys, HUD, sound, pause, restart, checkpoints, practice save/load, and a ghost
   of the personal best. No crash in a one-hour soak of replays.

Anything not reached is reported as not reached.

## Not goals

Multiplayer, Valve's maps, weapons, other platforms, dynamic lighting, and levels of graphics quality. The one
level there is runs at full speed.

## Approach

A custom engine: C++20 and Metal, with Blender as level editor and light baker. Unreal 5.9 was
rejected. Lumen does not fit 8.3 ms at this resolution, its light baking is broken on Macs, and the
installed Xcode is outside its supported range. Godot 4.7 was rejected because it gives less control
over visuals and performance.

Maps are static, so all expensive lighting is path-traced offline. Runtime cost is a few texture
fetches per pixel.

## Modules

| Folder | Owns | Depends on |
|---|---|---|
| `core/` | Movement, collision, map gameplay data, run rules, replays. C++20, no Apple APIs | nothing |
| `render/` | Metal renderer, shaders, `shot` offscreen tool | `core` headers |
| `app/` | Window, input, frame loop, HUD, menus, audio, saved data | `core`, `render` |
| `tools/mapkit/` | Blender scripts: build, bake, export | `bmap.h` format |
| `tools/mapimport/` | Turns community maps (Source `.bsp`) into ours, see `importing-maps.md` | `mapkit` |
| `maps/<name>/` | One map's source script | `mapkit` |
| `bot/` | Search-based player that proves maps can be finished | `core` |
| `reference/` | Measurements from a real CS:S server, and the comparison | `core` |

`core/include/bhop/*.h` and `render/include/bhop/renderer.h` are the contracts. Change them only
when the design needs it, and update every user in the same change.

## Frame

The simulation runs at the preset's fixed tick. Each displayed frame uses the newest mouse angles
and interpolates position between the last two ticks.

1. Opaque geometry, forward shaded, 4x MSAA in memoryless tile memory. Lighting is baked
   directional lightmap + runtime sun with a shadow map rendered once at load + parallax-corrected
   reflection probes captured at load.
2. Sky, then glass and water.
3. Tone-weighted resolve, bloom, tone map to the display's current HDR headroom, HUD.

Budget: 6.5 ms GPU at native resolution, which leaves room for macOS compositing.

## Displays and video settings

Chosen from the list that Counter-Strike 2 has. `app/game/display.h` holds the rules, without any
macOS call, and `app/shell/displays.mm` asks and switches the displays.

- **There are** display, aspect ratio, black bars or stretched, resolution, refresh rate, field of view, brightness,
  HDR and bloom. What a display cannot do is not offered.
- **There are not** V-Sync off (it tears, and the delay is about 12 ms already), a limit for the frame rate (the refresh
  rate does it), Reflex and G-Sync (not on a Mac), player contrast and quality levels.
- The desktop's resolution is never changed. The game draws at the chosen size and scales the picture itself. The HUD
  and the menus are drawn at the display's own size on top of it.
- The refresh rate is switched for the game alone. macOS takes it back when the game ends, even if it crashes.
- A new picture is tried first and goes back after 15 seconds, unless the player keeps it.
- If the graphics chip cannot fill every refresh, each picture stays for two. That looks even and has less delay.

Every menu works with the mouse alone and with the keyboard alone. They share one highlight. Tests have to move the
pointer onto an item before they click it, as a hand does: `--press "hover:x,y click:x,y"`.

## Build

`cmake --preset release && cmake --build --preset release`. Maps build with `tools/build_maps.sh`
into `build/maps/<name>/`.
