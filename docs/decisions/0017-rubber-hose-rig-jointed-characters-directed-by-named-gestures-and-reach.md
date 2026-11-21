## Context

A character's rig was one rotation point per part: an arm turned as one rigid piece about the shoulder, and every
other pose (sitting, kneeling) was a separate drawing made by Sets and props. The creator asked for joints controlled
by code, chose rubber-hose limbs, and approved a prototype on Arjun (`experiments/rig/`, 16 poses from numbers).
In a real story (agents-p1) Arjun sits in 8 of his 12 shot entries, so a rig that only worked standing would have
shown in 2 shots.

## Decision

- A character may carry a hose file (`library/cast/<id>/hose.json`, copied to `characters/<id>_hose.json`; bible key
  `hose: {file, stances}`). `assets/kit/hose.js` draws its limbs from pose numbers; `reelgen/rig.py` is the Python side.
  Reference: `docs/rig.md`.
- The rig takes over the drawings it can play: standing, plus the stances in the hose file (Arjun: sitting, with his
  own armchair). A stance stays a property of the drawing (a kit "variant"), so stance changes are still the kit's
  variant swaps and nothing in staging changed. Gestures are layered on the stance (`from: "rest"`).
- The planner directs with words, never angles: named gestures in `acting`, and a `reach` action (`hand`, `to` = a
  spot on the character's own body or a prop nobody holds). The old arm_raise / point actions are played as gestures
  on a rigged character. Only a character listed as `jointed` may use them; anything else is a plan error.
- The composer turns those into one pose track per actor (`REEL.actors[..].track`); the kit mounts the rig, drives it
  from one timeline tween and leaves face acting, blinks, mouths, breathing, walking and turns as they were.
- Characters without a hose file are untouched: same page, same timeline calls (tested).

## Consequences

- Only Arjun is rigged. Library drawings build their arms in two dozen different ways, so a rule-based converter will
  not generalise: new characters need rig-ready drawings from the cast step, old ones a per-character rigging pass.
- The three-quarter view has no rig, so the planner keeps a gesturing character in front view.
- Walking is still the stiff-leg swing; the prototype's stepping walk is not wired in.
- Sets and props still draws sitting for characters without a rig stance.
