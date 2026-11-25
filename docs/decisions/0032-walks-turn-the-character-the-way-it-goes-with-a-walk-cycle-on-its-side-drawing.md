## Context

A `walk_to` slid the character across the frame while it kept facing the camera, its legs swinging ±18° sideways
round the hips: a crabwalk. The creator asked for a walking character to be turned 45-90° instead. Phase 1 (0030) gave
every character a side drawing, and phase 2 (0031) lets the camera pick drawings. The agreed plan was a jointed side
rig with a walk cycle. The rig converter (`reelgen/rig_convert.py`) can't rig a profile yet: it stops at the empty
far eye, and its checks are written for front gestures. Some characters' front rigs are arms-only too (Raghav's). The
creator chose to do the walk first with the drawing's own joints, and the side rig after it.

## Decision

**A walk turns the character the way it goes** (`reelgen/walks.py`, run after the camera angles in
`prepare_series_shots`, and in the animation test). Code adds a `turn` before every walk, to the drawing the direction
needs in this shot's camera frame:
- across the frame: the side drawing, facing the way it walks;
- down the frame (towards the camera): the front;
- up the frame (away): the back.

It uses the nearest drawing the character has. A beat after arriving (0.12 s), the character turns back to the drawing
it had before walking. Walks in a row stay turned between them. A walk that ends with the shot stays turned. A shuffle
under 3% of the frame, and a seated character, keep their drawing. Added turns carry `auto: walk`.

**The kit's walk cycle follows the drawing** (`kit.js walkTo`):
- In a side drawing the legs swing ±24° forward and back round the hips, and each arm ±18° against its own leg round
  the shoulder: a walk, not a slide.
- A three-quarter swings ±16°/±12°, and a front or back view ±8°/±4° (walking towards or away from the camera
  without waddling).
- The step count follows the distance, about 0.8 leg lengths a stride, bounded to 0.28-0.6 s a step, so the feet do
  not skate. The body bobs once a step.

## Consequences

- No more crabwalk in new storyboards. Raghav's animation test now walks right in profile, turns and walks back, then
  faces the camera again.
- Older plans keep their walks, but a front-view walk now swings 8° instead of 18°.
- Legs swing as one piece (no knee bend) and feet are not planted. That's the side rig's job, phase 3b: teaching the
  converter profiles (empty far eye, overlapping limbs, profile poses), rigs per view in the kit, and walk keys in the
  rig's pose track.
