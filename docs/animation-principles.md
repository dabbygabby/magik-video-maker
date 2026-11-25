# The 12 principles of animation in ReelGen: what we have, what we don't, the plan

Source: Alan Becker, "12 Principles of Animation (Official Full Series)" (after Frank Thomas and Ollie Johnston),
transcript in `reports/12 principles of animation transcript.md`. Status as of 25 Nov 2026, after the angles work
(ADR 0030-0034), phase A, the motion grammar (ADR 0037: principles 1, 2, 5, 6 and 7 are done), phase B, acting
choices (ADR 0038: principles 8, 9 and 10 are done), phase C, staging (ADR 0039: principle 3 except camera height, and
the depth scale of 11), phase D, drawings (ADR 0040: principles 4 and 12 and the weight and twinning of 11 are
done), camera height (ADR 0041: the rest of principle 3, and walks that shrink into the distance, the rest of 11)
and the open pieces (ADR 0042: smears for 7, fidgeting for 8, a look-alike check that works for 12 and floppy
parts on pose drawings for 4). Every principle is now built. Goal: every principle is in the kit, the planner or
the drawings, and each one is checked by code.

Where things live today:
- **Kit:** `assets/kit/kit.js`, which plays acting moves on drawn groups (`pulse`, `seq`), walks, turns and idle life.
- **Rig:** `assets/kit/hose.js` with `reelgen/rig.py`: poses, `mix`, the pose track and the gait.
- **Planner:** `prompts/s5_plan_script.md` with the rulebook. It directs 23 face and body moves plus 10 rig gestures,
  `actions` (walk, turn, reach) and the camera.
- **Staging:** `reelgen/staging.py`, the deterministic geometry.
- **Drawings:** the bible and cast prompts, `reelgen/views.py` and `reelgen/rig_convert.py`.

Every move today has **one speed and one size**, and goes **rest → pose → rest on a single curve**.

---

## 1. Squash and stretch
Things flatten on impact and stretch with speed, **keeping their volume**; how much tells how soft or heavy they are.

> **Done (phase A, ADR 0037).** One kit helper (`squashOf`, sx·sy = 1) for the flinch (now an impact that keeps
> volume), drawing swaps (a turn dips, a pose change lands), prop arrivals (a slide stretches then squashes, a pop
> lands), a drawn walk's foot contacts, and the face on surprise (squash, stretch, settle). A dash, a fast drawn arm and
> a prop sliding in stretch along the move; a fast rig arm swing stretches its arm. The rig's own `squash` channel now
> keeps the area exactly (x by 1/q). Checked: every kit squash keeps the area (tests/test_motion_grammar.py), the
> "Squash and stretch" segment of the animation test.

- **Have:** the rig's `squash` channel keeps volume (x by 1/√q, y by q). Drawing swaps squash briefly (0.12 s).
- **Missing:**
  - Acting moves don't use it. `flinch` shrinks uniformly (scale 0.93), so it loses volume, the opposite of the
    principle. The swap squash is x only.
  - No squash on landing: a step's contact, a prop arriving, a sit-down, a jump-scare jolt.
  - No stretch on fast moves.
  - On surprise only the eyes grow, not the face.
- **Build:**
  - One `squash(el, amount, origin)` helper in the kit that always keeps volume, used by flinch, swaps, prop
    arrivals, `pose_to` landings and the walk's contact frame.
  - Stretch along the motion on any move faster than a threshold.
  - Face squash-then-stretch on `brows_raise` / `eyes_wide`: the head group squashes, then stretches, then settles.
  - The amount is a per-look dial (softness), in the rulebook.
- **Check:** a kit test that every squash keeps area (sx·sy = 1 ± 2 %). On the animation test clip, a labelled
  "Squash and stretch" segment.

## 2. Anticipation
A small move the other way before the action, so the eye is ready and the action has power. The eyes lead the head
to where something is about to happen.

