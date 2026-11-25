## Context

Phases 1-3 (0030-0033) gave characters four angles, let each set angle's camera pick a character's drawing, and turned walkers to their side. Props still had one drawing, shown the same from every camera: a taxi drawn in profile stayed in profile when the camera moved round to its front, and a phone held by someone turned to three-quarter faced the viewer flat. The creator asked for prop angles "when a shot needs one", not for every prop up front. A prop's drawing can show any side: Uttarakhand's taxi was drawn in profile, facing right; its phone torch from the front.

## Decision

**A prop knows which side its drawing shows.** The bible's prop entry has `drawn_from` (front, three_quarter, side, back, top), `drawn_facing` (right / left for a turned drawing) and `same_all_round` (a glass, a bottle, a ball). A prop is looked at once, with a small vision call (`design.classify_props`, prompt `s4_prop_side`), the first time a storyboard could turn it. A prop seen from above, or round, never gets another drawing.

**A prop faces somewhere in the place, like a character** (`reelgen/prop_angles.py`):
- A free-standing prop is seen at (its heading − the shot's camera). By default its heading is the way its drawing shows it to the front camera. The storyboard may give one (`heading`, rulebook v13 `storyboard.prop-headings`), and the planner is told how each prop is drawn and which heading keeps it so.
- A held prop turns with its holder: (the side it's drawn from + how far the holder's drawing is turned), in the holder's own frame. The holder's mirroring then mirrors it too.

The angle picks the view and the mirroring, as for characters. The prop's own drawing covers its own view, mirrored for the other facing.

**A missing side is drawn when a storyboard needs it.** After the plan is checked (`run_series`), `prop_angles.ensure`:
- looks at the props a shot could turn;
- draws the views the shots show that aren't drawn yet, into the story's kit so every part shares them (`design.ensure_prop_views`, prompt `s4_prop_view_svg`: drawn from the prop's own drawing);
- copies them into the part.

A side is kept only when it is the same object:
- the same canvas, resting on the same ground (within 3 % of the canvas height);
- as tall within 22 %;
- at least 70 % of its colours the prop's own;
- the same named groups and anchors (grip, beam, flame) placed for that side.

It never fails a storyboard: a side that couldn't be drawn shows the prop's own drawing, as before. The plan records `prop_angles` (looked at, drawn, failed).

**The picture uses it:**
- The composer picks each free prop's drawing and mirror from its placement (`view`, `facing`), and each held prop's per holder drawing. A rig's held prop and a drawn arm's held prop both turn.
- The storyboard preview shows the same side.
- The kit page lists each drawn side as its own card ("Taxi · From the front"), redrawable with a note.
- Redrawing a prop itself drops its sides (they were of the old drawing).

While here, the storyboard preview learned to show the side and back views of characters (it knew only the three-quarter).

## Consequences

- Tested on a copy of Uttarakhand part 3:
  - Both props were looked at correctly in about a minute (the torch drawn from the front, the taxi from the side facing right).
  - Two sides were drawn, each passing its checks on the first attempt: the taxi head-on (when a shot sends it towards the camera) and the phone torch in three-quarter (Aashi and Aaru hold it in three-quarter view).
  - Composed frames show the head-on taxi, the profile taxi in the next shot, and Aashi's three-quarter torch with its beam.
- Older plans keep working: a placement without a `view` uses the prop's own drawing and its old mirroring.
- A side costs one Claude drawing the first time (about 30-60 s, in parallel); after that every part reuses it.
- Props drawn from above (cards, papers) and round props never turn. Props inside a set's background art turn with the set angle's own drawing, as before.
- Next: the camera playbook from reference reels (phase 5) and sound (phase 6).
