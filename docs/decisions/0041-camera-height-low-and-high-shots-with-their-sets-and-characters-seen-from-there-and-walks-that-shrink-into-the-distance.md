## Context

Phase C of the plan to bring the 12 principles of animation into ReelGen (decision 0039) left one piece of principle 3,
staging, for last: camera height. A low camera (looking up) gives a moment power and menace; a high one (looking down)
makes someone small and helpless. Our cameras only went round a place (decision 0031), never up or down. The creator
decided on 25 Nov 2026 to build it after phase D (decision 0040), because a low angle needs sets and characters seen
from below, not just a different crop.

Phase C also left out the open piece of principle 11's depth: someone placed further back was drawn smaller, but a walk
into the distance kept its size, because the kit's walk could not scale.

Today's sets already include "low" angles by name (Chalawa's `low_ground`, Ammi Ki Awaaz's `door_gap_low`). They are
painted low, but nothing knew that: the characters on them were drawn and staged as at eye level.

## Decision

**A shot says how high the camera stands.** `camera_height` is `eye` (the default: every older plan and set is eye
level), `low` or `high`.
- The storyboard planner picks it per shot under the rule `storyboard.camera-height`: almost every shot stays at eye
  level, and a height goes to the one or two moments of a part that are about power.
- A new height is a new set-up: a `continuous` shot that changes it becomes a cut, and staging and the composer never
  merge two heights into one group.
- The planner sees every set angle's heights with their ground lines, and whether each is drawn already or suggested.
- Where the Sets step plans angles, it may suggest the heights a place will need (`heights`, kept on the angle as
  `heights_planned`). Nothing is drawn for a suggestion.

**A set angle is drawn from a height only when a storyboard uses it** (`reelgen/camera_height.py`,
`design.ensure_set_heights`, prompt `s4_set_height`). This runs after the plan is checked, the way prop angles do
(decision 0034), and draws into the story's kit so every part shares it.
- The drawing is the same place: Claude repaints the eye-level angle's own SVG, with the same objects and palette,
  from the new height.
- It is asked to put its ground line and its horizon at fixed places (`set_spec`):
  - low: the ground line 0.06 of the frame lower, and the horizon 0.35 of a standing figure's eye height above it
    (more ceiling or sky shows);
  - high: the ground line 0.04 higher, and the horizon 1.9 eye heights above it, above every head (more floor shows).
- It declares both lines on `#ground` (`data-ground-y`, `data-horizon-y`) and is kept only when they are within 30
  units of where they were asked.
- It must also pass the set checks (layers, foreground confinement, a dark caption band), and at least 70 % of its
  colours must be the eye-level angle's.
- A height that still fails falls back to eye level for its shots (`camera_height_wanted` records what was asked), and
  the plan is staged again.
- Redrawing the eye-level angle drops its heights, because they were drawn from the old picture.

**Characters and props are seen from the same height, in two layers.**
- **A deterministic tilt for everyone** (`camera_height.tilt_css`), for any drawing, rig or not, and any pose. A CSS
  perspective tilt turns the figure about its feet:
  - from below, the figure is stretched 1.2× upwards, then leans 12° back into the picture: it is a little taller, its
    legs longer, its head smaller and its sides converge upwards;
  - from above, it is squashed to 0.85×, then leans 14° towards us: its head is bigger and its legs shorter.
  - The perspective distance is 2.4 standard figure heights in px, so a small prop barely distorts.
  - `tilt_point` is the same transform in Python, checked against Chrome to 0.2 px, so staging measures exactly what
    the page shows.
- **Drawings from below and above where a shot needs them** (rule `cast.height-views`, `design.ensure_height_views`,
  prompt `s4_height_svg`):
  - drawn on demand from the character's own drawing of that view (front, three-quarter, side or back);
  - checked like a turnaround angle (`camera_height.view_problems`): about as tall, the same ground line and colours,
    the head smaller from below or bigger from above, within limits;
  - a drawing from that height replaces the tilt.
- **Rigs keep working.**
  - A height drawing of a rigged view (the front, or a side with legs) gets its own rig when `rig_convert` succeeds
    (key `<character>/<view>@<height>`).
  - Without a rig it plays as a drawing.
  - But in a group where that character gestures or reaches, its rigged eye-level drawing plays, tilted. A jointed
    character that loses its arms in the one shot that is about power would read worse than a tilt.
- **Props:** a held prop is inside its holder, so it tilts with it. A free prop tilts with the camera (its own drawings
  from below and above are not drawn).

Why a tilt and not only drawings: a drawing per character, view and height is a Claude call each, and the planner can
ask for any of them. The tilt makes every shot right the moment it is planned, even when a drawing fails or its rule
is off. The drawings then make the shots that need them better.

**Staging follows the height** (`reelgen/staging.py`).
- Every fit, the composition, the depth scale and the close-up aim measure the figure as that camera shows it: the
  tilted box, or the height drawing's own measured box.
- The horizon comes from the height (`camera_height.depth_lines`): the drawn angle's own, else where it will be drawn.
  So decision 0039's depth scale is right on low and high angles. From below, someone a little further back is much
  smaller, because the ground is seen at a grazing angle. From above, size changes little.
