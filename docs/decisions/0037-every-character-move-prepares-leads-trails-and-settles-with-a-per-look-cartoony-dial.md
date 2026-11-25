## Context

The creator watched Alan Becker's "12 Principles of Animation" and wants all twelve in ReelGen, in four phases (`docs/animation-principles.md`): A, the motion grammar; B, acting choices; C, staging; D, drawings. Every move had one speed and one size, and went rest → pose → rest on a single curve:
- nothing wound up first;
- every rig joint moved on the same curve at the same time;
- stops stopped dead;
- the flinch shrank the body uniformly (losing volume, the opposite of the principle);
- a drawing swap squashed in x only;
- steps slid in straight lines.

Phase A makes every character move prepare, lead, trail and settle, automatically in every reel, with no storyboard changes. It covers principles 2 (anticipation), 5 (follow-through and overlapping action), 1 (squash and stretch), 7 (arcs) and 6 (slow in and slow out). The creator decided that how cartoony this is should be set per look: learnt from the look's references when it has them, with a sensible default otherwise.

## Decision

**Anticipation: every move winds up first.**
- `rig.track` puts a key before every gesture and reach. For `motion_anticipation_dur` (0.13 s) the body goes `motion_anticipation` (15 %) of the move the other way (`part: -0.15`), so the move still lands at its planned time. hose.js `at()` reads `part`: that share of the way to the pose, from wherever the body is.
- The kit's face, head and body pulses wind up the same way (`pulse(..., g.antic)`): brows, eyes, head tilts, a lean and drawn arms. A nod lifts first. Eye darts don't wind up, because eyes snap.
- Walks and steps wind up too (`windUp`): the body leans back, away from where it goes, and sinks (a squash that keeps the area), in whatever drawing it stands in before its turn. A walk the side rig starts in its own drawing winds up in the rig instead, with the weight going onto the back foot (`Rig.walk` `antic`, `lean_back`, `dip`).
- The eyes go first: on a head tilt they move `motion_eye_lead` (0.08 s) before the head's wind-up. Before a turn they look the way the turn goes. A swap made by the camera going round in an orbit (phase 5's auto turns, `by: camera` on the event) isn't a turn, so the eyes stay.

