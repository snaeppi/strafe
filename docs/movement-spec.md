# Movement behaviour specification

This document describes how Counter-Strike: Source movement behaves, as rules and
formulas. The implementation in `core/` is written from this document only. Do not open,
copy or translate Valve's source code while working on `core/`.

The judge is `reference/data/`: 183 tick-by-tick recordings of a scripted player on a real CS:S
server (build 11345315). Where this text and a recording disagree, the recording is right. Fix the
text as well.

Units: 1 unit = 1 inch-ish "Source unit". Z is up. Angles in degrees. `dt` is the tick length.
All state is single-precision float. One call simulates exactly one tick.

## Player

| Quantity | Standing | Ducked |
|---|---|---|
| Hull (AABB, origin at feet centre) | 32 x 32 x 62 | 32 x 32 x 45 |
| Eye height above origin | 64 | 47 |

## Tuning values

| Name | Stock CS:S | Bhop | Surf |
|---|---|---|---|
| Tick length | 0.015 | 0.01 | 0.015 |
| Gravity | 800 | 800 | 800 |
| Ground accelerate | 5 | 5 | 5 |
| Air accelerate | 10 | 1000 | 150 |
| Air wish-speed cap | 30 | 30 | 30 |
| Friction | 4 | 4 | 4 |
| Stop speed | 75 | 75 | 75 |
| Run speed | 250 | 250 | 250 |
| Max velocity per axis | 3500 | 3500 | 3500 |
| Hold jump to hop | no | yes | yes |
| Hop speed limit | yes | no | no |
| Stamina | yes | no | no |

Jump height is 57 units, so the jump impulse is `sqrt(2 * gravity * 57)` = 301.993 u/s.
Step height is 18. Standable ground has plane normal z >= 0.7.

## Collision queries

A sweep moves the hull from `a` to `b` through convex solids.

- The hull never ends in contact. A hit stops 1/32 unit short, measured along the plane
  normal: with `d1`, `d2` the start and end distances to the hull-expanded plane, the entry
  fraction is `(d1 - 1/32) / (d1 - d2)`, clamped to be >= 0. A solid is entered when this holds for
  all its planes, and left where the hull really leaves it.
- Near an edge the hull is within 1/32 of several planes at once. The result carries the one it would
  reach last, measured to the real surfaces. This is what makes the seam between two flush solids
  go unnoticed, see Seams below.
- A sweep that moves away from or parallel to a plane while outside it never hits that solid.
- A sweep hits only if it would cross the real surface. One that ends inside the 1/32 margin
  without crossing is not a hit.
- The result carries: fraction, end position, plane normal, solid index, `startSolid`
  (began inside a solid) and `allSolid` (never left it).
- The set of candidate planes must include the axis-aligned and edge bevels that make an
  AABB-vs-convex sweep exact. Without them the hull catches on empty space near sharp edges.

## Order of operations in one tick

1. Scale the wish input: forward/side of +-1 become +-400. If the resulting length exceeds the
   max speed, scale it down to the max speed. Walking multiplies max speed by 0.52.
2. Reduce timers by `dt` (duck transition, stamina), never below zero.
3. If vertical velocity is above 250, the player is airborne.
4. If airborne, remember fall speed as `-velocity.z`.
5. Duck handling (below).
6. Half gravity: `velocity.z -= gravity * dt / 2`. Then add `baseVelocity.z * dt` and clear
   `baseVelocity.z`. Clamp each velocity axis to the max velocity.
7. Jump, if the button is down (below). If it is up, clear the "jump was held" latch.
8. If on the ground: set `velocity.z = 0`, then apply friction.
9. On the ground, walk move. In the air, air move.
10. Categorize position (below).
11. Second half of gravity, clamp again.
12. If on the ground, `velocity.z = 0`. If the player has a positive remembered fall speed,
    emit a landing event with it and clear it.

The order matters. Landing is detected at the end of a tick, and the jump at the start of the next
tick runs before friction. A jump on the first possible tick therefore keeps all speed.

## Friction

`speed` is the 3D speed. Below 0.1 do nothing. Otherwise
`drop = max(speed, stopSpeed) * friction * surfaceFriction * dt` and velocity is scaled by
`max(speed - drop, 0) / speed`.

