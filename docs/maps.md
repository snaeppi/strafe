# Maps

Fewer, finished maps. Each has one idea, one palette and one time of day. A map is done when a bot
run finishes it, a new player can read the route without text, and every screenshot along the route
looks composed.

## Numbers to design with

From the movement spec. A jump that lands at the same height lasts about 0.75 s and rises 57 units.

| Speed (u/s) | Distance per hop at equal height |
|---|---|
| 250 | 188 |
| 350 | 263 |
| 500 | 376 |
| 700 | 526 |

- The feet hull is 32 wide, so a gap can be up to about 28 longer than the distance above and still
  be made. Never require more than 85% of what a competent player reaches at that point.
- Landing 32 lower adds about 0.1 s of air. Landing 32 higher removes about 0.12 s.
- Players leave a platform at 250 u/s and gain 20 to 40 per hop. The first player we measured had 250, 280,
  326, 366, 395, 422 and 444. Blocks at one fixed distance are too far apart at first and too close later, so
  that players fly over one block and miss the next. Space them by that speed, as `rhythm()` in
  `tools/mapkit/rhythm.py` does.
- Hop blocks are 144 to 232 long, about 0.6 of the distance to the next block, and 160 or more wide, 200 where
  the line weaves. Smaller only on optional lines. In nine community maps, measured from the
  sources at https://github.com/pietervanheijningen/bhop-maps, a block is typically 0.6 to 1.0 times as long as
  the gap after it. Ours are about 1.5 times as long, which is easier.
- The bot reaching the finish does not prove that people can. It finished the first Solstice in 71 s, where a
  person needed 10 to 15 tries for one stage.
- In a room for beginners, a block as long as two walking hops forgives almost everything: a slow player lands
  on it twice, a fast one once.
- No high stairs in a hop line: a riser of 48 stops everyone who arrives with speed.
- The exit of a platform must look different from the way in, above all where the route turns back. Light it.
- Surf faces are 50 to 60 degrees from horizontal, 256 to 512 tall. Standable ground starts below
  45.6 degrees, so never build a face between 40 and 48 degrees.
- Plan a surf line for a careful rider who loses speed, not for one who gains it. A test player with an
  unsteady hand lost 12,000 to 49,000 of squared speed a second. The first Meridian counted on a gain of
  40,000, and nobody like that got past stage 3. `course.py` therefore follows two riders, and every gap and
  platform is placed for the careful one.
- Climbing h units costs `1600 * h` of squared speed. A rider at 1100 cannot climb more than 750.
- Dropping h units gives `sqrt(1600 * h)` u/s: 256 gives 640, 512 gives 905.
- Leave 400 units of headroom above a surf line and 128 above hop lines.
- A reset volume lies below every place a player can fall. Falling costs at most 2 seconds. None may touch a
  player who jumps on the route, and no checkpoint may reach past its platform. The build checks both.
- Where one stage runs above another, keep 1600 units between them, so that nobody falls into a later stage.
  Pylons, gates and resets of the upper one must keep clear of the lower line. The build checks that nothing
  solid stands between two points of the route.
- Stages last 8 to 20 seconds and end on a calm platform with a view of what comes next.

## Rules for looks

- Large simple masses, few materials, small precise details: joints, reveals, brass inlays, plinths.
- The route reads from light: the next target is the brightest or most saturated thing in view.
- Always a foreground, a middle ground and a far silhouette. Never a bare horizon or empty skybox.
- Human-scale elements (steps, rails, doors, lamps) so that speed and size can be felt.
- Edges a player judges at speed (hop blocks, ramp crests) contrast with what is behind them.
- Ramps carry a fine grid or joints so that sliding speed is visible.

## The set

**training_threshold, "Threshold".** Preset bhop, first map for new players. Morning light. Teaches
one thing per room: run and jump, hold jump to hop, strafe through a gentle curve, gain speed over
widening gaps, drop onto a first straight surf ramp, then a curved one. Generous linger times. About
90 seconds.

**bhop_solstice, "Solstice".** Preset bhop. A travertine and board-formed concrete sanctuary on a sea
cliff in low golden sun. Colonnades throw long shadow stripes across the route. Water below. 8
stages from wide straight hops to turns around columns, height changes, a spiral around a light well,
and a fast final colonnade. Good run about 75 seconds.

**surf_meridian, "Meridian".** Preset surf. Ceramic-tiled ramps with thin glowing crests between dark
basalt monoliths standing in a sea of clouds at blue hour. 6 stages: straight ramps, side
switches, long curves, a drop through a ring, a spiral, and a fast final run into a harbour of
light. Good run about 70 seconds.

## Community maps

Our maps are for learning. For difficulty there are community maps, which people have played and rated for years.
[importing-maps.md](importing-maps.md) says how to add them. They belong to their authors, so they never go into this
repository or into the app.

**What is checked.** A bot run finishes each of the eight maps in the README from Start to Finish by legal input. The same run
finishes in the app's own code. About 1.6 million movements against the walls were compared with a second reading of the
`.bsp`. 16 differ, by at most 11 units, on one ball in Egyptian Balls. Nothing was compared with the running original game.

**What differs from the originals.** There are no sounds, particles, lasers, turning decorations, moving textures, or
bonus stages. Portals do not show the other side. Holding jump works everywhere, where some surf maps allow it only in places.
Blocks of the kind `func_bhop` send the player back after 0.25 s, and start zones limit the speed on the ground to
350 u/s. Both numbers are our assumption. Each map's `info.json` lists textures and skies that are missing in the file and
what stands in for them.
