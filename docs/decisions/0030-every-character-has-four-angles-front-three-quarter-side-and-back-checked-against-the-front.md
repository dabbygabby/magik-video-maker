## Context

A character had one front drawing and, when the kit plan asked for it, a three-quarter view. "Facing left" mirrored
the front, so a character walking across the frame slid sideways while facing the camera. The creator wants shots from
the side and at 45°, real walks, and the same character in every angle. This is phase 1 of 6: the angles themselves.
Phase 2 makes each shot's camera angle pick the drawing. Phase 3 rigs the side view and replaces the sideways slide
with a walk cycle.

## Decision

**Every character has four angles:** front, three-quarter (about 45°), side (90°, a profile) and back (180°). The
turned views face the viewer's right, and the kit mirrors them for the other side. All four keep the cast contract's
groups, so blinks, mouths, arms and legs animate as before. Parts a turn hides may be empty groups: the far eye in a
profile, the whole face from behind (`views.SPECS[...]["empty"]`, `validate_svg(empty_ok=...)`).

**Claude draws each angle from the front drawing, and code checks it** (`reelgen/views.py`, `design.ensure_views(...,
views=...)`, one prompt `s4_view_svg.md` with per-view rules). A drawing is kept only when it matches the front:
- height within 10%;
- the same ground line, within 15 units;
- head height within 22%;
- a width that fits the turn (a profile 35-100% of the front's width, a back 75-125%);
- at least 70% of its colour uses being the front's colours.

When a check fails, the reason goes back to Claude for another attempt.

**The Cast step draws them.**
- After the fronts, every drawn character gets the angles it lacks.
- A new front (a redraw or another candidate) makes its old angles stale, and they are drawn again from it.
- One angle can be redrawn with a note (`item {kind: view, id, view}`).
- An older story can draw its missing angles (`view: all`).
- Library characters bring the angles they were harvested with.
- The Cast step shows a turnaround strip per character, with a redraw button on each angle.

**The kit can show any angle** (`composer.pose_asset` takes any drawn view), and the animation test ends with a
turnaround. The storyboard still chooses only front or three-quarter until phase 2's camera-angle system.

## Consequences

- Three more drawing calls per character in the Cast step. In parallel, Raghav's three angles took 2.5 minutes, each
  passing on the first attempt.
- Shots can't use the side and back views yet (phase 2), and walks still slide sideways (phase 3).
