## Context

Phase 3a (0032) turned a walking character to its side drawing and swung that drawing's legs and arms as rigid pieces:
a walk, but with straight legs and feet that slid along the floor. The creator chose to rig the side view next (phase
3b). Only front drawings could be rigged: the converter (`reelgen/rig_convert.py`) stopped at the empty far eye of a
profile, and it checked a profile against the front's gestures and body spots.

## Decision

**The converter rigs a profile** (`convert(..., view="side")`):
- One eye may be empty, and both ears are one point mid-head.
- The rig is marked `view: "side"`. hose.js then treats it as facing right: knees bend forward and both shoes point
  forward. A walk to the left is the kit's mirror of the same drawing.
- Instead of the front's body spots it must play the profile walk the kit plays, sampled 41 times through the real
  hose.js: three long strides (1.2 × the kit's stride) and the closing step. Every frame must solve, with no foot out
  of reach and no knee bent the wrong way.
- A gesture's hand that falls short in profile is a note, not a failure.

**A side rig has every gesture, done forward** (`rig.poses_for`, `rig.profile_pose`):
- The library counts arm angles outward from the body. In a right-facing profile, outward is forward for the right arm
  and backward for the left, so the left arm's angles change sign.
- Body numbers keep their meaning (a lean is a bow forward).
- Every gesture name resolves, so one pose track plays on the front rig and the side rig alike.

**hose.js walks a profile rig** (`Rig.walk(P, w, t)`, a pure function of t like the rest of the rig):
- Each foot is planted where it lands in the world. Its offset from the drawing is its landing place minus how far the
  pelvis has come, so it never skates.
- The swing foot lifts in an arc.
- The pelvis drops just enough for both legs to reach, which gives the bob.
- The arms swing against the legs, and the body leans in 3°.
- After arriving, the trailing foot steps up beside the other within the 0.12 s before the turn back.
- The walk moves at a steady pace with short starts and stops (`walkEase`, accelerating over the first and last 18 %
  of the time). power1.inOut ran the middle step at twice the speed, a stride and a half long.
- Steps follow the distance: a stride of 0.62 leg lengths, 0.3-0.62 s a step (`walkSteps`).

**One rig per drawing:**
- The composer loads a view's own hose file (bible `views.side.hose`) under the key `"<id>/side"`. A rig made from an
  older version of the angle's drawing is ignored.
- Rigged variants carry `rig_key`, and `REEL.rigs` / `rig_poses` are keyed the same way.
- The kit mounts each variant's own rig. `walkTo` hands a walk in a rigged side drawing to the rig: the actor moves on
  the gait's own curve, and there are no group swings.
- A rig without legs, and every other drawing, keep the 0032 swing.

**The side view is rigged when it is drawn** (`design.rig_view`, called by `ensure_views` and by the Cast step for side
views drawn earlier, and for library copies):
- There's no Claude call; it takes a few seconds.
- A side rig without legs is not kept, because it could not walk with joints.
- The bible's `views.side.hose_report` says why. The Cast page shows "Walks with joints", or "Walks as a drawing: <why>",
  under the side tile.

## Consequences

- Tested on four characters from three looks:
  - Raghav (trousers, a bag and a phone in his hands), Kabir (short legs under a long vest) and Aarav (jeans) rig on
    the first try and walk with bent knees and planted feet.
  - Meera's side view isn't rigged: her skirt hides her legs, and the leg groups are only the feet below the hem. She
    keeps the 0032 swing.
- Raghav's animation test walks right and back in profile with real strides. The test walk is now 22 % of the frame in
  1.2 s, so it shows strides rather than a shuffle.
- Characters in long dresses need their own walk (feet stepping under the hem, the hem swaying). That's a follow-up.
- Three-quarter and back views stay drawings, as agreed: three-quarter walks swing ±16°, and walks towards or away from
  the camera ±8°.
- Diagonal walks plant the feet along the walk's horizontal part only; the up/down part slides with the actor.
- Phase 4 (prop angles), 5 (the camera playbook) and 6 (sound) are next.