## Accelerating

Both forms add speed only along the wish direction and never past a cap.

- Ground: `add = wishSpeed - dot(velocity, wishDir)`. If positive,
  `velocity += wishDir * min(accelerate * dt * wishSpeed * surfaceFriction, add)`.
- Air: `add = min(wishSpeed, 30) - dot(velocity, wishDir)`. If positive,
  `velocity += wishDir * min(airAccelerate * wishSpeed * dt * surfaceFriction, add)`.
  The cap of 30 applies to `add` only. The acceleration term uses the uncapped wish speed.
  This asymmetry is what makes strafing gain speed.

`wishDir` is horizontal. It comes from yaw only.

## Velocity clipping

Against plane normal `n`, remove the part of the velocity that goes into the plane, then add
`n / 32`: the result points away from the surface at 1/32 u/s. It is never exactly parallel. A
velocity that already leaves the plane loses nothing and still gets the `n / 32`.

## Slide move (used by air move, and by step move)

Up to 4 sweeps spend the tick's time along the current velocity.

- While exactly one plane is remembered, the end point of the sweep, not its start, lies 1/32 further
  out along that plane's normal. With the margin of the sweep itself, a sliding player rests about
  2/32 from the surface.
- If the sweep is `allSolid`, zero the velocity and stop.
- As long as nothing has been covered in this move, a sweep blocked within 1/32 of a unit counts as
  covering nothing. Its plane is remembered and the position stays, so that several touching planes
  are collected before the first real movement.
- If a real distance was covered (`fraction * max(1, start speed) > 1/32`), commit the position and
  forget previously touched planes. Otherwise keep both.
- If the whole distance was covered, stop.
- Otherwise reduce the remaining time by the covered share and remember the plane (at most 5).
- Airborne, falling, on standable ground, with horizontal speed below 1 before clipping: stop dead.
- First plane while airborne: clip the velocity to it and continue.
- Otherwise find a remembered plane such that clipping the pre-contact velocity to it does not
  move into any other remembered plane. If none exists and exactly two planes are remembered,
  project the velocity onto their crease (`cross(p0, p1)` normalised). With more, stop dead.
- After the multi-plane case, if the new velocity points against the velocity the move started
  with (`dot <= 0`), stop dead. This prevents jitter in corners.
- If nothing was covered in the whole move and a plane was touched, zero the velocity.

### Seams

Old CS:S could stop a surfer dead on the seam between two flush ramps (a "ramp bug"). The outward
offsets above prevent that on most seams, but not on all.

This is the one place where we leave the server on purpose. The usual sweep reports the plane whose
margin is entered last and leaves a solid 1/32 early. It matches every tick of every recording. In our
simulation it also stops one ride in eight on ramps that are turned against the axes, by the edge of
the next solid. No recording has a turned seam, so whether the server stops there too is not known.

With the sweep rules above no simulated ride stops, and one recorded tick differs, by 210 u/s: at tick
493 of `bhop-100tick-wavy-ride` the server finds "ground" on a seam in the middle of a 56 degree ramp
and slows the surfer down by 4% a tick from then on. Ours surfs on.

## Push volumes

Inside one, `baseVelocity` is the volume's push. On the first tick outside, the last horizontal push is
added to the velocity once, so a booster's speed stays with the player. This follows how boosters on
surf and bhop maps are known to behave. It is not measured.

## Air move

Air accelerate, then slide move with `velocity + baseVelocity`, then subtract `baseVelocity`.

## Walk move

`velocity.z = 0`, ground accelerate, `velocity.z = 0`, add `baseVelocity`. If speed is below 1, zero
the velocity and stop. Sweep directly to the horizontal destination. If unobstructed, commit it.
Otherwise step move. Subtract `baseVelocity` and then stay on ground.

**Step move.** Try the slide move from the current position (A). Then try: sweep up by
`step + 1/32`, slide move, sweep down by `step + 1/32` (B). If B's final down sweep does not land on
standable ground, use A. Otherwise use whichever covered more horizontal distance, preferring B on a
tie, and when B wins give it A's vertical velocity.

