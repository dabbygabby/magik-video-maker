## Context

The creator wants to add design languages by showing reference screenshots, without any image generation model.
Three attempts failed on the same point. A written style description did not capture the look. Having Claude redraw
a screenshot as SVG carried the model's own drawing habits. Tracing the screenshots copied the artist's shapes
faithfully, but characters assembled from traced parts looked wrong: "right in the middle of uncanny valley", in the
creator's words, because the artist's parts "are actual curves while ours are traced" (lumpy circles, a soft blush
turned into a hard patch, borrowed face parts recoloured and moved, a code-drawn body under a traced head).

## Decision

- A screenshot is only measured, never copied. `reelgen/looktrace/fit.py` finds each region's true edge to a fraction
  of a pixel and fits the simplest clean shape (circle, ellipse, rounded rectangle, else a smooth curve with few
  points); `reelgen/looktrace/redraw.py` redraws a traced character that way (`clean.json`). Tracing stays as the
  step that says roughly where things are; nothing traced reaches a drawing.
- A look's rules are measured on those clean characters (`reelgen/looktrace/kit.py`, `trace/kit.json`): how the head,
  eyes, brows, blush, mouth and hair are constructed and in what proportions. The check that the rules are right is
  reconstruction: the maker must rebuild the artist's own character from the kit's numbers (0.98 overlap on the girl).
- New characters come from the kit: the artist's facial layout is kept; colours, hair, facial hair, accessories and
  clothes vary; head and body are built in the same shapes; Claude only chooses parameters (one call per character),
  code draws. Each character is a full standing figure in the cast contract and gets joints from `rig_convert`.
- In the studio: tracing a look also redraws its characters cleanly and builds the kit; a per-look switch ("Build
  story characters from these drawings") makes the Cast step build three versions of each character with
  `kit.make_character` and lets the creator switch between them.
- The traced-parts character code (`adapt.py`, `body.cast_character`) stays in the repository, unused by the studio.

## Consequences

- A look can only build characters when one of its screenshots shows a face that can be measured (facing the camera,
  open round eyes, uncovered). In a nutshell has one (the girl); Paper editorial has none yet.
- With one measurable face, every new character has that face's layout: an old man has the girl's big round eyes.
  More kinds of people in the screenshots mean more faces to build on.
- What the screenshots do not show is constructed by code in the same shapes: hairstyles other than the measured
  one, moustache, glasses, cap, closed and half-open mouths, and the whole body (no full-length figure in this look).
- Sets and props of a traced look are still drawn the old way from the look's written style.