> **Fully done (26 Nov 2026, rulebook v22): the eyes lead.** Just before something happens in a shot (a free prop
> arriving after the shot starts, a reveal line whose subject is on screen), every other character there glances its
> way: a small quick `look_left`/`look_right` that lands as it happens (`acting.add_look_before`, rule
> `storyboard.look-before`, settings `look_before_s` 0.35, `look_before_after_s` 0.5, `look_before_min_dx` 0.05).
> Nobody glances who is the thing itself, has its back to the camera, is speaking, holding or frozen, already has a
> move of the planner's round that moment, or stands right at it; never too early in the shot or inside the held beat
> before a cut. Small, so it never competes for the focus. On the 8 newest storyboards it added 4 glances and changed
> no plan check.
>
> **Done (phase A, ADR 0037),** except the planner's `look_at` cue before a reveal (that needs the planner: phase B).
> Every rig gesture and reach gets a wind-up key (`rig.track`, `part: -share`), face, head and body pulses wind up,
> walks and steps lean back and sink first (the side rig shifts its weight when it starts in its own drawing), and the
> eyes move before the head on tilts and turns. The QA count of moves with anticipation is not built: every move gets
> one by construction, and the tests check it.

- **Have:** nothing. Gestures, walks, steps, turns and `lean_in` start straight from rest.
- **Missing:**
  - wind-ups;
  - a weight shift before a walk or a step;
  - the eyes moving a few frames before the head on looks and turns;
  - "look before it happens" ahead of a reveal or a scare.
- **Build:**
  - **Every move gets an anticipation key automatically.** In the rig track (`rig.track`), a short key before each
    gesture that moves the main joints a little the other way (about 15 % of the move, 3-6 frames). In the kit, a
    counter-move inside `pulse` for body and head moves. Walks and steps lean back and shift weight for 3-5 frames
    before moving.
  - **The eyes lead:** a turn and a head tilt move the pupils 2-3 frames earlier.
  - **The planner may cue attention:** a `look_at` (who or which side) a beat before a planned reveal or scare,
    tied to the script's `reveal` and `turn` tags. To trick the eye, a scare comes from the other side.
- **Check:**
  - The pose track of every gesture has an anticipation key, and the walk has its weight shift (tests).
  - A QA count: share of moves with anticipation, which should be 100 % of moves above a size.

## 3. Staging
Every moment is unmistakably clear: one place to look, the right framing, ideas pushed until they read.

> **Done (phase C, ADR 0039, and camera height, ADR 0041).** Each
> shot has a main subject (the quoted speaker, else the line's subject, else the shot's actor; `shot.subject`, marked
> on the storyboard). Staging slides a group's cast together so the subject's face sits on a third, or the centre when
> it is alone and faces the camera; a face turned to a side sits on the third behind its gaze (looking room) unless
> the shot marks `looking_room: "behind"`; others facing a near edge slide in when there is room; close-ups aim at the
> same spot. Depth scale (moved here from principle 11): on a deep set a character further back is no bigger than the
> ground's perspective allows (eye level when the angle has no `horizon_y`). Plan checks: one focus at a time (no two
> characters' big moves or gestures at once; the storyboard counts competing actions) and a held beat before a
> reaction shot cuts (code adds the `hold` when it can). Read time: CTA, outro and counter cards stay up long enough
> to read three times (the hook stays fast). Every number is in the rulebook (v18).
>
> Camera height (ADR 0041, rulebook v20): a shot is `eye` (the default), `low` (power, menace) or `high` (small,
> helpless), picked by the planner under `storyboard.camera-height`; the Sets step may suggest a place's heights. The set
> angle is drawn from that height only when a storyboard uses it, from the eye-level drawing: the same place and palette,
> its ground line and horizon where they were asked (`camera_height.set_spec`), checked, else the shot falls back to eye
> level. Every character and free prop gets a deterministic perspective tilt about its feet (from below: taller, longer
> legs, a smaller head; from above: a bigger head, shorter legs), mirrored in Python so staging measures it; a character
> is also drawn from below or above, from its own drawing of that view, where a shot shows it (`cast.height-views`,
> checked like a turnaround angle; a rigged view is rigged again when `rig_convert` can). Staging takes the horizon from
> the height, so the depth scale is right on low and high angles, stands the cast bigger on a low shot and smaller on a
> high one, and aims close-ups on the figure as that camera shows it. The storyboard shows each shot's height, the Sets
> step each angle's heights, the kit page the drawings from below and above.