- Feet and heads suit the height:
  - the planner is told each height's ground line, and staging moves the group so its front character stands on it,
    everyone keeping their depth behind it (within `staging_depth_tol` it stays);
  - on a low shot the cast stands 1.15× bigger about its feet (towering), on a high shot 0.85× (small);
  - the band fit then keeps every head in the safe band.
- `staging.problems` judges a low or high group the same way when the plan check and the QA restage call it.

**Walks into the distance shrink** (rule `storyboard.walk-depth`).
- On a deep set, at any height, staging writes on each walk its `depth_scale`: the walker's size at the walk's end,
  relative to its first place, taken from the same horizon as the depth scale: (walk y − horizon) / (start y − horizon).
- A walk towards the camera grows by at most 1.6×; nothing goes below 0.4; changes under 1 % are left out.
- Simulated states carry the size, so the head band and the frame checks see it, and continuous shots' entries record
  it.
- The composer wraps such a walker in a `-dz` box, and the kit's `walkTo` tweens its scale with the walk's own ease.
  Because the scale follows the same curve as the walker's height on the screen, it stays true to the ground at every
  frame. A later walk back to the starting depth returns it to its size.

**Rules.** Rulebook v20 adds three rules, each running only while it is published (`scriptgen.rule_on`):
- `storyboard.camera-height` (should): the shot field, a directing paragraph, the Sets step's `heights` (a new section
  `studio_design_plan.camera-heights`) and 14 settings: horizons, ground shifts, grow and shrink, tilt, and the set
  checks;
- `cast.height-views` (must): the drawing rules (a new section `s4_height_svg.drawing`) and 8 check settings;
- `storyboard.walk-depth` (must): a directing line and 2 settings.

The code's defaults equal the published settings (a test checks it). Without the rules, the schema's `camera_height`
is dropped from the plan, no drawing is made and staging, the composer and the kit behave exactly as before: an old
plan composes to the same bytes (a test compares it with the composer before this change).

**The studio.**
- The storyboard preview shows a "Low angle" / "High angle" badge, the set's drawing from that height, and the tilt on
  characters and props (or their drawing from that height).
- The Sets step lists each angle's heights, drawn or suggested, each redrawable with a note.
- The kit page shows each character's drawings from below and above, under "Poses and views".

## Consequences

- Demo (`scripts/height_demo.py --job <copy of a part> --shot <id>`). It ran on a copy of Chalawa part 1, shot p1s5_c:
  Raghav and the chalawa in the clearing, taken at eye level, low and high, then a walk away and back. It writes
  `out/height-demo/height_demo.mp4`, `compare_heights.jpg` (eye, then low and high each as "tilt only" and "drawn")
  and `compare_walk.jpg`.
  - **Sets.** The clearing was drawn from low and from high, each passing on its first attempt (caption band luma 0.07
    and 0.03). From below, the trunks rise and lean in, the lit ground is a thin strip and the horizon is low. From
    above, much more ground shows and the horizon sits near the top. The palette and the red-thread trunk are the same.
  - **Characters.** Raghav and the chalawa were drawn from below and from above, all four on their first attempt.
    `rig_convert` rigged two of them (Raghav from below, the chalawa from above); the other two play as drawings.
  - **The first run exposed two faults:**
    - The set check measured under a key with "/" in it, which the measuring page can't use as a selector. Fixed, and
      the test stub now rejects such keys.
    - Staging left the cast on the eye-level ground line, which on the low angle sits in the far strip under the
      horizon. Raghav was huge but floated above the ground, and the chalawa behind him shrank to the 0.4 floor.
      Staging now moves the group so its front character stands on the height's own ground line (`_height_ground`).
      Afterwards Raghav (1.15×) stands on the lit strip and the chalawa, 0.04 of the frame behind him, is 0.75× his
      size.
  - **The walk.** Raghav walks 0.12 of the frame up the path and shrinks to 0.64×, then walks back towards the camera
    and grows to 1.09×.
  - **The studio.** On a story copy, the storyboard showed the badges, each height's set and its drawings, and the
    tilt on Meera (who has no drawing from below). The Sets and kit pages listed the drawings from below and above,
    each redrawable.
- Tests: `tests/test_camera_height.py` (the height, the fallback, the lines per height, the tilt against Chrome, the
  rulebook numbers), `tests/test_camera_height_staging.py` (groups per height, tilted geometry, grow and shrink, the
  horizon per height, the walk scale), `tests/test_camera_height_design.py` (set and character drawings, their checks,
  rigs), `tests/test_camera_height_compose.py` (byte-identical old plans, set and character drawings, the tilt, rigs
  that gesture, the `-dz` box, the kit's scale tween) and `tests/test_studio_camera_height.py`.
- Known limits:
  - The tilt is one transform per figure about its feet, the same for every figure. True perspective would tilt each
    figure towards its own vanishing point.
  - The drag layer (decision 0040) samples a pivot without the tilt's static transform and the walk's scale, so a
    floppy part's swing ignores them. The difference is small.
  - A free prop has no drawings from below or above; it tilts.
  - Staging measures a rigged character that gestures on its height drawing's box while the page shows its tilted
    eye-level rig. The two differ by a few percent.
  - A height drawing's horizon is the one it declares; nothing measures the painted picture.
  - A side rig's planted feet slide a little while a walk scales.
