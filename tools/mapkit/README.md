# mapkit

A map is one Python script, `maps/<name>/map.py`. It describes gameplay and looks once, and a build
turns it into `build/maps/<name>/map.bmap` with textures, path-traced light and collision.

    tools/build_maps.sh <name> --draft          try something: under a minute for a mid-sized map
    python3 tools/mapkit/shots.py <name>        screenshots from the map's cameras
    tools/build_maps.sh <name>                  final light
    tools/build_maps.sh                         every map, skipping what has not changed

`maps/gym/map.py` uses nearly every function below. Look there for working examples.

## A complete map

```python
"""Two decks, three hop blocks and a surf ramp above the sea."""

from mapkit import Map, line

m = Map("example", title="Example", preset="bhop", exposure=0.42)
m.sky("cumulus", sun_azimuth=230)
m.fog(density=2.2e-5, falloff=8e-4)
m.water(-400, (-40000, -40000), (40000, 40000), color="#0d4a52", waves=0.6)
m.material("wall", "concrete_panel")
m.glow("cyan", "#35d6ff", 7)

# Start deck with a dressed wall behind it.
m.box((-512, -256, 48), (0, 256, 64), "travertine")
m.box((-504, -248, -560), (-8, 248, 48), "basalt")
m.wall((-512, -256, 64), (-480, 256, 320), "wall", courses=(128,), bay=128, cap=12)
m.start((-512, -256, 64), (0, 256, 192))
m.spawn(0, (-256, 0, 65), yaw=0)

for i in range(3):
    m.bhop_block((180 + i * 200, 0, 64), foot=-560, glow="cyan")

# Stage 1 starts on the second deck. The ramp leads down to the finish.
m.box((736, -256, 48), (1248, 256, 64), "travertine")
m.box((744, -248, -560), (1240, 248, 48), "basalt")
m.checkpoint(1, (736, -256, 64), (1248, 256, 192))
m.spawn(1, (900, 0, 65), yaw=0)
m.surf_ramp(line((1300, 0, 40), (2500, 0, -40)), "ramp_tile", angle=54, height=256, under="basalt")

m.box((2600, -400, -304), (3112, 400, -288), "travertine")
m.box((2608, -392, -560), (3104, 392, -304), "basalt")
m.finish((2600, -400, -288), (3112, 400, -128))
m.reset((-3000, -3000, -800), (5000, 3000, -430))

m.route([(-256, 0, 64), (-40, 0, 64), (180, 0, 64), (380, 0, 64), (580, 0, 64), (800, 0, 64),
         (1200, -40, 64), (1400, -90, -60), (1700, -90, -80), (2000, -90, -100), (2300, -90, -120),
         (2700, -90, -280)])

m.probe((-256, 0, 180), (-512, -256, 64), (0, 256, 320))
m.probe((1000, 0, 300), (-512, -512, 0), (3200, 512, 800))
m.sea_stack((3800, 1800, -400), 420, 1400, seed=3, fine=False)
m.camera("start", (-440, -120, 128), 12, 2)
m.camera("ramp", (1150, -120, 170), 0, 10)
```

## Conventions

- Source units: 40 units are one metre. Z is up. Yaw 0 looks along +x, 90 along +y. Positive camera
  pitch looks down.
- The player is 32 x 32 x 62, eyes at 64. A jump rises 57, a step is 18. Slopes above 45.6 degrees
  cannot be stood on. `docs/maps.md` has the numbers for gaps and speeds.
- Positions are `(x, y, z)`. A box is given by two corners `lo, hi`.
- Colours are `"#rrggbb"`, or linear `(r, g, b)`.
- Boxes on multiples of 64 fit the joints of concrete, travertine and basalt. Textures line up across
  solids because they are projected from the world origin.
- Solids may touch or run into each other. Hidden surface is cut away before the light is computed,
  so there are no black seams. Only two visible faces in the same plane are an error, because they
  flicker. Move one by 0.25.
- Visible edges are rounded by 0.65 units. The collision is the exact solid.
- Errors name the line of the script.

## Numbers and looks that work

The full brief for each map is in `docs/maps.md`. The parts you need while placing things:

