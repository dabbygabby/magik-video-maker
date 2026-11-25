## Context

Phase C of the plan to bring the 12 principles of animation into ReelGen (`docs/animation-principles.md`): principle 3, staging, which asks that every moment is unmistakably clear, with one place to look. Phases A (decision 0037) and B (decision 0038) made each move read well; nothing yet decided where the eye goes.

`reelgen/staging.py` already kept heads in the safe band, bodies in the frame, people apart and kneelers at the head of someone lying, and aimed close-ups at the faces. What it didn't do:
- it put no one on a third and gave nobody looking room, so a speaker could stand on the frame edge;
- it never sized people by depth, so someone placed further back kept the size of the person in front;
- nothing stopped two characters from acting big at the same time;
- reaction shots cut away while the reaction was still moving;
- cards were timed without asking whether they could be read.

Measured on the creator's eight newest storyboards (rulebook v6 to v11):
- 13 competing actions (two characters' big moves or gestures at the same moment), in three of the plans;
- 30 reaction close-ups that cut away, none held still before the cut;
- every "Follow for Part N" outro up for 2.05 s;
- two CTA cards up for about 2 s while their text needs 3 to 3.75 s to read three times.

The creator decided:
- the order A → B → C → D;
- camera height (low and high angles) comes last, after phase D, because it needs sets and drawings seen from below or above;
- depth scale moves here from principle 11 (solid drawing), because it lives in staging.

## Decision

**The main subject of a shot.** Each moment's subject is:
- the quoted speaker, when on screen;
- else the line's subject, as phase B finds it (`acting.subject`: the only character, else the one clearly nearest the camera's aim);
- else the actor of the moment: the character clearly doing the most while the line plays, with moves weighed by size and gestures counting extra.

The shot's main subject (`acting.main_subject`) is the moment subject that holds most of the shot's time. When two characters share it closely, there is none. Staging writes it on every shot as `subject`. The studio's storyboard outlines that character in amber with a ▼ marker and says "Main subject: <name>" under the shot. Older plans get it worked out when shown.

**Thirds and looking room** (`staging._compose`, rule `storyboard.looking-room`). Deterministic, like the head band. In each group (a shot plus the continuous shots merged into it), staging takes the first shot that isn't a close-up and whose actors still stand where they started. It slides the whole cast together, so the planner's blocking is kept: who is left or right, the spacing, and a kneeler at someone's head. The slide lands the subject's face:
- on the centre, when it is alone and faces the camera;
- on the third behind its gaze, when it looks to a side (a three-quarter or side drawing), so the space opens in front of it;
- on the third ahead of its gaze when the shot says `looking_room: "behind"`, a new plan field for a threat from behind (a sneak-up, a ghost over the shoulder);
- otherwise on the nearest third.

The slide stops at `staging_compose_shift` (18 % of the width, both passes together) and where a head or too much of a body would leave the frame. Someone else facing the near edge, with less than `staging_look_room` of the frame ahead of the face, slides back towards the room if nothing is in the way. Close-ups and re-aimed mediums zoom about the point that puts the subject's face in the same place, as far as keeping every head in the band and the frame allows (`_frame_subjects`).

Staging runs the composition before its fit loop, and again after it on the fitted cast. The hard rules still win: heads in the band, bodies in the frame, no overlaps, kneelers at the head.

A pose drawing says nothing about where a character looks. The first demo treated "kneeling" as a turned drawing, the way the default kneeling brief draws it, and pushed the chalawa (who crawls straight at the camera) off centre, cutting its arm.

**Depth scale** (`staging._depth`, rule `storyboard.depth-scale`). A set angle with a ground line (`ground_y`) or a horizon (`horizon_y`) is deep. Every drawn angle today has a ground line; an angle can say `depth: "flat"`, and a setting without drawn angles is flat.

In a group's opening placement on a deep set, someone standing further back than the front character, by more than `staging_depth_tol` of the frame, is no bigger than ground perspective allows: s_front × (y − horizon) / (y_front − horizon).
- With no horizon drawn, the horizon sits at the front character's eye height (an eye-level camera, `staging_horizon_eye`). Standing 0.06 of the frame further back makes a figure about 15 % smaller.
- It only shrinks. A figure the planner made smaller, such as a child or someone far off, keeps its size.
- Nothing goes below 0.4. A figure that would have to steps forward instead, to where 0.4 stands.

Flat sets are unchanged. The horizon field is ready for camera height, which will set it per angle.

**One focus at a time** (`acting.focus_problems`, rule `storyboard.one-focus`). A plan check, sent back to the planner like the other plan problems. At most one character makes a big move or a gesture at any moment: a `big` or `huge` move, a rig gesture of normal size or more, or a reach. Two such moves by different characters may overlap by up to `focus_overlap_s` (0.15 s). The fix names who keeps the moment (its subject) and tells the planner to make the other's move small or give it its own beat after.

