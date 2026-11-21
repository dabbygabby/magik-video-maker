The rubber-hose rig prototype (`experiments/rig/`) is wired into the animation. See ADR 0017 and `docs/rig.md`.

- Runtime `assets/kit/hose.js`, pose library `assets/kit/poses.json`, Python side `reelgen/rig.py`; kit.js mounts a
  rigged variant and drives it from one timeline tween; the composer builds one pose track per actor; the planner got
  12 gestures and a `reach` action for `jointed` characters.
- A real story showed Arjun seated in 8 of 12 shot entries, so the seated stance (with his armchair) went in the same
  day; a stance stays a property of the drawing, so staging did not change.
- Checked on a copy of agents-p1 (`work/rigtest-p1`): HyperFrames check 0 errors, render 30 s, frames compared with
  the old drawing. 855 tests pass.
- Open: only Arjun has a rig (library characters each draw their arms differently), no three-quarter rig, walking is
  the old swing.

friction: The spine (map before writing) paid off: a sweep of where poses are known turned up that the bible already uses the key 'rig' and that the test story is mostly seated, both before any code. The build gate fit badly with a one-word go-ahead from a next-step button; I treated that as the gate.
