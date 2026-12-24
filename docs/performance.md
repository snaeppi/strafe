# Performance

The goal is a new picture at every refresh of a 120 Hz display at 3024 x 1964, on an M4 Pro with 16 graphics cores.

## Measurements

Measured in full screen in the finished app, by replaying the recorded run of each map.

- One hour with our four maps, 95 runs: in every run 99% of the frames took at most 7.19 ms on the graphics chip and 1.39 ms
  on the CPU. After the first second 62 of 375,893 frames were missed, or 0.02%. Counting the fading menu at each start it is 0.4%.
  Memory settled at about 1.65 GB.
- All twelve maps, the eight community maps included: at most 6.83 ms and 1.48 ms. Between 0.05% and 0.23% of the frames were missed.

Not measured: frame rates while a person plays, and any real external display.

`app/tools/measure.sh` measures the finished app, `shot --bench` the renderer alone. `tools/alone.py` keeps two
graphics jobs from running at the same time.

## What macOS does to frame times

- **Game Mode makes this game stutter, so it is off** in `Info.plist.in`. Each frame waits about 4.5 ms before it reads
  the mouse, to keep the delay short. With Game Mode on, macOS after a while gives the CPU more power and the graphics chip
  less. A frame then takes 7.0 ms instead of 5.9 ms, for minutes. After a menu, where 40 pictures a second are enough, the
  chip needs 1 to 2 s to get up to speed. That caused 32 to 65 missed frames at 16 of 17 starts and resumes. Without Game Mode
  none of 42 was slow, also with every CPU core busy, and the delay stays 11.6 ms. Without the wait Game Mode works too, but the
  delay grows to 16.3 ms.
- **Automatic brightness costs frames.** In a dim room macOS adjusts the display several times a second. Each step delays
  one picture by a refresh, about 2% of all frames. You can switch automatic brightness off in the system settings.
- **The first quarter second of a run has half the frame rate.** While the menu fades out, macOS draws it over the game.
  That is 12 to 24 missed frames per start, all before the player moves.
- **A window that does not change for two minutes is shown late.** The picture that Metal draws does not count as a change.
  macOS then shows every picture a refresh later and leaves out a third of them. Five of five runs were hit after 118 to
  133 s. So the game changes the background behind the picture now and then. The background has to stay black, because a dark
  colour brought the slow state on.
- **An opaque cover stops the display link.** If something with an opacity of 99.9% or more covers the whole game, macOS leaves the
  game out of the picture and stops asking it for frames. It takes the game along only when something else on the same display
  changes. The loading screen therefore leaves one line at the bottom see-through, and requests to the game thread also run
  on a timer.
- **After an easy view the graphics chip needs some frames to speed up.** On one map the time climbs from 3.6 to 7.8 ms in
  eight frames, although the same views take 2 to 5 ms when they are held still. So a slow frame does not prove an expensive
  view. Look at the frames before it.
