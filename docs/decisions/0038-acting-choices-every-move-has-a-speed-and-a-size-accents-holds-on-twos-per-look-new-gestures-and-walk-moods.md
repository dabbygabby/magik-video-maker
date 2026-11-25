## Context

Phase B of the plan to bring the 12 principles of animation into ReelGen (`docs/animation-principles.md`): timing (9), exaggeration (10) and secondary action (8). Phase A (decision 0037) made every move wind up, trail and settle, but every move still had one speed and one size:
- gestures arrived in 0.3 s and let go in 0.4 s, face and body pulses in 0.25 s and 0.35 s, whatever the moment;
- the amplitudes were fixed (eyes 1.28×, a head tilt 8°, a lean 5°, the brows 14 px);
- the rig knew 10 gestures, none of them a hand to the face, a wave, a clap or an Indian gesture;
- every walk looked the same.

The creator decided on 25 Nov 2026:
- every move gets a speed and a size;
- the defaults come from the script and the planner may override them;
- "on twos" is per look and off by default;
- 15 plus 6 Indian gestures, each with a profile version;
- five walk moods;
- secondary-action rules with a plan check;
- a planned move is adjusted through the existing storyboard note (no new controls).

## Decision

**Speed (timing).** Every acting move and rig gesture has a `speed`: `snap`, `quick`, `normal` or `slow`.
- A move arrives in a share of its normal time: snap 0.35 (about 0.1 s), quick 0.6, slow 2.6 (about 0.7 s).
- It lets go in the square root of that share (a release is softer than the hit). Its wind-up and settle scale by the same root, so a snap still winds up, for at least two frames.
- A slow move eases in as well as out (hose.js `inOut`, kit `back.inOut`), so it doesn't jump off its mark.
- In the kit, `moveOf` turns a plan entry into these factors and `pulse` uses them. In the rig, `reelgen/acting.py rig_move` turns them into `rig.track` item fields (`in`, `out`, `antic`, `ease`).

**Size (exaggeration).** Every move has a `size`: `small` 0.6×, `normal`, `big` 1.5× or `huge` 2×.
- A snap pushes its extreme 20 % further and a quick move 10 %.
- The look's cartoony dial (decision 0037) scales every size by the square root of its factor (`acting_dial`, set by `kitsettings.with_dial`).
- No move goes past 2.2×, and each face and body part has its own limit in the kit (`LIM`: brows 24 px, eyes 1.5×, a tilt 18°, a lean 12°...), so a face never breaks.
- On the rig, a pose key's `size` makes the pose that much further from the stance (`Rig.amp`). The body channels (lean, shrug, head, squash) take all of it and the arm angles half. A hand sent to a spot is solved again on the bigger body, so it still lands. Joint limits clamp the rest.

**Accents.** A big or huge move hits past its pose (by `motion_overshoot`), holds that extreme for 2 or 4 frames, then settles into the pose. In the kit this is `pulse`; in the rig, `rig.track` adds a `snap` key to the extreme and a settle key.

**Holds.** `hold` (a new acting move) keeps a character still for `dur`:
- a move it is in keeps its pose until the hold ends (`acting.apply_holds`, applied by the composer before the page and the pose tracks are built);
- the kit pauses its breathing and idle sway (each stretch between holds plays whole cycles, so it is at rest when a hold begins) and drops its blinks.

