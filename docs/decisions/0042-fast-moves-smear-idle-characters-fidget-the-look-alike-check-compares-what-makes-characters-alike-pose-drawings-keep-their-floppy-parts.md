## Context

Phases A to D (decisions 0037 to 0040) brought principles 1 to 12 of animation into ReelGen
(`docs/animation-principles.md`), but left four pieces open:
- **Smears (principle 7, arcs).** A move too fast to follow jumped from one frame to the next with nothing in between.
  Phase A left smears out; only the whip transition blurred the camera.
- **Fidgeting (principle 8, secondary action).** A character with nothing planned stood frozen apart from breathing,
  blinks and a slow sway. Phase B left fidgeting out.
- **The look-alike check (principle 12, appeal).** Phase D compared whole silhouettes scaled to one height. It gave
  false alarms (unrelated adults of one look scored 0.90-0.93 against 0.85), and the arms counted for so much that a
  copy with one arm swung 20 degrees already fell under the limit.
- **Floppy parts on pose drawings (principle 4).** "Mark floppy parts" and the drawing prompts skipped sitting,
  kneeling and lying drawings, so a seated character's dupatta or braid stayed stiff.

The creator wanted every piece nailed before the next video. Camera height (principle 3) is built at the same time by
another session (decision 0041).

## Decision

**Smears.** On a frame where a part moves faster than a threshold, the kit draws half-transparent copies of the part
along the path it just came.
- **The parts:**
  - a rig's hand group, with what it holds;
  - a drawn arm, with what it holds;
  - the whole character (a dash, a flinch, a jolt).
- **The speeds** are in the character's own heights a second (its box's height on the stage), so a small figure far
  back and a close-up smear alike.
  - A limb's speed is its own move, inside the actor's box: a dash is the body's smear, not the arm's.
  - The camera never counts.
  - A rig's hand is followed at its wrist (the group's origin), so a palm turning (a mirror flip of the hand) doesn't
    read as speed.
  - A drawn arm is followed at its far end.
- **Measured once, like the drag layer.** kit.js `smearLayer` runs after the drag layer, while the page is built.
  - It first scans every other frame of the stretches round each move that can be fast (arm gestures, reaches, walks,
    steps, flinches, jolts; face moves, looks, holds and fidgets never are). In a group with floppy parts the drag
    layer's own samples (15 a second over the whole group) are that scan, so it costs nothing more there.
  - Only where a part reaches `smear_scan` (0.45) of its threshold between two scan samples does it measure every
    frame, on the clip's grid (on twos: every other frame).
  - Each part's placement and speed are read from the transform attributes; the rigs and the drag layer are redrawn
    at each sample.
  - On each frame above the threshold, it keeps a copy of the part as it is drawn on that frame, with the placement
    and opacity of every smear copy worked out.
  - Playing back only shows those copies, so every frame is a pure function of the time.
  - A swap to another drawing (kneeling down, a turn) is never counted as a move.
- **The copies.** There are `smear_copies` (3) of them, at in-between placements from where the part was `smear_len`
  ago to where it is now, turning the short way round its pivot.
  - **"stretch"** (the default): each copy is stretched back along the path from its leading edge, so the copies
    blend into one streak behind the part and never reach ahead of it. A drawn arm turns round its shoulder, so its far
    end follows an arc, not the straight path: it isn't stretched (a first version dragged the copies' shoulders off
    the body) but gets twice as many fainter copies, which blend into a fan pivoting on the shoulder.
  - **"multiples"**: the copies are spaced apart, the newest the strongest.
  - Across a mirror flip, the copies are shifted back along the path instead.
  - The copies sit behind the part (a smear container is inserted just before it), with their ids stripped.
- **A fast turn** pushes the body's smear sideways on the frame the drawings swap, as if it moved at `smear_turn`
  heights a second.
- **Strength.** A smear fades in from its threshold and is at full strength at `smear_full` times it, so it never pops;
  a still frame never smears.
- **Thresholds.** `smear_limb` 8 and `smear_body` 1.4. Measured in the kit on library characters (heights a second):

  | Move | Speed |
  |---|---|
  | normal gesture's hand | 4-7 |
  | snapped gesture | 9-15 |
  | big fist pump | 10 |
  | walk | 0.7 |
  | step | 0.5 |
  | quick dash | 1.5-2 |
  | flinch | 1.5 |
  | snapped flinch | 2.8 |

- **The cartoony dial** (decision 0037) scales the thresholds (divided by its factor), the opacity and length (times
  its root) and the stretch limit, so a storybook look barely smears and a rubbery one smears sooner, longer and
  stronger.
- **The look chooses the style.** A look may set `style.smear` ("stretch" or "multiples"); the look writer is asked for
  it, and `look_motion.apply` sets `smear_style`.