- A hop at equal height carries 188 units at 250 u/s, 263 at 350, 376 at 500 and 526 at 700. A gap
  may be 28 longer. Do not ask for more than 85% of that. Hop blocks are 96 to 160 across.
- Surf faces are 50 to 60 degrees and 256 to 512 tall. Never build a face between 40 and 48 degrees.
  A drop of `h` units gives `sqrt(1600 * h)` u/s.
- Leave 400 units free above a surf line and 128 above hops. Put a reset below every fall.
- Few materials and large simple masses, then small precise details: plinths, gaps, copings, rails.
- The next target is the brightest or most saturated thing in view. Hop blocks and ramp crests
  contrast with what is behind them.
- Always something near, something in the middle and a silhouette far away, never a bare horizon.

A good order: route and collision with plain `box`, `bhop_block` and `surf_ramp`, then `route` and the
sky, then dressed walls and scenery, and probes and cameras last. Build a draft and look at the
pictures after each step.

## Map

`Map(name, title, preset="bhop", lightmap=8, exposure=0.6)`

`name` must equal the folder name. `preset` is `"bhop"`, `"surf"` or `"stock"`. `lightmap` is the
size of one lightmap texel in units: 6 to 8 for most maps. `exposure`: 0.42 suits full sun on pale
stone, dim skies and interiors need more. In the game the eye also adapts by up to 2.5 stops, but a
room should be readable without that (see `shots.py --fixed`).

`with m.at(offset, yaw):` turns and then moves everything added inside. Blocks nest.

## Materials

Every library texture is a material of the same name. `"glass"` also exists from the start.

| Name | Repeat | Look |
|---|---|---|
| `concrete_panel` | 256 | smooth cast concrete, 128 x 64 panels, tie holes |
| `concrete_board` | 256 | board-formed concrete, 8-unit horizontal boards |
| `concrete_floor` | 256 | polished concrete, saw cuts every 128 |
| `travertine` | 256 | honed vein-cut slabs, 128 x 64 |
| `plaster` | 256 | white trowelled plaster, good to colour |
| `basalt` | 256 | dark honed slabs, 64 x 64 |
| `rock` | 512 | layered grey cliff rock |
| `terrazzo` | 256 | cream with coloured marble chips, brass dividers every 128 |
| `marble` | 256 | polished white slabs, 128 x 128 |
| `oak` | 192 | oiled boards, 12 wide, running along u |
| `brass` | 128 | brushed brass |
| `steel` | 128 | white satin paint on steel, meant to be coloured |
| `aluminium` | 128 | bead-blasted, meant to be coloured |
| `ramp_tile` | 256 | white ceramic, joints every 32 and bolder every 128, for surf ramps |
| `glazed_tile` | 128 | handmade glossy blue tiles, 8 x 8 |

- `material(name, texture, color, roughness=1, normal=1, scale=1, variation=None, surface=None)`:
  a variant. `color`, `roughness` and `normal` (relief) multiply the texture. `scale=2` doubles the
  repeat. `variation` gives each solid one of three brightnesses, 0.03 is subtle. Concrete has 0.035
  by default, the rest none. `surface` is the sound: stone, metal, glass or wood.
- `glow(name, color, strength=8)`: emissive, and really lights the map. White paint in full sun is 3.
  Strips seen in daylight want 5 to 10. A strip that should light a dark room wants 25 to 40.
- `plain(name, color, roughness=0.5, metallic=0, surface="stone")`: no texture. Polished metal is
  `metallic=1, roughness=0.07`.
- `m.materials[name].haze = (r, g, b)`: light of the air in front of a far surface. The game adds it, the
  bake does not see it.
- `glass(name, color, frost=0.02, roughness=0.03)`: `color` tints what is behind. `frost` is the
  share of light scattered like paint: 0.02 is clear, 0.4 with roughness 0.4 is frosted.

A new library texture is one entry in `library.py` and one function of the same name in
`textures.py`. Photographic sources must be CC0 and listed in `assets.json`.

## Solids: visible and solid

Options that all convex solids share:

- `faces={"top": "oak", "side": "wall"}`: other materials. Box faces are `top`, `bottom`, `+x`, `-x`,
  `+y`, `-y`, and `side` for all four walls. Hulls, wedges and prisms have `top`, `bottom`, `side`.