- **Have:**
  - Strong geometry: heads in the safe band, bodies in frame, no overlaps, kneeling at the head, close-ups aimed
    (`staging.py`).
  - Planner rules: wide to set up a scene, a close-up for a reaction, cut on the emotion.
  - Faces checked on the storyboard.
- **Missing:**
  - **Looking room:** a character facing a side has more space on that side, unless someone is sneaking up.
  - **The main subject on the centre or a third,** never pushed to the side.
  - **One focus at a time:** nothing stops two characters acting at once. While one speaks or acts, the others
    should only react small.
  - **Pauses for a beat to land:** a hold of the reaction before the cut.
  - **Camera height:** a low angle (power, menace) or a high angle (small, helpless). Our cameras only go round the
    place (ADR 0031), never up or down.
  - Text read time: cards other than the hook should stay up long enough to read three times. The hook stays fast
    on purpose, because our reel study wins there.
- **Build:**
  - `staging.py` places the main subject (the speaker or actor of the moment) on a third or the centre and gives
    looking room. Both are deterministic, like the head band.
  - A validation in the plan check: at most one character doing a big move or gesture at any moment; listeners
    get small reactions (blink, look, brows).
  - The planner gets a `hold` on reaction shots (rulebook), and a read-time check for CTA, outro and HUD cards.
  - Camera height as a set-angle option (`camera_height`: eye, low, high). The set angle is drawn from there and
    characters are scaled and placed for it. A low angle also needs the drawings seen slightly from below, so this
    comes last. *(Built: ADR 0041.)*
- **Check:**
  - Staging tests for looking room and thirds.
  - A QA count of "competing actions" (two big moves overlapping), which should be zero.
  - The storyboard view marks the main subject of each shot.

## 4. Straight ahead and pose to pose
Plan by key poses (control), but let physical things (fire, water, dust, hair, cloth) move on their own.