- The whip transition's camera smear is unchanged.

**Fidgets.** A character who is idle for a long stretch makes small, seeded self-adjusting moves. `reelgen/fidgets.py`
plans them when the page is composed, like blinks. The storyboard planner doesn't plan them, so the creator's older
storyboards get them too and the voice re-timing never shifts them.
- **What they are.**
  - A weight shift. A rig plays `fidget_shift`: the relaxed stance with the weight on the other leg, the arms kept
    (a hand stays on the hip). A drawing plays `shift_weight`: the actor leans `fidget_shift_deg` round its feet and
    comes back.
  - Hand fidgets, played by a front rig only (poses.json `fidgets`; every rig's pose table has them, side rigs in
    profile, because one pose track plays on every rig of a character): tucking the hair (when it has hanging hair),
    straightening the dupatta or strap (when it has one), pushing the glasses up (when it wears them; it counts as
    covering the face), scratching the neck, fiddling fingers.
  - A glance away, for everyone (`look_left` or `look_right`).
  - Drawn characters get the glance and the lean. A rig shown in profile only glances. Nobody lying or kneeling shifts
    their weight.
  - A sided fidget uses the free hand: the side away from a hip or pocket hand.
- **How often follows the personality.** A nervous character's gap is `fidget_nervous` × `fidget_gap`, a calm one's
  `fidget_calm` × it, each varied by `fidget_jitter`. The bible's own `fidget` field (nervous, normal or calm) wins over
  reading the personality, acting notes and role.
- **Where they may go.** A fidget only fills a stretch of at least `fidget_idle_min`, starting `fidget_after` into it.
  These are busy, each widened by `fidget_margin`:
  - the character's own moves, holds, walks, turns, reaches and quoted lines;
  - the plan's beats, while the character is the shot's main subject (decision 0039);
  - every reveal and turn, for everyone in the shot;
  - every other character's focus-taking move (one focus at a time).
- **Small and safe.** Fidgets are always `size: small`, so the one-focus check never counts them. They never overlap
  their own character's held expression, so the face-cover check never sees them. A test runs both checks with and
  without fidgets and gets the same answers.
- **The planner's switch.** The plan schema has `fidgets` on every shot and every character (default true). The rule's
  text tells the planner to set it false where stillness is the point: frozen with fear, hiding, a ghost waiting, a
  tableau.
- **Checked on every rig.** `scripts/check_gestures.py` checks every fidget pose on all 39 library rigs, both sides and
  from the relaxed stance.

**The look-alike check** (`reelgen/appeal.py`) compares what makes two characters look alike in the rest pose. Each
drawing is rendered twice, once without its arms and shadow and once as the head alone; every pair is then numpy.
- **body**: the figure without its arms, scaled to one height, half outline (intersection over union) and half inner
  lines (a collar, a fold, glasses, a moustache: an edge map matched within a small tolerance);
- **head**: the same for the head and hair alone;
- **build**: the proportions (head height and figure width to the figure's height, head width), each falling to 0 at
  a 30 % difference;
- **palette**: an area-weighted histogram of coarse colours.

shape = 0.40 body + 0.35 head + 0.25 build; score = shape × (0.9 + 0.1 palette). The colours lower the score by a
tenth at most, so a recoloured copy is still a twin. The limit `cast_silhouette_max` is now 0.80. The Cast page says
why two look alike ("the same build, head shape and body shape").

**Floppy parts on pose drawings.**
- `s4_pose_svg.md` gets a rulebook slot (`s4_pose_svg.drawing`), filled by `cast.drag-parts`: a new pose keeps the
  standing drawing's floppy parts, pivots where they hang in that pose.
- `poses.py` checks every pose against the floppy-part contract (`drag_problems`) and records its parts.
- `design.ensure_drag_parts` ("Mark floppy parts") marks the pose drawings after the front, beside the angles. Each
  pose is checked with its own viewBox and fill rule and kept only when it looks the same.
- `only` ({"front", "views", "poses"}) can redo one kind alone.
- The Cast page lists the poses' parts.
- The kit already swings every drawing's `[data-drag]` groups, so nothing else changes.

**The animation test** ("Watch it move") adds two labelled segments, each only while its rule is published:
- "Smears: snap gestures, a dash, fast turns": a snapped point or arm raise, a fist pump, a flinch, two quick dashes
  and two quick turns;
- "Fidgets: idle, it adjusts itself now and then": 12 s with nothing planned, where the composer's fidgets play.

"Flinch, freeze" moved to the end of the test: a freeze stops a character's idle life for the rest of the shot, so in the
middle it had stopped the breathing (and would stop the fidgets) for the rest of the clip.

`character_demo.page` builds the test's (or any one-shot plan's) page without rendering, for tests.