- `lm=4`: units per lightmap texel for this solid.
- `align="local"`: the texture starts at the solid's corner instead of the world origin.
- `align=(x, y, z)`: it starts at that point, and on level faces it follows the turns of `at` too. For
  a slab that should show no joint: `(centre - half a tile)`.
- `turn=True` or `turn=("top",)`: the texture is rotated by 90 degrees.
- `surface="metal"`, `bevel=0`.

Functions:

- `box(lo, hi, material, ...)`
- `wedge(lo, hi, material, rise="+x", ...)`: its slope climbs towards `rise`.
- `hull(points, material, ...)`: convex hull, for up to about 30 points.
- `prism(outline, z0, z1, material, ...)`: a convex outline `[(x, y), ...]` pulled up.
- `column(base, radius, height, material, sides=None, cap=None, taper=1)`: `cap` is another material
  for the ends, `taper` the width of the top as a share of the foot.
- `sweep(path, profile, material, materials=None, caps=None, ends=None, ...)`: moves a convex cross-section along
  a path. The profile is `[(side, up), ...]`, counter-clockwise for someone looking along the path,
  with side positive to the right. It can also be a function of the fraction 0..1 along the path.
  `materials={edge: name}`, where edge i runs from profile point i to i + 1. Pieces meet flush, so
  nothing catches a sliding player. `ends=(yaw, yaw)` turns the two end faces, so that separate parts
  of one curve meet flush: for an `arc` from a0 to a1 that is `(a0 + 90, a1 + 90)`.
- `surf_ramp(path, material, angle=52, height=256, side="both", under=None, crest=0, ...)`: the path
  is the centre of the top edge. `side="left"` or `"right"` of travel gives a one-sided ramp with an
  upright back, `under` its hidden sides, `crest` a flat top of that width.
- `stairs(lo, hi, material, steps, rise="+x", smooth=True)`: `smooth` adds an invisible ramp.
- `slab_with_hole(lo, hi, center, radius, material, inner=None)`: a slab with a round opening.

Dressed pieces. Bare large boxes look like a prototype, so prefer these for anything big:

- `wall(lo, hi, material, base=10, cap=0, courses=(), bay=0, gap=1.5, recess=2, accent="basalt",
  sides=None, faces=None)`: a box with a recessed plinth `base` high, horizontal shadow gaps at the
  heights `courses` above its foot, vertical ones at multiples of `bay`, and a coping `cap` high on
  top that reaches 4 units out. `accent` is the material seen in the gaps. `sides=("+y",)` picks the
  dressed faces, by default both long ones. Each panel gets its own tone if the material has a
  `variation`. The collision stays a plain box plus the coping.
- `arched_wall(start, end, thickness, height, opening, spring, material, intrados=None, trim=0,
  foot=0, cap=0, accent=None)`: a round-arched opening in the middle of a wall. `start` and `end` are
  the bottom centre points, `spring` is where the arch begins. `trim` is the width of a band around
  the opening, `foot` the height of a block around each pier, `cap` the height of a coping, all in
  `accent`. Rows of them share their ends to make an arcade.
- `bhop_block(top, size=(96, 96), depth=12, material="terrazzo", side=None, glow=None, foot=None,
  foot_material="basalt")`: `top` is the centre of the upper face. `foot` is the height a pier under
  the block reaches down to. `glow` adds a thin lit band.
  `rhythm(length, top)` from `rhythm.py` gives where blocks go over a gap, and how long they are, for a player
  who gets faster with every hop.
- `balustrade(path, height=42, glass="glass", rail="brass", shoe="aluminium", panel=96)`: solid glass
  panels with a round rail, along points at floor height. It may slope.

## Visible only

Anything here has no collision. Keep it out of the player's way or add clips. `column`, `sweep` and
the other solids also become visible only with `kind="detail"`.

- `detail_box(lo, hi, material, ...)`, `detail_sweep(path, profile, material, ...)`
- `tube(path, radius, material, sides=10)`: a round bar through points.
- `strip(a, b, material, width=2, depth=0.4, facing=None)`: a thin bar lying on a surface, usually a
  glow. `facing` is the direction away from the surface.