**Stay on ground.** Sweep up 2 units, then from there down to `origin.z - step`. If this hits
standable ground at a fraction strictly between 0 and 1 without starting in a solid, move there if
the height differs by more than 1/64. This is what keeps a runner glued to descending slopes.

## Categorize position

- `surfaceFriction = 1`.
- If vertical velocity is above 140, the player is airborne. This is why a fast surfer can run up a
  shallow slope without "landing", and why jumping leaves the ground cleanly.
- Otherwise sweep down 2 units. If this does not hit standable ground, repeat with each of the four
  quarter-width sub-hulls (split at the origin in x and y). Any that hits standable ground counts.
- Standing sets `velocity.z = 0`. The position does not change.
- Not standing while `velocity.z > 0` sets `surfaceFriction = 0.25`. It lasts until the next
  categorize, so the next tick's air acceleration is a quarter as strong while rising.

## Jump

Ignored in the air, and ignored if the button was already held, unless hold-to-hop is on.
It is allowed in every duck transition. In the air a press still sets the "held" latch, so an early
press must be released before landing.

When it fires:

1. If the hop speed limit is on and 3D speed exceeds 286 (1.1 x 260, whatever is carried), scale the
   velocity down to it.
2. Leave the ground.
3. If ducked or in a duck transition, set `velocity.z = impulse`. Otherwise add the impulse to it.
   `velocity.z` already holds the first half of this tick's gravity, so a standing jump leaves
   slightly slower than a ducked one.
4. If stamina is on and nonzero, multiply `velocity.z` by `(100 - stamina * 19) / 100`, where
   stamina is in seconds. Then set stamina to `25 / 19` seconds.
5. Apply the second half of gravity immediately. Step 11 of the tick applies another half as
   well. Both are intended.

While stamina is above zero and the player is on the ground, horizontal velocity is multiplied each
tick by `((100 - stamina * 19) / 100) ^ (dt * 70)`, before the walk move.

## Duck

One timer runs from the key press or release. Going down completes when it reaches 0.4 s, going up at
0.2 s, both inclusive. The hull changes at the end of the downward transition and at the end of
the upward one. In the air both are instant.

- Releasing before the duck completes starts going up with the elapsed time kept, not reversed.
  Pressing again restarts the timer from zero.
- In the air, ducking raises the origin by half the hull height difference (8.5 units). The hull
  shrinks towards its middle. Un-ducking in the air always lowers the origin by 8.5, even if the
  transition down never finished and the hull never shrank.
- On the ground the origin stays put.
- Pressing on the way up from a full duck puts the player back down at once, view included.
- Un-ducking needs room: sweep the standing hull to the new origin. If blocked, stay in the transition
  and restart its timer. The view stays where it is until there is room.
- The wish input is scaled by 0.34 while the duck key is held, during any transition, and while ducked,
  on the ground and in the air. This is decided before the tick's duck handling.
- Eye height follows the transition with smoothstep easing over the 0.4 or 0.2 s of its direction, so
  the view jumps a little when a duck is given up early.
- The eye keeps 12 + 1/32 units below any ceiling within 15 units to each side, standing or ducked, on
  the ground or in the air. This uses the origin before the tick's movement.
- After any hull change, categorize position again.

## Confidence

Measured on the real server: hull 62/45, eye 64/47, duck shift 8.5, jump impulse 301.993, stamina
constants, walk 130 and duck 85 u/s, step 18, standable slope limit 0.7, hop limit 286, stock values of
gravity, acceleration, friction, stop speed and max velocity.

Confirmed only through matching runs: friction formula, stamina slowdown, the 0.25 rising friction, the
140 vertical speed threshold, the 1/32 aim offset and clip speed, all duck and eye rules (the 15 units
could be 14.6 to 15.2).

Never put to the test by a recording, so changing them changes no result: the 250 threshold, what counts
as "nothing covered" in the slide move, zeroing the velocity after it, clipping a velocity that leaves
the plane, and in the step move giving B A's vertical velocity and preferring A when it got further.

Not from a real 100-tick server: the 0.01 s recordings. CS:S now always runs at 66.7 ticks. The
recordings ran the server's movement code with a 0.01 s step.