**Follow-through and overlapping action: the body leads, the tips trail, a stop goes on.**
- In the rig, `rig.motion = {lag, overshoot, stretch}` (set by the kit) makes each joint down a limb start `motion_lag` (one frame) later per step: shoulder and shrug 1, elbow and head 2, wrist 3. Their overshoot grows the same way: a `back` key by `motion_overshoot` per step, and an `inOut` key, whose root stops dead, gets a small overshoot at the tips. Every channel still lands exactly on its pose. Without `rig.motion` (the converter's checks, the pose sheet) hose.js moves as before.
- In the kit, moves arrive past their peak and settle (`back.out`), and releases go a little past rest (`back.inOut`).
- The head trails a lean, a step and a flinch (`trailHead`). It turns against the body as the body starts, goes past when the body stops, then settles.
- At the end of a walk or a step the body leans `motion_lean` past the way it went and settles (`stopLean`). A drawn walk also slides `motion_stop_slide` (2 %) past its mark and back. A rig walk can't, because its feet are planted: instead its head nods after the stop (`Rig.walk` `follow_head`).
- A new drawing comes out of a swap past rest and settles.
- In the side gait the forearms swing two lags behind the upper arms.
- Walks in a row with less than 0.3 s between them go on without stopping: no lean past the stop and no new wind-up.

**Squash and stretch keep volume.**
- One helper, `squashOf(q)`, gives sy = 1 − q and sx = 1/sy, so sx·sy = 1. It is used by:
  - the flinch, now an impact: it squashes and drops at full speed, then recovers past rest;
  - drawing swaps: a turn dips (`motion_turn_dip`) and a pose change lands (`motion_squash`);
  - a drawn walk's foot contacts (`motion_contact_squash`); a rig walk squashes through its own `squash` channel at each landing;
  - prop arrivals: a slide stretches and then squashes against its stop, and a pop lands;
  - the face on surprise: the head squashes as the brows dip, stretches as they pop, then settles, once per moment.
- The rig's `squash` channel now keeps the area exactly (x by 1/q, where it used 1/√q).
- Fast moves stretch along the way they go (`motion_stretch`, above `motion_fast_px`): a dash, a drawn arm swinging up, a prop sliding in, and a fast rig arm swing (the arm grows up to 1.08).

**Arcs.**
- A step lifts `motion_arc` of its length mid-way, on relative tweens, so it stacks on wherever a walk left the actor. The same number sets the drawn walk's bob.
- Eye looks curve by `motion_look_arc` of their travel.
- A turn dips while the drawing swaps.
- Smears are left for later.

**Slow in and slow out.**
- Impacts hit at full speed and slow out (`motion_impact_ease`, expo.out): the flinch, the scare (which now also jolts the body) and landings.
- A pose change accelerates into its landing (power2.in).
- A lint test runs every acting move, a drawn walk and a rig walk through the kit. It fails on any `none`, linear or missing ease on a character, except the shiver.

**The numbers live in the rulebook.**
- The rule `animation.motion-grammar` (rulebook v16) has 19 settings: `motion_anticipation`, `motion_anticipation_dur`, `motion_lag`, `motion_overshoot`, `motion_follow`, `motion_lean`, `motion_stop_slide`, `motion_settle`, `motion_squash`, `motion_contact_squash`, `motion_turn_dip`, `motion_face_squash`, `motion_stretch`, `motion_fast_px`, `motion_arc`, `motion_look_arc`, `motion_eye_lead`, `motion_impact_ease` and `motion_cartoon`.
- They are kept in their own tables: kitsettings `GRAMMAR_DEFAULTS`, and kit.js `GRAMMAR`, which is merged into `DEF`.

**The cartoony dial, per look.**
- `motion_cartoon` runs from 0 (a grounded storybook) to 1 (a rubbery cartoon). `kitsettings.with_dial` scales the grammar's amounts by it (×0.4 at 0, ×1 at 0.5, ×1.8 at 1). It doesn't scale timings. The composer sends the scaled numbers to the page and to `rig.track`.
- `look_motion.cartoon(look)` finds a look's dial, in this order:
  1. the number the look writer set: `style.cartoon`, a new field of the look-writing answer, judged from the reference frames and the measured movement;
  2. the built-in looks' own: dark_storybook 0.25, cartoon_stage 0.75;
  3. a reading of what the look's Motion notes say about how its characters move: words for rubbery motion (squash, bouncy, snappy...) against grounded ones (slow, gentle, deadpan...), in the sentences about the characters;
  4. otherwise the rulebook's 0.5.
- `look_motion.apply` sets it in `story_cfg` for every look, with or without reels. The look page shows it.
- Today's studio looks read as follows:
  - In a nutshell ("characters act with squash and stretch"): 0.62;
  - test 4 (deadpan sitcom): 0.15;
  - Paper editorial and Reel link test: no dial (their notes don't say how characters move).

**The dial isn't measured from the reference reels' movement.** `media.py`'s numbers (cuts, zooms, pans, the share of time the camera moves) are of whole frames. The camera and the cuts outweigh a squash or an overshoot of one figure by far, so a rubbery cartoon shot on a calm camera would read as grounded. The reels feed the dial only through the look writer, who sees their frames and the measured numbers.

**The animation test shows it.** "Watch it move" has four new labelled segments: "Anticipation: a wind-up first", "Follow-through: tips trail, stops settle", "Squash and stretch" and "Arcs: steps lift, eyes curve". They play a point, a head tilt, a fist pump, a lean, a flinch, a surprise and two steps and a look. The walk starts once the last gesture has let go.

## Consequences

- Every reel's characters move this way with no storyboard change. The page is unchanged at the default dial: only rigged actors' pose tracks gain wind-up keys.
- Tested on a scratch copy of Sitting on a Desk (`work/motion-grammar-demo-design`). Kabir's side view was drawn and rigged on the first try (one drawing call). His animation test (`characters/kabir_test.mp4`, the In a nutshell look, dial 0.62) shows:
  - the point and the fist pump winding up 3-5 frames before they swing, the fist going past and back;
  - the head staying level as a lean starts, then tipping past and settling;
  - the flinch squashing wider on its first frame and recovering past rest;
  - the face squashing, then stretching on surprise;
  - a step leaning the other way first, then past its stop;
  - the eyes looking right before the turn into the walk.
- Tests: `tests/test_motion_grammar.py` (34 tests: the kit in node with a fake timeline, hose.js in node, the dial, the look writer's check, the animation test), plus existing tests updated where an exact value changed on purpose.
  - a walk now slides 2 % past its mark;
  - a turn's squash keeps volume;
  - a gesture's first key is its wind-up;
  - the hand-on-head reach is measured on the squashed body;
  - the look page lists the dial.
- Known limits:
  - The wind-up of a walk that turns first happens in the drawing before the turn, so a rig walk's weight shift shows only on walks in a row.
  - Overlapping kit tweens on the same property (a lean during a walk, a look during a head tilt) still take turns rather than add up.
  - There are no smears, and no planner cue (`look_at`) before a reveal: that is phase B, with speed and size.
  - Drag on hair and cloth is phase D.