- `sphere(center, radius, material)`
- `mesh(vertices, polygons, material, smooth=0)`: polygons are index lists, flat, convex and
  counter-clockwise from outside. `smooth` blends normals over edges flatter than this angle.
- `loft(rings, material, lm=None)`: a smooth skin over cross-sections, for plants, vessels and other round
  things. `rings` are closed loops of equally many points, counter-clockwise seen from the far end.
- `terrain(xs, ys, height, material, lm=None)`: smooth ground as a grid of heights: hills, dunes, a sea
  of clouds. `xs` and `ys` are ascending grid lines, closer together where more detail is wanted, and
  `height` is a function `(x, y) -> z`, or `-> (x, y, z)` for ground that leans over. `lm` may be a
  function `(x, y) -> units`. 100,000 cells take about a minute to build.
- `sea_stack(center, radius, height, material=None, seed=0, column=None, below=160, fine=True,
  clip=True)`: a cluster of broken basalt columns for silhouettes. `center` lies at the waterline.
  Use `fine=False` beyond 3,000 units. Look at two or three seeds. `clip` adds two simple hulls.
- `basalt_cliff(path, depth, height, material=None, seed=0, column=120, below=160, fine=False)`: a wall
  of the same columns along `path` [(x, y), ...], with the land to the left of travel. `height` is a
  function `(x, y, inland) -> z` for the tops, or None where there is no column. No collision, and the
  back is open, so it is made to be seen from the front.

## Collision only

- `clip_box(lo, hi)`, `clip_hull(points)`

## Paths

- `line(a, b, step=None)`: points from a to b.
- `arc(center, radius, start, end, rise=0, step=2.5)`: angles in degrees, negative direction allowed,
  `rise` in total, `step` degrees per piece.
- `spline(points, step=64)`: a smooth curve through the points.

They return lists, so `line(...) + arc(...)` joins them. Make the ends meet in the same direction.

## Gameplay

- `spawn(stage, origin, yaw=0)`: feet position. Stages count from 0 without gaps.
- `start(lo, hi)`, `finish(lo, hi)`
- `checkpoint(stage, lo, hi)`: one for every stage after 0.
- `reset(lo, hi)`: sends the player back to the stage's spawn. Put one below every fall. Falling at
  3,500 u/s crosses 53 units per tick, so make it at least 128 deep.
- `linger(lo, hi, seconds=0.25)`: the same after standing inside for that long. For hop blocks.
- `push(lo, hi, velocity)`
- `route(points)`: the intended line from the start spawn to the finish through all stages, for the
  bot that proves the map can be finished. Feet positions `(x, y, z)` or `(x, y, z, radius)`, every
  100 to 400 units: one on each hop block, and along each ramp face at the height a surfer rides.
  Radius is 96 by default. May be called several times, the points are joined. Written to
  `route.txt` next to the map, one `x y z radius` per line. On a ramp of angle A, a player whose
  centre is `d` to the side of the crest slides `(d - 16) * tan(A)` below it, or `(d - 23) * tan(A)`
  where the ramp runs diagonally to the axes, because the player's box does not turn. The same goes
  for stairs: 6 units above the steps, not on them.

The bot's run belongs in `maps/<name>/route.replay`. The build copies it next to `map.bmap`.

## Light and atmosphere

- `sky(name, sun_azimuth=None, sun_strength=1, sky_strength=1, sun_color=None)`: `sun_azimuth` turns
  the sky so that the sun stands in that direction. With `sun_strength=0` the map has no sun, and no
  pixel pays for its shadow.

  | Name | Sun height | Mood |
  |---|---|---|
  | `cumulus` | 48 | noon, crisp white clouds, blue sky |
  | `summer` | 43 | noon, many small clouds |
  | `clear` | 19 | late afternoon, cloudless, warm |
  | `golden` | 13 | low golden sun, large lit clouds |
  | `sunset` | 8 | soft teal and yellow, the sun is very weak |
  | `dusk` | 6 | dim grey and orange, hardly any sun |
  | `blue_hour` | 24 | deep blue, orange afterglow at `sun_azimuth`, a moon as the sun 128 degrees to the right of it. Use 0.1 to 0.3 for `sky_strength` and `sun_strength` so that lamps count |