**On twos.** A look may animate its characters on twos (or threes): style.json `style.on_twos`, written by the look writer and shown on the look page.
- `look_motion.apply` sets `motion_steps` in `story_cfg`. The rulebook's default is 1 (on ones).
- The kit puts every character tween (acting, walks, swaps, blinks, mouths) on its own paused GSAP timeline at the same absolute times (`stepTl`). One clock tween on the main timeline (the rigs' pattern) seeks it to the last grid point at or before the playhead, and rigs draw the grid point's pose.
- Every tween keeps its order, eases and relative values. A first version stepped each tween's ease instead; that would have lost a blink's reopen and a step's settle, which record their start values when they begin.
- The camera, captions, props, breathing and the creative layer stay smooth. Every frame is still a pure function of the time.
- On twos is not measured from reference reels: a whole frame's change is mostly the camera and the cuts, the same reason the dial isn't (decision 0037).

**Defaults from the script; the planner may override.** The storyboard schema has `speed` and `size` on every acting entry, and `speed` and `mood` on actions. "auto" means the default; `acting.apply_defaults` settles them after staging.
- The subject of a line is the shot's only character, else the line's speaker when on screen, else the one clearly nearest the camera's aim. The subject moves `big` on the hook (or the first line when none is tagged), a turn, a proof and the reveal. Everyone else in the shot is a listener and reacts `small`.
- A flinch and a scare snap. Otherwise a line whose delivery reads shocked or scared snaps, a thoughtful, sad or tired one is slow, and a gesture may carry its own speed (a forehead slap snaps, wiping a tear and namaste are slow).
- The creator adjusts a planned move with the storyboard note ("make that scare bigger"); the planner then changes that move's size or speed.

**New rig gestures (secondary action).** 21 gestures in `assets/kit/poses.json`, each with a profile version:
- hand_to_chin, hand_over_mouth, wipe_tear, rub_hands, clenched_fists, hug_self, scratch_head, facepalm, cover_ears, shh, beckon, arms_crossed, hands_on_hips, wave, clap;
- the Indian set: namaste, pleading, tauba (both earlobes), hand_on_heart (kasam), finger_wag ("nahi nahi"), forehead_slap ("arre yaar").

The library entries carry new optional fields:
- `cycle {pose, period}`: a repeating gesture goes back and forth to its `~b` pose while it holds (wave, clap, rubbing, scratching, a finger wag, beckoning, pleading, tauba);
- `profile`: its own numbers for side rigs where the front's would put a hand inside the head or the torso;
- `covers_face`;
- `speed`.

Three new body spots: mouth, forehead and heart. hose.js now places the `eyes`, `eye_l` and `eye_r` anchors too.

`scripts/check_gestures.py` runs every gesture (both sides and every cycle pose) and every spot on all 39 library rigs and the side rigs with the real runtime. It fails when a front pose misses its target by more than 3 units, a pose throws, or a repeating gesture's two poses bend an arm joint more than 90° apart. That last check came from the demo render: the clap's two poses solved with the elbows bent opposite ways on 14 rigs, and every clap swung the arms down through the hips.

**Walk moods.** A `walk_to` may carry a `mood`: angry, scared, tired, happy or sneaky.
- On a side rig, hose.js `MOODS` changes the gait: stride and cadence, arm swing, elbow bend, lean, lift and crouch. It also holds a posture over the walk: fists, a hunch, a slump, a crouch with sneaking hands held up in front, or a bouncy dip on each contact.
- On a drawn walk, kit.js `WALK_MOODS` scales the leg and arm swing, the stride and the bob, leans the body the way it goes and drops or lifts the head.
- A scared walk glances round (eye darts).
- `walk_mood_amount` scales it all. The planner is told to give an angry walk a shorter `dur` and a tired or sneaky one a longer one, so the planned timing stays the planner's.

**Rules and checks.**
- Rulebook v17 adds:
  - `animation.acting-choices`, the 12 numbers above;
  - `storyboard.acting-timing`: speed and size as acting choices, the defaults, holds and the note;
  - `storyboard.secondary-action`: one main action a moment, secondary actions colour it and get their own beat when they matter, no hand over a face that is the point of the moment, walk moods.
- `storyboard.jointed-gestures` now lists the new gestures.
- Two plan checks run only while their rule is published (`scriptgen.rule_on`):
  - `acting.face_cover_problems`: a covering gesture or a reach to a face spot may not overlap a held expression that is the point of the moment (big or huge, or the face of a one-person close-up);
  - `acting.beat_move_problems`: every reveal and turn has at least one big or huge move on its subject.

**The animation test** ("Watch it move") adds:
- one move at each speed and at each size;
- a hold;
- every gesture (a sided one once, with the right arm; repeating ones hold long enough to repeat);
- a walk out and back in each mood.

## Consequences

- An old plan (no speed or size) plays exactly as before. A default configuration sends no new settings to the page, so the page is unchanged.
- A new storyboard's moves carry concrete speeds and sizes, and plan.json shows them.
- Tested on a scratch copy of the motion grammar demo (`work/acting-choices-demo-design`, Kabir with front and side rigs, the In a nutshell look, dial 0.62). The animation test (`characters/kabir_test.mp4`, 130 s) shows:
  - a snap point up in two frames against a slow one that takes about 0.7 s;
  - the shrug growing from small to huge, with the accent;
  - a fist pump held through a hold;
  - the waves, claps and Indian gestures;
  - the five walk moods in the side rig's gait.
- Frame strips of the first render showed two things that were fixed before the final one:
  - the clap's flipping elbows;
  - moods too subtle to read on Kabir (their leans and postures were made stronger).
- On twos was checked in the real renderer on a 12 s clip of the same character (`characters/kabir_twos_test.mp4`): all 115 large frame-to-frame changes land on even frames; odd frames change only by grain and breathing.
- The look-trace figure check (`looktrace/body.py`), which rejects a pose where a hand covers more than a quarter of the eyes and mouth, now skips gestures that cover the face on purpose.
- Tests: `tests/test_acting_choices.py` (66), plus existing tests updated where a count or a list changed on purpose: the spot list, the kit's settings tables, the schema's fields, and the animation test's gestures and walks.
- Known limits:
  - Tiptoeing is a crouch with high steps: a planted foot's ankle can't lift its heel yet.
  - The kit's own tweens on one property still take turns rather than add up (a mood's lean and a stop's lean).
  - The creative layer's choreography and breathing don't step on twos.
  - The storyboard preview doesn't list moves, so speed and size show in plan.json and the shot note, not in the UI.
  - Fidgeting isn't a gesture.
