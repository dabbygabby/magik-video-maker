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
| Library check | `scripts/check_gestures.py [-v]` | Every gesture (both sides, every cycle pose) and spot on every rig in `library/cast` and the side rigs, with the real runtime: fails when a front pose misses its target by more than 3 units or any pose throws. Since decision 0040 also from the relaxed stance (each hand style, both weight sides). Run it after changing `poses.json` or the stance numbers. |
| Animation test | `reelgen/character_demo.py` (Cast step → "Watch it move") | A labelled clip of the character playing every gesture, face move, the mouth, a walk and turns, rendered like a reel (ADR 0028). |

## What a rigged character can do

- **Stances** (`pose` in the plan): `standing` always, plus the ones in the hose file's `stances` (Arjun: `sitting`, with
  his own armchair drawn behind him). Other poses (`kneeling`, `lying`) and the three-quarter view stay drawings.
- **Gestures** (`acting[].do`): explain_l/r, shrug, count, hands_on_head, slump, fist_pump_l/r, phone_l/r, hold_up_l/r,
  and since decision 0038 hand_to_chin_l/r, hand_over_mouth_l/r, wipe_tear_l/r, rub_hands, clenched_fists, hug_self,
  scratch_head_l/r, facepalm_l/r, cover_ears, shh_l/r, beckon_l/r, arms_crossed, hands_on_hips, wave_l/r, clap, and the
  Indian set: namaste, pleading, tauba (both earlobes, apology), hand_on_heart_l/r (kasam), finger_wag_l/r ("nahi
  nahi"), forehead_slap_l/r ("arre yaar"). The old arm_raise_l/r and point_l/r are played as gestures too. At normal
  speed a gesture arrives in 0.3 s, holds for `dur`, and goes back in 0.4 s. It is layered on the stance, so a seated
  character gestures seated.
- **Acting choices** (decision 0038): a gesture's `speed` scales its arrive and release times and its wind-up
  (`rig.track` item fields `in`, `out`, `antic`), its `size` makes the pose that much further from the stance (a pose
  key's `size`: hose.js `Rig.amp` takes the body channels all the way and the arm angles half way; a hand sent to a
  spot still lands there; joint limits clamp the rest), and a big or huge one hits an extreme (`accent`, `extreme`),
  holds it 2-4 frames and settles (`settle`).
- **Library fields** a gesture in `poses.json` may carry: `cycle {pose, period}` (a repeating gesture: while it holds it
  goes back and forth to that pose, which the table names `<gesture>~b`: wave, clap, rubbing hands, scratching, a finger
  wag, beckoning, pleading, tauba), `profile` (its own numbers for side-view rigs where the front's would put a hand
  inside the head or the torso), `covers_face` (a hand over part of the face: the plan check keeps it off a held
  expression that is the point of the moment) and `speed` (its own speed when the moment sets none: a forehead slap
  snaps, wiping a tear is slow). Spots: head, ear, chin, chest, hip, and mouth, forehead, heart.
- **Walk moods** (decision 0038): a side-rig walk's `mood` (hose.js `MOODS`: angry, scared, tired, happy, sneaky)
  changes the stride and cadence, the arm swing, the lean and the lift, and holds a posture over the walk (a hunch, a
  slump, a crouch, sneaking hands held up, fists, a bouncy dip on each contact).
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

- **The relaxed stance** (decision 0040): with a bible character's stance (`rig.stance_of`: its `stance` or its
  personality; the weight side from its id) a front rig's `standing` and `rest` are `rig.relaxed_pose`: the hips
  over the weight leg (`body_x`) and tilted (`lean`), the chest countering (`spine`), the head level (`head_tilt`), the
  free knee soft (`splay`) and its foot out (`foot_x`), a small `body_y` drop so the weight leg still reaches, and a
  hand on the hip (`reach_<w>` to `hip_<w>`, elbow out), tucked in a pocket (behind the hip, arm layer back) or the free
  arm hanging loose. Gestures are layered on it: their `lean`, `spine` and `head_tilt` add to the stance's, and a
  gesture that leaves the hip arm alone keeps its hand on the hip (hose.js `full()` lets a pose take over an arm the
  stance had sent somewhere). The numbers are the rulebook's `stance_*` settings. A side rig keeps its drawn stance.
- **Twins** (decision 0040): a symmetric gesture (`rig.symmetric`: both arms mirror each other, or both hands go to
  mirrored spots) gets `twin {side, lag, share}` on every key `rig.track` makes for it: the free arm starts `twin_lag`
  later and, unless its hand was sent to a spot, stops `twin_share` short of the pose (hose.js `_twin`).
- **Floppy parts** (decision 0040): a part on the head stays in `parts.head`; a part hung on the body is in
  `parts.drag` (`{id, frame: chest | pelvis, layer: under | torso | over | top, markup}`), drawn whole in that bone's
  frame. When drawn apart it would change the picture, the converter keeps it in the torso and still (a note says so).
  The kit swings each one (kit.js `dragLayer`).
- **Fidgets** (decision 0042): poses.json `fidgets` (tucking the hair, straightening the dupatta, pushing the glasses
  up, scratching the neck, fiddling fingers) are added to every rig's pose table like gestures (`rig.fidget_names`; a
  side rig's in profile, since one pose track plays on every rig), plus `fidget_shift`, the relaxed stance with the
  weight on the other leg and the arms kept (the stance itself on a rig without a relaxed stance). `reelgen/fidgets.py`
  places them in idle stretches; `composer.rig_items` turns them into pose keys with their own times (`fidget_in`,
  `fidget_out`), no size or accent. `scripts/check_gestures.py` checks them like gestures.
- **Smears** (decision 0042): the kit follows each rig hand group's origin (the wrist) for its speed and copies the
  hand group (with what it holds) when it moves faster than `smear_limb`.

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
