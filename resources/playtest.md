# Roblox Studio playtest checklist

Choose the checks that cover the change. Record the game, build, test mode and observed result.

## Local play

- Build a separate local place and open it in Studio. Check the Output window on spawn, respawn and after a complete gameplay loop.
- Exercise mouse and keyboard, gamepad and touch controls where supported. Try holding and releasing input across a menu or focus change.
- For progression changes, repeat a fixed action before buying anything. Compare rewards and capacity, then buy a single upgrade and repeat. Use a test profile.

- Before a version is handed over, run `python resources/tools/twice.py <game folder>`. It finds a name of a module that is given twice, which passes every unit test and crashes later.
- Then let a script use everything once in Studio and print every client and server error: each station, each stall and menu, a run and the way back, as a new and as a rich player. An example is `tour.py` in iq-every-second. A look at the part that was changed is not enough: a change to one stall once broke every station for five versions.

## Multiplayer and art

- Start a local server with two clients. Compare each player's view of a tool in motion. Check that private progress and shared world state match the intended design.
- Inspect close, ordinary and distant views under gameplay lighting. Move across streaming boundaries. Check silhouettes, animation, occlusion, collision, screen edges and small displays.

## Performance

- Repeat the same route using the same device, resolution and graphics settings. Include an idle baseline, the busiest gameplay action and a transition.
- Compare frame times in milliseconds, including the 95th and 99th percentiles, and count frames over the target budget. Separate initial loading from steady play.
- Use Studio's MicroProfiler to investigate repeatable spikes. Label any run with profiling enabled. Report the actual test environment and any untested cases.
