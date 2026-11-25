## Context

Phase D of the plan to bring the 12 principles of animation into ReelGen (`docs/animation-principles.md`): straight
ahead and pose to pose (4), solid drawing (11) and appeal (12). Phases A and B (decisions 0037 and 0038) made every
move prepare, trail and settle and gave it a speed and a size, but the drawings themselves still worked against them:
- hair, a dupatta, a bag strap or a tail was part of a rigid group, so it moved exactly with the head or the body and
  stopped dead with it;
- every front drawing stood perfectly symmetric, weight on both legs, both arms hanging alike, and the idle sway and
  symmetric gestures (a shrug, a clap, namaste) mirrored it;
- nothing checked that the characters of one cast look different, and the drawing prompts named no feature to push.

The creator decided on 25 Nov 2026 that newly drawn characters get named floppy parts and existing casts get them
through a button on the Cast step. Phase C (staging, decision 0039) runs at the same time and owns the depth scale of
principle 11 (`staging.py`).

## Decision

**Floppy parts are named in the drawing.** A part that should swing on its own is a group
`<g id="ponytail" data-drag="0.6" data-pivot="x y">`:
- `data-drag` says how floppy it is, from 0.05 (stiff: a tie) to 1 (very floppy: the long end of a dupatta);
- `data-pivot` is the point it hangs from, in viewBox units;
- it hangs from the head (anywhere inside `#head`, not inside a face part) or from the body (a direct child of `#body`),
  never from a limb; parts don't nest and carry no transform.
`reelgen/svgkit.py` (`drag_parts`, `drag_problems`) is the contract. Every new character drawing and every turned view
is checked against it, and the bible records each drawing's parts (`rig.drag`). The drawing prompts ask for them
through the rule `cast.drag-parts` (a new `cast` step in the rulebook, with sections in `s4_character_svg` and
`s4_view_svg`): the views keep the front's parts with the same ids. Characters built by code for a traced look
(decision 0018) get a braid and pigtails marked, each tail on its own. A prop may name a floppy part too (a flag's
cloth); held props swing with the hand that holds them.

**The kit swings them as damped springs, worked out once.** When the page is built, after every tween and the creative
layer are on the timeline, kit.js `dragLayer`:
- finds every `[data-drag]` group of every actor, wraps its contents in a swing group, and takes its resting tip from
  the middle of what it draws;
- seeks the timeline `drag_fps` (15) times a second over the shot group and reads where the pivot and the resting tip
  are on the stage, from the transform attributes (GSAP's and the rig's) and the actor's own box, with no layout and
  without the camera, so a hidden or far scene measures the same;
- runs `dragSim`: the part's angle is a spring (`drag_freq`, `drag_damping`) driven by the pivot's acceleration across
  the part and by the turning of the frame it hangs in, with `drag_gain`; a turn of the character (not of the camera)
  kicks it out the other way (`drag_turn`); it eases into `drag_max`; the spring steps 8 times per sample;