> **Done (phase D, ADR 0040).** A drawing names its floppy parts (`<g id="ponytail" data-drag="0.6" data-pivot="x y">`:
> hair, a dupatta or pallu, a strap, a tail, ears, earrings; the contract is `reelgen/svgkit.py` `drag_problems`, the
> drawing prompts ask for them through the rule `cast.drag-parts`). When the page is built the kit samples every
> floppy part's pivot and resting tip on the stage (the actor's walk, the head, the rig's bones, a lean), runs a damped
> spring on its angle (`dragSim`: the pivot's acceleration and the turning of its frame drive it, a turn kicks it, it
> eases into `drag_max`) and stores it frame by frame, so frames stay seekable. A floppier part swings slower and
> further. The rig converter keeps head parts in the head and draws body parts whole in the chest's or the pelvis's
> frame (`parts.drag`). Existing casts get their parts from "Mark floppy parts" on the Cast step (Claude wraps or splits
> shapes; kept only when the picture is the same, then the angles and the rigs follow); characters built by code for a
> traced look get a braid and pigtails marked. Held props may name a floppy part too (a flag's cloth). Numbers: the rule
> `animation.drag-layer`, scaled by the look's cartoony dial. Checked: a drag part swings past after a stop and settles
> within about 0.6 s (tests/test_drawings_kit.py); the animation test's "Drag" segment.
>
> **Fully done (ADR 0042).** Pose drawings (sitting, kneeling, lying) carry floppy parts too: a new pose drawing is asked
> to keep the standing drawing's (rule `cast.drag-parts`, section `s4_pose_svg.drawing`) and checked against the same
> contract, and "Mark floppy parts" marks the pose drawings of an existing cast like its angles (each kept only when it
> looks the same), so a seated or kneeling character's dupatta or braid swings.

- **Have:** pose to pose everywhere (keys and eases); dust particles seeded, frame by frame.
- **Missing:**
  - **Floppy parts** (hair, dupatta or saree pallu, bag straps, tails, ears) are stiff. They should run frame by
    frame on top of the body's keys.
  - **The key → extreme → breakdown hierarchy:** our moves have two keys (rest, pose); principles 2 and 5 add the
    anticipation, overshoot and settle keys.
- **Build:**
  - A **drag layer.** A drawing names its floppy parts (`<g id="hair-back" data-drag="0.6" data-pivot="x y">`,
    part of the cast contract and the character prompts). At build time the kit simulates each one as a damped
    spring driven by how its pivot moves: the actor's translation, the head, the rig's bones. It is precomputed per
    frame, so it stays deterministic and seekable.
  - Accessories and held cloth get the same.
  - New characters get these parts; existing ones on a "redraw" (see the choices).
- **Check:** a kit test that a drag part swings after a stop and settles within about 0.6 s. On the animation test,
  a "Drag" segment (turn, walk, stop).

## 5. Follow-through and overlapping action
Parts don't move together. The body leads and the tips trail; when it stops, the tips go past and come back.

> **Done (phase A, ADR 0037),** except drag on hair and cloth (principle 4, phase D). Per-joint lags in `Rig.at`
> (shoulder 1 step, elbow and head 2, wrist 3; overshoot growing the same way), a trailing head on leans, steps and
> flinches, a stop that leans past and settles (and a drawn walk that slides 2 % past), drawing swaps that settle, a
> forearm lag and a head nod at the stop in the side gait.

- **Have:** the rig folds the elbow on big swings, and gestures overshoot slightly on the way in (`back` ease).
  Drawn characters have an idle head and arm sway.
- **Missing:**
  - **Offsets between joints:** in `Rig.mix`, every channel moves on the same curve at the same time, so the hand
    never trails the elbow and the head never lags the body.
  - **Settle on stop:** at the end of a walk, a step or a turn, the body doesn't go past and back.
  - **Drag** on hair and cloth (principle 4).
- **Build:**
  - Per-joint time offsets in `Rig.mix`/`at`: the pelvis and spine lead; shoulder +1 frame, elbow +2, wrist and
    hand +3, head +2. Each channel eases with its own delay, and the overshoot is bigger at the tips.
  - In the kit, `pulse` on body moves adds a trailing head; the actor's stop after a walk or step overshoots about
    2 % and settles; drawing swaps settle.
  - The gait's arms already swing against the legs. Add a forearm lag to the swing.
- **Check:** a test that, in a gesture, the wrist's channel reaches its key later than the shoulder's, and that a
  stop overshoots and settles. On the animation test, "Follow-through".

## 6. Slow in and slow out
Movement starts slow, gets fast and ends slow; only machines move at a constant speed.

> **Done (phase A, ADR 0037).** `motion_impact_ease` (expo.out) for flinches, scares and landings; a pose change
> accelerates into its landing. A lint test runs every acting move, a drawn walk and a rig walk through the kit and
> fails on any `none`/linear ease on a character except the shiver.

- **Have:** this is covered. Every tween is eased (power2, sine, back), walks have a soft start and stop
  (`walkEase`), and `shiver` is linear on purpose.
- **Missing:**
  - The exceptions: an impact should hit at full speed with no slow-in at the moment of contact (a fall, a slam,
    a jump scare), then slow out.
  - A check that nothing new is linear by mistake.
- **Build:** an `impact` ease (fast in, slow out) for flinches, landings and scares. A lint in the kit tests: no
  `linear` or `none` ease on character or camera moves except the listed ones.
- **Check:** the lint test.

## 7. Arcs
Living things move on curves; straight in-betweens look mechanical.

> **Done (phase A, ADR 0037),** except smears (optional, left for later). Steps lift mid-way (`motion_arc`), a drawn
> walk's bob follows the same number, eye looks curve (`motion_look_arc`), and a turn dips while the drawing swaps.
>
> **Fully done (ADR 0042): smears.** On a frame where a part moves faster than a threshold, the kit draws
> half-transparent copies of it along the path it just came: a rig's hand with what it holds, a drawn arm with what it
> holds, the whole character (a dash, a flinch, a jolt; a fast turn smears sideways). The copies are stretched into one
> streak or spaced apart (`smear_style`; a look's `style.smear`). Speeds are in the character's own heights a second (a
> limb's own move, the body's left out; the camera never counts), measured once when the page is built (a scan every
> other frame round each move that can be fast, then frame by frame where a part comes near its threshold; the drag
> layer's samples double as the scan), and every smear frame's copy is kept, so frames stay seekable. A drawn arm
> turning round its shoulder smears as a fan of fainter copies; a hand or a body is stretched back from its leading edge. Thresholds, length, copies
> and opacity are the rule `animation.smears`, scaled by the look's cartoony dial (a storybook look barely smears).
> Checked: a smear shows only on frames measured above the threshold and never on a still frame or a slow move
> (tests/test_smears.py, headless Chrome on library characters); the animation test's "Smears" segment. The whip
> transition's camera smear is unchanged.

- **Have:** rigged limbs swing at their joints, so hands follow arcs; the elbow folds on big swings; the gait's
  pelvis bobs.
- **Missing:**
  - Actor translations move in straight lines: steps, a drawn character's walk, the slide on `step_back` and
    `step_forward`.
  - Head turns (drawing swaps) have no dip.
  - Eye looks slide straight.
  - Very fast moves have no smear.
- **Build:**
  - Translations ride a shallow arc: a small y lift mid-move scaled by distance, and a dip on the step's contact.
  - A head turn dips about 2 % mid-swap.
  - Looks follow a slight curve.
  - A smear (a stretched, half-transparent copy of the moving limb or prop) on moves faster than a threshold.
    Phase 5's whip pan has motion blur for the camera; this is for limbs.
- **Check:** a kit test that a step's path is not straight (its mid point is off the chord). On the animation test,
  "Arcs".

## 8. Secondary action
Smaller actions that support the main one and tell how it's done (an angry walk: fists, bobbing head), without
stealing it.

> **Done (phase B, ADR 0038).** 21 new rig gestures, each with a profile version and checked on all 39 library rigs
> and the side rigs (`scripts/check_gestures.py`): hand to chin, hand over mouth, wiping a tear, rubbing hands, clenched
> fists, hugging oneself, scratching the head, facepalm, covering the ears, shh, beckoning, crossed arms, hands on
> hips, wave, clap, and namaste, pleading hands, tauba (both earlobes), a hand on the heart, a finger wag, a forehead
> slap. Repeating ones (wave, clap, rubbing, a finger wag...) go back and forth while they hold (`cycle`). Walk moods
> (angry, scared, tired, happy, sneaky) in the side rig's gait and the drawn walk. Planner rules: one main action a
> moment, secondary actions colour it and get their own beat when they matter; a plan check stops a hand covering the
> face while a held expression is the point of the moment (`acting.face_cover_problems`). Fidgeting is left out.
>
> **Fully done (ADR 0042): fidgeting.** A character idle for a long stretch makes small, seeded self-adjusting moves,
> planned by the composer like blinks (`reelgen/fidgets.py`): a weight shift (a rig moves its relaxed stance onto the
> other leg, a drawing leans a little), a hand tucking the hair, straightening the dupatta, pushing the glasses up
> (when it has them), scratching the neck, fiddling fingers (poses.json `fidgets`, checked on every library rig), or a
> glance away. A nervous character fidgets more often, a calm one less. Never on the shot's main subject during a beat,
> during a hold, during a reveal or a turn, or while another character takes the focus; never over a held expression;
> always small (the one-focus check never counts them). Drawn characters get the glance and the lean; a profile rig only
> glances. The planner switches it off with `fidgets: false` on a character or a shot. Numbers: the rule
> `animation.fidgets`. Checked: tests/test_fidgets.py and tests/test_fidgets_kit.py; the animation test's "Fidgets".

- **Have:** breathing, blinks, idle sway, and looks and brows the planner can add.
- **Missing:**
  - **Vocabulary:** no hand to face or chin, wiping a tear, covering the mouth, rubbing hands, clenched fists,
    fidgeting, scratching the head, hugging oneself, a wave. Gestures in profile are only approximations
    (ADR 0033).
  - **A walk with an attitude:** angry, scared, tired or happy changes the arms, head and pace.
  - **Rules:** a secondary action never covers the face during an expression the moment needs, and gets its own
    time when it matters.
- **Build:**
  - About a dozen new rig gestures (`assets/kit/poses.json` and body spots), each with a profile version. A walk
    `mood` (gait settings: arm swing, bob, lean, pace, fists).
  - Planner rules: the primary action of a moment, and the secondary actions that colour it.
  - A check that no hand-to-face gesture overlaps a held face expression the planner marked as the beat.
- **Check:** pose library tests, plus a planner validation and a test for the face-covering rule. On the
  animation test, every new gesture.

## 9. Timing
How many frames a move takes changes what it means: the same head move is a hit, a dodge, a "come here" or a
stretch.

> **Done (phase B, ADR 0038).** Every acting move and gesture has a `speed` (snap about 0.1 s in, quick, normal, slow
> about 0.7 s); the release, the wind-up and the settle scale by the square root, so a snap still winds up. Defaults
> come from the script (a shocked or scared line snaps, a thoughtful or sad one is slow, a gesture may have its own) and
> the planner may override them. `hold` keeps a character still for a beat (its move keeps its pose, breathing, sway
> and blinks pause). A look may animate on twos or threes (`style.on_twos`, `motion_steps`): character tweens and rig
> poses step on the clip's grid while the camera stays smooth. On twos is the look writer's judgement, not measured
> from reels (a whole frame's change is mostly the camera and the cuts).

- **Have:** the planner sets how long a move holds (`dur`).
- **Missing:**
  - **Speed as an acting choice:** gestures are always 0.3 s in and 0.4 s out, face moves 0.25 s, whatever the
    emotion.
  - **Holds:** a pose kept still a few frames to read.
  - **Animating on twos:** poses held every other frame, for a hand-drawn feel, chosen per look.
- **Build:**
  - Acting and gestures get a `speed`: snap (about 0.08-0.12 s), quick, normal or slow (about 0.6-0.9 s). The kit
    and rig turn it into in and out times.
  - Rules tie speed to the beat: a shock snaps, a thought is slow, a "come here" is quick.
  - A look-level `on_twos` (or threes) that steps the pose track and acting at 15 fps while the camera stays smooth.
    The reference reels can say whether a look animates on twos (phase 5 measures motion).
- **Check:** a test that speed changes the key times; a test that on twos holds every other frame of acting while
  camera tweens are untouched.

## 10. Exaggeration
Push the essence of a pose or feeling until it reads: sadder, wilder, more convincing, not more distorted. Quick
moves need more.

> **Done (phase B, ADR 0038).** Every move has a `size` (small 0.6×, normal, big 1.5×, huge 2×); snaps push 20 % and
> quick moves 10 % further; the look's cartoony dial scales every size (its square root); nothing goes past 2.2× and
> each face part has its own limit. Big and huge moves hold their extreme 2 and 4 frames (an accent). Defaults: the
> subject of the hook, a turn, a proof and the reveal moves big, listeners react small; a plan check wants at least
> one big move on the subject of every reveal and turn (`acting.beat_move_problems`).

- **Have:** nothing. Amplitudes are fixed (eyes 1.28×, head tilt 8°, lean 5°, brows −14 px).
- **Missing:**
  - **A size:** the punch line, the reveal or the scare should be bigger than a passing glance.
  - **A push on quick moves.**
  - **An accent:** the extreme pose held 2-4 frames.
- **Build:**
  - Acting and gestures get a `size`: small, normal, big or huge, multiplying the amplitude with limits so a face
    never breaks.
  - Quick moves scale their extreme up automatically.
  - Big moves hold their extreme for an accent.
  - Rules: the beat tags (`reveal`, `turn`, `proof`, the hook) get `big`, listeners `small`.
  - A per-look exaggeration dial: a grounded storybook look against a rubber-hose cartoon look.
- **Check:** a test that `size` scales the extreme within limits. A QA check that each reveal or turn beat has at
  least one big move on the subject.

## 11. Solid drawing
Forms have volume, weight and balance in 3D space; avoid twinning (both arms or legs doing the same thing).

> **Done (phase D, ADR 0040);** the depth scale was built in phase C (`staging.py`, ADR 0039) and walks into the
> distance with camera height (ADR 0041): on a deep set, at any camera height, staging gives each walk the size it ends
> at by the ground's perspective (`depth_scale`, from the same horizon as the depth scale; rule `storyboard.walk-depth`)
> and the kit scales the walker about its feet with the walk's own ease, so it shrinks as it walks away and grows as it
> comes back. Every rigged character
> stands relaxed when it isn't acting (`rig.relaxed_pose`): the hips over the leg that carries the weight and tilted,
> the shoulders countering, the free knee soft and its foot a little out, and a hand on the hip, tucked in a pocket or
> the free arm hanging loose, by the bible's `stance` or the personality. Gestures are layered on it and return to it;
> the front drawing stays the reference; a side rig walks from its drawn stance. Symmetric gestures (a shrug, a clap,
> namaste, hands on the head: `rig.symmetric`) play the free arm `twin_lag` later and `twin_share` short of the pose
> (only late when the hands must meet), and idle arms never sway as a mirror image. The drawing prompts ask for an
> asymmetric, weighted pose (`cast.weighted-pose`). Numbers: the rule `animation.weight-and-twins`. Checked: tests that
> the stance and symmetric gestures differ left and right (tests/test_stance.py); `scripts/check_gestures.py` runs
> every gesture and spot from the relaxed stance, each hand style and weight side, on all 39 library rigs.

- **Have:**
  - Four angles per character, checked against the front (ADR 0030).
  - The camera picks the drawing (ADR 0031) and props turn (ADR 0034).
- **Missing:**
  - **Twinning:** front drawings stand perfectly symmetric (both arms hanging alike) and idle keeps it; symmetric
    gestures (`shrug`) mirror exactly.
  - **Weight:** no weight shift or relaxed stance.
  - **Depth:** characters further back aren't placed smaller by a ground perspective rule. *(Built in phase C, ADR
  0039: it lives in staging; walks into the distance in ADR 0041.)*
- **Build:**
  - A relaxed standing stance per rigged character (weight on one leg: hip and pelvis offset, one knee soft, one
    hand on the hip or in a pocket by personality). It's the rest stance when not acting; the front drawing stays
    the reference.
  - A small left/right offset on symmetric gestures (one side a few degrees and frames behind).
  - Staging scales characters by their ground position on deep sets (from the set angle's horizon).
  - Character prompts ask for an asymmetric, weighted pose.
- **Check:** a test that the rest stance and symmetric gestures differ left and right; a staging test for depth
  scale.

## 12. Appeal
Characters are pleasing or interesting (villains too): clear shapes, played proportions, simple enough to animate.

> **Done (phase D, ADR 0040).** The bible names each character's `signature` (the shape or feature its appeal comes
> from) and the drawing prompt pushes it (`cast.signature`). After every Cast run, `reelgen/appeal.py` compares the
> fronts' silhouettes scaled to the same height; two that overlap more than `cast_silhouette_max` (0.85) are named on
> the Cast page as looking alike (rule `cast.distinct-silhouettes`, advice only). Checked: tests on near-twins and
> distinct pairs (tests/test_appeal.py). The measure is a silhouette's whole outline: arms count for a lot, so one
> arm moved a little already drops a near-twin under the limit; comparing the head and torso alone would be finer.
>
> **Fully done (ADR 0042): a look-alike check that works.** It now compares what makes two characters look alike, in
> the rest pose: the body's shape with both arms left out, the head-and-hair shape, the proportions (head to body,
> width to height) and the colours; inner lines (a collar, glasses, a moustache) count with the outlines. The colours
> can lower the score by at most a tenth, so a recoloured copy is still a twin. Calibrated on the library (47
> characters, 490 pairs within a look): different people score 0.44 at the median and 0.70 at the 95th percentile;
> every near-twin made from a library character (recoloured, an arm or both swung, the head moved, the hair changed a
> little) scores 0.86-1.0 against the limit of 0.80. The old false alarms (raghav and sanya, kabir and priya, 0.85-0.91)
> are 0.47-0.68 now; the four pairs still flagged are one look's template twins (two bald men in round glasses, one body
> in two colours, one bowl haircut), which do look alike. Numbers: the rule `cast.distinct-silhouettes`.

- **Have:** the bible asks each character to be recognisable in silhouette and by palette and different from the
  others; flat, simple shapes; looks learnt from screenshots and reels; the creator picks among candidates.
- **Missing:**
  - **A check:** nothing tests that the cast's silhouettes actually differ.
  - **The defining feature pushed:** the prompts don't name each character's signature feature to exaggerate.
- **Build:**
  - A cast check: the silhouette overlap between any two characters (fronts, scaled to the same height) must stay
    under a limit, else the Cast step says which two look alike.
  - The bible names each character's `signature` (the shape or feature their appeal comes from), and the drawing
    prompt pushes it.
- **Check:** a test of the silhouette check on near-twins and distinct pairs.

---

## Build phases

| Phase | Principles | Where | Effort |
|---|---|---|---|
| **A. Motion grammar** (automatic, every reel) — **done, ADR 0037** | 2 anticipation, 5 follow-through and overlap, 1 squash and stretch, 7 arcs, 6 impacts | `hose.js` (mix, track), `rig.py`, `kit.js` acting, walks, swaps | Large |
| **B. Acting choices** (the planner directs them) — **done, ADR 0038** | 9 timing (speed, holds, on twos), 10 exaggeration (size, accents), 8 secondary action (gestures, walk moods, rules) | schema, rulebook, `kit.js`, `poses.json` | Large |
| **C. Staging** — **done, ADR 0039; camera height ADR 0041** | 3 (looking room, thirds, depth scale, one focus, holds, read time; camera height last) | `staging.py`, plan checks, rulebook; camera height: `camera_height.py`, set and character drawings from below and above | Medium, plus large for camera height |
| **D. Drawings** — **done, ADR 0040** (the depth scale is phase C's, ADR 0039; walks into the distance ADR 0041) | 4 drag layer, 11 weight and anti-twinning, 12 appeal checks | cast contract and prompts, `rig_convert`, `kit.js` drag simulation, cast checks | Large |
| **E. The open pieces** — **done, ADR 0042** | 7 smears, 8 fidgeting, 12 a look-alike check that works, 4 floppy parts on pose drawings | `kit.js` smear layer, `reelgen/fidgets.py` and `poses.json` fidgets, `appeal.py`, the pose prompt and "Mark floppy parts" | Medium |

Each phase:
- keeps the existing tests passing and adds its own;
- adds labelled segments to the animation test clip ("Watch it move"), so the creator sees each principle on a
  real character;
- puts its numbers in the rulebook (kit settings), not in code, so a look can turn them up or down;
- ends with a QA measure on real renders.

Phase 5 (the camera playbook) is changing the camera code in `kit.js`, so phase A starts after it merges or keeps
to the rig and acting functions.

## Decided by the creator (25 Nov 2026)

1. **How cartoony:** per look. Each look has its own dial for squash, overshoot and exaggeration, learnt from its
   reference reels when it has them, with a sensible default otherwise.
2. **Drag parts:** every newly drawn character gets named floppy parts; existing casts get them through a redraw
   button on the Cast step.
3. **Camera height (low and high angles):** last, after phases A-D.
4. **Order:** A motion grammar → B acting choices → C staging → D drawings.
