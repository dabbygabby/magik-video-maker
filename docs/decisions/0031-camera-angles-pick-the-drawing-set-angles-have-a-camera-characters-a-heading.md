## Context

Phase 1 (decision 0030) gave every character four drawings: front, three-quarter, side and back. A shot still had to
name a character's drawing and mirroring itself, and nothing tied that to where the camera stood. A reverse angle
could show someone face-on, and a conversation shot from the side could show two front views.

## Decision

**Every set angle knows where its camera stands round the place** (`reelgen/camera_angles.py`):
- `front` (0°), `three_quarter` (45° from the place's right), `side` (90°), `reverse` (180°), `three_quarter_left`
  and `side_left`.
- The Sets step's planner gives each angle a `camera` (`PLAN_SCHEMA`, `studio_design_plan.md`) and is told to make the
  second angle of a place where people talk or walk a 45° or side camera. The bible keeps it on the angle.
- Older angles are read from their names: "reverse", "side", "45" / "three_quarter", "left".

**The storyboard says where each character faces in the place, not which drawing to use.** A character, and a
`turn`, take a `heading` seen from the place's front camera: `camera`, `camera_right`, `right`, `away_right`, `away`,
`away_left`, `left`, `camera_left` (`PLAN_SCHEMA_V2`; the rulebook's `storyboard.camera-angles`, v12). The planner sees
each angle's camera in its list of sets.

**Code turns heading and camera into the drawing** (`camera_angles.apply`, in `prepare_series_shots` after disguises,
before staging):
- `relative = heading - camera`;
- under 22.5° gives the front, under 67.5° the three-quarter, under 112.5° the side, anything more the back;
- a positive angle faces the viewer's right, a negative one the left (mirrored).

So one blocking reads right from every camera: two people facing each other are profiles from the side and backs from
the reverse. A character without the drawing a shot needs gets the nearest one it has (back, then side, then
three-quarter, then front). A seated or kneeling character keeps its pose drawing. A shot without headings keeps the
planner's own view and facing. Gestures play only when the character faces the shot's camera; the rule says so.

## Consequences

- A re-plan of a copy of Chalawa used headings on its own: Meera "away" as she walks ahead, Raghav "away" for the
  over-the-shoulder shots (his back view), and "camera_right" for walks (three-quarter). Assembled and snapshotted, the
  frames read right.
- Known limits:
  - Walks still slide sideways (phase 3).
  - A prop held by a back-view character still draws in front of the body.
  - Older stories get side and back only once their Cast step draws them.