Phase B's defaults already shrink listeners, so this catches what the planner forces. `acting.competing_actions` is the QA count. The storyboard shows it as an advice check ("competing actions: 0"), next to the reel study's face checks.

**A held beat before the cut** (rule `storyboard.hold-before-cut`). A reaction shot is a close-up whose main subject reacts (it has an acting move) and isn't speaking in the last beat, followed by a cut (any transition but `continuous`) or the end.
- `acting.add_cut_holds` gives its subject a `hold` (phase B's move) that ends at the cut and lasts at least `hold_before_cut_s` (0.4 s). The hold starts where the last reaction is still in its pose, so the pose is what's kept. When the reaction let go more than `hold_before_cut_max` (1.2 s) before the cut, the character just keeps still for the beat.
- `acting.hold_problems` sends back a reaction that starts inside the last beat, which can't land.
- The planner's prompt says the same.

**Read time** (`reelgen/readtime.py`, rule `storyboard.card-read-time`). Every card but the hook stays up long enough to be read three times: `card_reads` × words ÷ `card_read_wps` (4 words a second), at least `card_read_min_s`. Words are counted in any script; Devanagari vowel signs stay inside their word, and icons don't count.
- A silent CTA card starts early enough, but never before the last line starts.
- The voices step leaves enough silence after the last line for the outro: "Follow for Part 2" now gets 3 s instead of 2.
- A spoken CTA card lasts as long as its line, and a counter's numbers change on the script's item lines. Both are shown as advice on the storyboard when they are short.
- The hook card stays fast on purpose: the reel study's winning reels open fast.

**Rules.** Rulebook v18 adds five rules:
- `storyboard.looking-room`: 3 settings, a line for the new `looking_room` field and a directing paragraph;
- `storyboard.depth-scale`: 2 settings and a paragraph;
- `storyboard.one-focus`: 1 setting and a paragraph;
- `storyboard.hold-before-cut`: 2 settings and a paragraph;
- `storyboard.card-read-time`: 3 settings.

Each behaviour and each check runs only while its rule is published (`scriptgen.rule_on`). Without them, `staging.stage(shots, geo)` stages exactly as before, and `plan_cards` and the voice's outro silence are unchanged. The QA restage (`s7_qa`) and the voice re-timing (`retime`) use the same arguments as the planner (`s5_plan.staging_args`, `s5_plan.read_cfg`). The code's defaults equal the published settings (a test checks it).

## Consequences

- No storyboard field is required of older plans. They stage and compose as before until they are planned or restaged again, and the storyboard view works out their main subject when it shows them.
- A new plan carries `subject` and `looking_room` on every shot, and the holds the cut needs.
- Tested on copies of three real parts in this worktree (`scripts/staging_demo.py`, no LLM calls), each staged twice from the same shots: as staging worked before, and with the v18 rules. Both versions were assembled with the part's own creative layer and snapshotted by HyperFrames, one at a time.
  - **Chalawa** (horror, dark storybook look): 18 of 19 shots changed. Raghav no longer stands on the frame edge, and Meera, further back, is drawn a little smaller. 2 holds were added.
  - **Ammi Ki Awaaz** (horror, dark storybook look): 16 of 17 shots changed. Ammi, the speaker, moves from the edge onto the right third, and the lying close-up centres Inaya's face. 3 holds were added.
  - **Dabral Sir: Kirchhoff's loop rule** (physics explainer, In a nutshell look): 6 of 13 shots changed. Dabral Sir was cut by the left edge; now all three are in frame, with Aarav, the speaker, on the right third. 1 hold was added.
  - Staging's own problem list stays empty on all three.
  - Competing actions are 0, 0 and 6. Dabral Sir's 6 are Priya's reaches to her hip while Aarav or Dabral Sir gesture; the new check sends them back to the planner.
- Tests: `tests/test_staging_principles.py` (30) and `tests/test_storyboard_subject.py` (3). The full suite fails exactly as an untouched copy of the branch's base does in this worktree: 87 tests that need `.env`, the creator's `work/` jobs or the reel study's data.
- Known limits:
  - A continuous group is composed once, at its first framed shot. Later continuous wide shots and walk ends are left to the camera's aim.
  - Depth only sizes the opening placement. A walk into the distance keeps its size, because the kit's walk doesn't scale; that needs a small kit change.
  - The eye-level horizon is a guess for angles painted low or high. Camera height will set `horizon_y` per angle.
  - A character drawn standing on something raised (a bed, a roof) further up the frame is shrunk as if it stood further back.
  - A re-aimed medium whose zoom can't keep every head inside was already cropping its edge character. A composition slide can crop it a little more (Ammi Ki Awaaz, p1s3_i).