**Rules.** Rulebook v21 (on top of camera height's v20):
- `animation.smears` (10 settings);
- `animation.fidgets` (13 settings and a storyboard paragraph for the `fidgets` switch);
- `cast.distinct-silhouettes`, edited: the new measure's 7 settings;
- `cast.drag-parts`, edited: the pose-drawing paragraph.

Each behaviour runs only while its rule is published (`scriptgen.rule_on`). Without them the page is byte-identical
(the composer sets `REEL.smears` and adds fidgets only then). Every number is a rulebook setting, and a test checks
that the code's defaults equal the draft's.

## Consequences

- **Older plans** compose as before until the rules are published. Then every reel gets smears and fidgets with no
  storyboard change, and the storyboard and plan.json don't show the fidgets.
- **Real data** (scratch copies in this worktree; the creator's stories and the library untouched):
  - "Mark floppy parts" on Ammi's kneeling drawing (a copy of ammi-ki-awaaz-design) marked dupatta, pallu, braid,
    hair-l and hair-r in one attempt, with a pixel difference of 0.
  - The animation test was rendered for Ammi (rigged, floppy parts) in the story's own dark storybook look (dial
    0.25). There smears are faint and rare, as meant: the snapped points and fist pump and the two dashes. She fidgets
    twice in the 12 s idle stretch: she tucks her hair with her free hand and straightens her dupatta.
  - It was also rendered for Inaya (drawn, holding a toy rabbit) at the rubbery end of the dial (0.75, as a cartoon
    look would play her), to see the smears at their strongest. A swung arm leaves a fan of fading copies of the arm
    and the rabbit, pivoting on the shoulder; a dash or a fast walk trails stretched copies of the whole figure; a
    flinch or a jolt leaves a faint echo above the head. At that dial a normal arm raise smears too, and so does a
    walk in the angry mood.
  - Frames of both were looked at, which led to two fixes before the final renders. The first stretch dragged a
    swinging arm's copies off its shoulder. And a swap to the kneeling drawing read as a jump of the head, a fake body
    smear.
- **Calibration of the look-alike check** on the library: 47 characters, 490 pairs within a look.
  - Different people score 0.44 at the median, 0.70 at the 95th percentile, 0.89 at most.
  - Near-twins made from 10 library characters are all flagged: recoloured 0.89-0.97; one arm or both swung 1.0 (the
    arms are left out); the head moved 0.97-0.98; the hair scaled 5 % 0.86-1.0.
  - The old false alarms are quiet: raghav and sanya 0.90 to 0.68, kabir and priya 0.91 to 0.64, priya and verma_sir
    0.91 to 0.61.
  - Four pairs of the "In a nutshell" look are still flagged: dabral_sir and verma_sir (two bald men in round glasses),
    byte_buddy and gendu (one body in two colours), byte_buddy and dabral_sir, aarav and kabir (one bowl haircut).
    Looked at side by side, they do look alike.
  - The library's Ammi and false Ammi are no longer drawn alike (the false one is a ghostly redraw), so they score 0.63.
- **Build time.** The page now does more work when it is built. On Ammi's animation test (154 s, one long shot, a rig
  and floppy parts) `kit.build` takes 12.6 s: 10 s of that is the drag layer (decision 0040) and 2.6 s the smear layer.
  A first version that sampled every frame round every move took 27 s. A reel's shots are far shorter and pay much
  less.
- **Tests:** `tests/test_smears.py` (the maths in node, the layer in headless Chrome on library characters),
  `tests/test_fidgets.py`, `tests/test_fidgets_kit.py`, `tests/test_appeal.py` (synthetic and library), and new cases
  in `tests/test_drag_parts.py` and `tests/test_poses.py`. `scripts/check_gestures.py` passes on every library rig with
  the fidget poses.
- **Known limits:**
  - **Smears**
    - Only the kit's own planned moves are sampled; the creative layer's choreography doesn't smear.
    - A rig's arm itself isn't copied, only its hand and what it holds.
    - Camera moves never make a character smear (a crash zoom has no subject smear).
    - Speeds ignore the camera's zoom, so a close-up smears at the same speed as a wide shot.
    - A one-frame move between two samples is measured from the frames on either side.
  - **Fidgets**
    - The personality is read by words, unless the bible says `fidget`.
    - A rig's weight shift moves the free foot along the ground (it slides a few units).
    - Most reel shots (2-4 s) are too short to fidget: they show in long holds on a listener and in long shots.
  - **The look-alike check**
    - It gives a score, not a judgement: a disguise built to look like someone is flagged when it really looks alike.
    - Its weights were calibrated on one library.
