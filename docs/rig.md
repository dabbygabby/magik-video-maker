# Rubber-hose rig: jointed characters

A character with a rig has arms and legs that the kit draws from joint angles on every frame, so a pose is a set of
numbers instead of a separate drawing. Built 20 Nov 2026 from the prototype in `experiments/rig/`.

## What is where

| Piece | File | Notes |
|---|---|---|
| Runtime | `assets/kit/hose.js` | Draws the limbs from a pose; pure function of the pose, so frames can be seeked in any order. Header comment lists every pose channel. |
| Pose library | `assets/kit/poses.json` | Shared gestures and body spots, tuned on Arjun. Pixel values scale with a character's leg length. |
| Python side | `reelgen/rig.py` | Pose table per character, pose tracks, reach targets, bible helpers. |
| A character's rig | `library/cast/<id>/hose.json` → copied to `characters/<id>_hose.json` in a story | Joints, limb sizes and colours, the character's own torso, head, hands and shoes as markup, and `stances`. |
| Pose sheet | `scripts/rig_sheet.py <hose.json> <out.png>` | Every gesture and spot, standing and in each stance. Look at it after changing a pose. |
| Animation test | `reelgen/character_demo.py` (Cast step → "Watch it move") | A labelled clip of the character playing every gesture, face move, the mouth, a walk and turns, rendered like a reel (ADR 0028). |

## What a rigged character can do

- **Stances** (`pose` in the plan): `standing` always, plus the ones in the hose file's `stances` (Arjun: `sitting`, with
  his own armchair drawn behind him). Other poses (`kneeling`, `lying`) and the three-quarter view stay drawings.
- **Gestures** (`acting[].do`): explain_l/r, shrug, count, hands_on_head, slump, fist_pump_l/r, phone_l/r, hold_up_l/r.
  The old arm_raise_l/r and point_l/r are played as gestures too. A gesture arrives in 0.3 s, holds for `dur`, and goes
  back in 0.4 s. It is layered on the stance, so a seated character gestures seated.
- **Reach** (`actions[]`, kind `reach`, with `hand` and `to`): a hand goes to a spot on the character's own body (head,
  ear, chin, chest, hip) or to the grip point of a prop in the shot that nobody holds.
- **Holding**: a prop held by a rigged character sits in the hand's own frame, so it follows the hand in every pose.
- Face acting, blinks, mouths, breathing, head idle, walking and turns work as for any other character.
- **The motion grammar** (decision 0037): every gesture and reach winds up first (`rig.track` puts a key with
  `part: -share` before it; hose.js `at()` goes that share of the way, the other way). With `rig.motion = {lag,
  overshoot, stretch}` (the kit sets it from the rulebook's `motion_*` settings) the joints down a limb start later
  (shoulder 1 step, elbow and head 2, wrist 3) and overshoot more, and a fast arm swing stretches the arm. The `squash`
  channel keeps the area (x by 1/(1 - squash)). A side walk can wind up (`antic`, `lean_back`, `dip`), squash on each
  landing (`contact`), lag its forearms (`lag`) and lean and nod after the stop (`follow`, `follow_head`, `follow_dur`).

Gestures and reaches only show while the character is in a rigged drawing (standing or a rig stance, front view).

## Data in the bible and the page

- Bible character: `hose: {file, stances}`. `poses.<stance>.hose = true` marks a stance the rig plays; its head box is the
  standing head moved by the stance's body offset (`rig.attach`).
- Page (`window.REEL`): `rigs[cid]`, `rig_poses[cid]`, `gestures`; an actor's rigged variants carry `rig: true` and
  `held`, the actor carries `track` (pose keys in absolute seconds, first key = `rest`). `rest` means "the stance of
  this drawing"; the kit points it at the variant's own stance.
- Planner: a rigged character is listed with a `jointed` line; a gesture or reach on any other character is a plan error.

## Limits (known, not fixed)

- Only Arjun has a rig. The converter (`experiments/rig/rig_arjun.py`) reads his drawing by element order; other
  characters need rig-ready drawings from the cast step or a general converter.
- The three-quarter view has no rig, so the planner is told to keep a gesturing character in front view.
- Walking (decisions 0032, 0033): a walk across the frame turns the character to its side drawing (`reelgen/walks.py`).
  A side view with its own rig (`rig_convert.convert(view="side")`, bible `views.side.hose`, made when the angle is
  drawn) walks through `Rig.walk` in hose.js: feet planted where they land, knees bending forward, the pelvis bob, arms
  against the legs and the trailing foot closing up. A side view without a rig (no legs to bend, e.g. under a long
  skirt), the three-quarter and the back still swing as one piece round the hips (`kit.js walkTo`).
- One gesture at a time per character: a new one replaces the one in progress.
- A reach to a prop uses where the character and the prop stand when the shot starts (or after a finished walk); it
  does not follow a prop that moves.
- The seated head sits 32 units higher than in Arjun's old sitting drawing; staging uses the rig's own number.