- `fog(density=6e-6, height=0, falloff=4e-4, color=None)`: density per unit at `height`, thinning out
  above it. Without a colour it takes the sky's colour at the horizon, which is almost always right.
  2e-5 gives far scenery some air. A layer of cloud below the map wants 1e-3 with falloff 4e-3.
- `water(z, lo, hi, color, density=0.6, waves=1)`: one height per map. `color` is what deep water
  looks like. `density=1` hides things within a few hundred units. `waves=0.1` is a still pool.
  A sea reaches 40,000 units out and needs some fog, or its edge shows as a band below the horizon.
- `lamp(position, color, intensity=1, radius=4, target=None, cone=90)`: `intensity` is what a white
  wall 100 units away shows. `target` makes it a spotlight. Add a visible body yourself, but do not
  put the lamp inside it.
- `probe(position, lo, hi)`: a reflection capture point at `position`. `lo, hi` is where it applies
  and the box its image is fitted to, so match it to the room's walls. One per room, and a large one
  for the outdoors. At least one, at most 254.
- `camera(name, eye, yaw, pitch=0, fov=74)`: a viewpoint for screenshots and references.

Light comes from the sky, the sun, lamps and glow materials, with all bounces. Interiors need real
openings: sun has to reach a pale surface that the room can see. Saturated wall colours swallow most
of the light after two bounces, so choose them paler than they should look.

## Looking at the result

- `python3 tools/mapkit/shots.py <map> [camera ...] [--size W H] [--exposure stops] [--fixed]` writes
  `build/shots/<map>/<camera>.png`. Eye adaptation is on unless `--fixed`. Needs
  `cmake -G Ninja -S . -B build/mapkit -DCMAKE_BUILD_TYPE=RelWithDebInfo && ninja -C build/mapkit shot`,
  or the path of another `shot` binary in `SHOT`.
- `tools/build_maps.sh <map> --reference [camera ...]` also path-traces the cameras with Cycles, and
  `/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python
  tools/mapkit/compare.py -- <map> [camera ...]` puts the game, the reference and their ratio side by
  side in `build/reference/<map>/<camera>-compare.png`.

## Builds

Drafts have a quarter of the lightmap texels and a quarter of the samples: shadows from the sky are
softer and dim corners can look blotchy. Judge composition, colour and scale with them, not noise.
Textures, skies and lightmaps are cached by content in `build/cache`. A change that moves no geometry
and no light, such as a volume, a camera or the exposure, rebuilds in seconds.

Blender is expected in `/Applications/Blender.app`, or in `BLENDER`. The first build downloads the CC0
sources listed in `assets.json` and checks their checksums.
`build/cache` may be deleted at any time, everything in it is made again. A sky takes 268 MB there, and
a new one is kept for every `sun_azimuth` or strength you try.

## What the checker says

| Message | What to do |
|---|---|
| two faces lie in the same plane and will flicker | move one solid by 0.25, or let them touch end to end |
| the solid is flat, not convex, degenerate or inside out | fix the points of that `hull`, `sweep` or `prism` |
| visible and solid surface are ... units apart | pass a smaller `bevel`, or shorter steps if a sweep twists |
| the rounding cuts ... units off the corner | an acute corner: pass a smaller `bevel` |
| light leak | a wall thinner than two lightmap texels: make it thicker or pass a smaller `lm` |
| parts of this surface overlap in the lightmap | a `mesh` folds over itself: split it |
| the spawn is stuck / nothing to stand on | move the spawn, feet go 1 above the floor |
| spawns must cover stages, checkpoint without spawn | every stage needs a spawn, and a checkpoint after 0 |
| the reset hits a player who jumps on ... | raise or shorten the reset: heads reach 119 above the floor in a jump |
| misses the platform and falls past ... reaches ... | the checkpoint or finish is wider than its platform |
| the solid is in the way ... | something stands between two hop blocks or two points of the route. Where the way bends or climbs, give points closer together |
| the map has no reflection probe | add a `probe` for the outdoors and one per room |
| the map has no route / a route point is inside a solid | see `route` above |
| ... coarser to fit (not an error) | the lightmap is full: raise `lightmap`, or `lm` on far scenery |
