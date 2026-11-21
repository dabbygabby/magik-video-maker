# Completing a traced subject where something stood in front of it (20 Nov 2026)

**Verdict:** the holes are gone on all five subjects, and two of the five should still not be kept. The gas tank is
good. The clown and the chicken are usable with visible guesses. The creature and the phone are flagged "pick another
screenshot", and that is the right answer for them. Look at `before_after_all.png` first.

Module: `reelgen/looktrace/complete.py`. Run from the repo root: `overlaps.py` (4 Claude calls, cached), then `run.py`
(no calls, 85 s). Every subject's files are in `<look>/<subject>/`; `before_after.png` there is crop | traced before |
completed | what was hidden.

## How it works

1. **Who is in front** (`find_overlaps`, one Claude call per screenshot, 5 to 13 s): for every pair of subjects whose
   boxes meet, which one is in front, whether it is see-through, who holds whom, and which parts of the one behind
   are in front anyway (the glove around the tank). 10 pairs were asked over the four screenshots: the 8 overlaps it
   reported are right, and so are the 2 pairs it called side by side.
2. **What is hidden** (`hidden_parts`, no model): the pixels of the thing in front come from its own label map. One of
   them is inside this subject's outline when a straight line through it reaches the subject on both sides without
   crossing free background, tried in twelve directions. Pixels both subjects claim under something see-through keep
   this subject's own label.
3. **The completed model** (`complete_subject`): `tidy.build_model` runs again with the hidden pixels as `extend`, so
   each part's base shape, flat or gradient, carries on under what was in front. Shapes are then cut at the hidden
   area and the hidden pieces carry `"guessed": true`. No colour is read under the thing in front; no model draws.

## Numbers

| subject | hidden | of it covered / seen through | outline drawn, before → after | guessed shapes | flag | s |
|---|---|---|---|---|---|---|
| r5-gas-tank | 12% | 12% / 0% | 88% → 100% | 1 of 15 | none | 2 |
| r5-clown | 28% | 28% / 0% | 72% → 100% | 6 of 50 | none | 15 |
| r4-chicken | 21% | 21% / 0% | 79% → 100% | 5 of 41 | none | 22 |
| r1-creature | 41% | 5% / 36% | 59% → 100% | 5 of 23 | too hidden: only 59% seen in the clear | 8 |
| r3-phone | 20% | 20% / 0% | 80% → 100% | 3 of 24 | cut off: 37% of its outline is a straight guess | 16 |

"Outline drawn" is the share of the completed outline that has a shape on it. Nothing was left open (hidden and
transparent) on these five: every hidden pixel had a part that could carry on.

**The pixel difference to the screenshot cannot show the gain.** Where the two can be compared (everything except
the thing in front) it is unchanged: clown 0.087 → 0.090, tank 0.154 → 0.153, creature 0.066 → 0.066, chicken 0.233 →
0.234, phone 0.038 → 0.037. Over the whole crop it moves either way (clown 0.129 → 0.133, tank 0.162 → 0.182, creature
0.161 → 0.206, chicken 0.272 → 0.261, phone 0.242 → 0.194), because the screenshot shows a balloon where the drawing now
shows a coat. The studio's `diff` should leave out `front.png`.

## Subject by subject

- **Gas tank: good.** The side carries on under the glove. The restored edge wobbles by a few pixels and the dark
  band around the tank does not continue across the filled area (flat base only).
- **Clown: usable, 28% of it is a guess.** The coat carries on under the balloon and the tank, the far arm is joined
  to the body, the stray sliver is gone. What is invented: the upper edge of the filled area is one straight line
  from the collar to the far arm's tip, which gives him a heavy shoulder; whether a hidden pixel is coat or arm is
  decided by the nearest chord and means little; the coat's hem behind the tank's lower right was not found. Face,
  hat and gloves are untouched. It sits just under the 30% limit.
- **Chicken: usable, with marks.** The headline's letters are filled with the body's base colour, so the belly's
  lighter shapes are interrupted in letter-shaped blocks. Pieces of the green subtitle that `label_parts` had taken
  for chicken ("ISSI", "FECT") stay as brown marks: that is a labelling mistake upstream. Removing lettering before
  tracing (`text.py`) is the real fix for this case; completion only hides the damage.
- **Creature: flagged, pick another screenshot.** Better than before: the legs are body-black instead of
  cloud-purple and the holes are closed. But the right leg ends at the knee, both feet and the right hand are behind
  solid clouds and are gone, and the right arm is a guess.
- **Phone: flagged, pick another screenshot.** A whole corner is behind the video inset. The chords draw a diagonal
  across it, with the frame's colour along the diagonal. That is wrong, and `chord` (37%) says so. Screenshot 1 has
  the same phone whole.

## What it cannot do

- **A lost corner or a lost end.** Chords never grow a subject past its convex outline, and edges are not
  extrapolated. A corner behind something becomes a diagonal (flag `cut off`, from `chord`); a limb that ends in
  something solid stays ended.
- **Tones and detail under something wide.** Only the base shape carries on. A hidden hand, eye or pattern is never
  invented, and thin parts and facial features never grow.
- **It trusts the label maps.** The hidden mask is built from the other subjects' maps and from this subject's
  `other-subject` answers. A wrong label there is a wrong hole here (the subtitle letters on the chicken).
- **See-through** needs both: Claude calling the pair see-through, and both subjects claiming the pixels. A
  see-through thing that `label_parts` gave entirely to one subject is treated as solid.
- **The flags are set on these five subjects** (`TOO_HIDDEN` 35%, `TOO_COVERED` 30%, `TOO_OPEN` 8%, `TOO_CUT` 6%,
  `TOO_CHORD` 25%). The clown passes at 28% covered; `TOO_OPEN` and `TOO_CUT` never fired on real data.

## Cost

8 Claude calls in all (4 screenshots, asked twice because the prompt gained `see_through`); no Jev request.
`complete_subject` takes 2 to 22 s: tidy's build is most of it, and the subject's `other-subject` pixels are rebuilt
once (3 to 8 s) for folders written before `label_parts` saved `other.png`.