- stores the angle and plays it from one clock tween, so every frame stays a pure function of the time (on twos, the
  grid's).
A floppier part swings slower and further. In the rig, head parts stay in `parts.head`; body parts go to `parts.drag`,
each drawn whole in the chest's or the pelvis's frame at its place in the drawing order (`rig_convert` takes them out of
the torso, so a dupatta isn't cut at the waist). When drawing one apart changes the picture, the converter keeps it in
the torso, still, and says so.

**Existing casts: "Mark floppy parts".** The Cast step shows each character's floppy parts and a button. It runs
`design.ensure_drag_parts` (`prompts/s4_drag_parts.md`): Claude wraps the floppy shapes in groups, or splits a shape
where a hanging part begins, without changing how the drawing looks. An answer is kept only when it passes the cast
contract, keeps every group id, pivot and palm point, keeps the floppy-part contract and differs from the original by
at most `drag_identity_tol` (the rig upgrade's 2 % mean pixel difference). The old front is kept as
`<id>.pre-drag.svg`. Then every drawn angle gets the same parts (the front's list is given), checked against its own
original, and the rigs are made again from the new drawings (a hand-made rig's stances are carried over). A character
with nothing floppy is left as it is.

**Weight: a relaxed stance.** Every rigged character stands relaxed when it isn't acting (`rig.relaxed_pose`, the front
rig's `standing` and `rest`): the hips over the leg that carries the weight and tilted, the shoulders countering, the
head level again, the free knee soft and its foot a little out, and a hand on the hip, tucked in a pocket, or the free
arm hanging loose. The bible's new `stance` (hip, pocket or loose) chooses the hand, else the personality's words; the
weight side comes from the character's id. The front drawing stays the reference. Gestures are layered on the stance
and return to it: their own tilts add to it, and one that leaves the hip arm alone keeps the hand on the hip. A side rig
keeps its drawn stance, since it walks from it. The numbers are the rule `animation.weight-and-twins` (`stance_*`).

**No twins.** Symmetric gestures (`rig.symmetric`: shrug, hands on the head, slump, clenched fists, hug self, cover
ears, hands on hips, clap, namaste, pleading, tauba) play the free arm `twin_lag` (2 frames) later and `twin_share` (8 %)
short of the pose, unless its hand goes to a spot (a clap's hands still meet). Idle arms never sway as a mirror image
(`idle_twin`, `idle_twin_phase`). The drawing prompts ask for an asymmetric pose with the weight on one leg, both arms
still hanging so the rig can be measured (`cast.weighted-pose`).

**Appeal.** The bible names each character's `signature`, the shape or feature its appeal comes from, and the drawing
prompt pushes it (`cast.signature`). After every Cast run, while the rule `cast.distinct-silhouettes` is published,
`reelgen/appeal.py` compares every two fronts' silhouettes scaled to the same height (shadow left out) and the Cast page
says which two look alike when they overlap more than `cast_silhouette_max` (0.85). It is advice; it never fails the
step.

**The animation test** adds "Drag: hair and cloth follow (walk, stop, turn)" when the character has floppy parts, and,
for a rigged character, "Relaxed stance" (held) and "Symmetric gestures: one arm trails" (a shrug, a clap, namaste).

**Rulebook v18**: `cast.drag-parts`, `cast.weighted-pose`, `cast.signature`, `cast.distinct-silhouettes` (the `cast`
step), `animation.drag-layer` (6 numbers) and `animation.weight-and-twins` (13 numbers). The look's cartoony dial
scales the drag: a rubbery look's parts swing further (`drag_gain` by the dial's factor, `drag_max` by its root), slower
and longer (`drag_freq` and `drag_damping` divided by its root).

## Consequences

- A character without floppy parts or a rig is drawn and animated as before, except that its idle arms no longer sway
  as a mirror image. A rigged character stands relaxed in every reel.
- The spring settles within about 0.6 s after a stop at middle floppiness (data-drag 0.6: a swing of about 10° for a walk
  of 300 px/s, 4 % of it left 0.6 s later); a very floppy part takes about 0.8 s.
- The silhouette check was calibrated on the 53 library characters (1,378 pairs): two different people overlap 0.63 at
  the median and 0.80 at the 95th percentile; a recoloured copy is 1.0, the same body template with other hair 0.85-0.91.
  It measures the whole outline, so the arms weigh a lot: one arm swung 20° already drops a copy to 0.5-0.73, and some
  unrelated adults of one look (sharma_uncle, verma_sir, dabral_sir) score 0.90-0.93. Comparing the head and torso alone
  would be finer.
- Known limits:
  - The pivot is sampled 15 times a second, so a two-frame snap drives a part a little softer than it was.
  - Floppy parts don't nest (a braid's tip doesn't swing on the braid) and never hang from a limb.
  - Pose drawings (sitting, kneeling) aren't marked by the button.
  - The relaxed stance moves a rigged head by a few units, which staging's head band doesn't model.
