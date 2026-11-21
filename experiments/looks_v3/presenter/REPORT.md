# Presenter experiment: a new character from traced parts (20 Nov 2026)

**Verdict:** by eye, yes: the new character sits in the artist's construction and the old loop's does not
(`lineup.png`). Jev only half agrees. Run from the repo root: `s1_clean`, `s2_trace`, `s3_boxes`, `s3_parts`,
`s4_tidy`, `s5_new`, `s7_lineup` (70 s).

## Steps (my time, machine time)

1. **Clean** (7 min, 41 s). The three screenshots are three animation frames: head, eyes and mouth move, the icons
   do not. Mask = white in all three. Head spots copied from the other frames after aligning them; the body
   flexes, so body and paper are copied along the 6 px dot grid. Brim tip, earring and shoulder dots are rough.
2. **Trace** (7 min, 8 s). Double size, colour precision 7, layer difference 8: 1,861 paths, 945 KB. Precision 6
   merged beard into skin.
3. **Parts** (4 min, 3 s). One Jev request, 21 boxes, plus about 20 colour and position rules. Grouped a
   cutout trace: stacked shapes nest by colour, not by part. The collar is only lines.
4. **Tidy** (14 min, 17 s). 1,861 → 52 paths, 945 → 205 KB; pixel difference 0.028 (raw trace 0.023). Part =
   silhouette + tone shapes re-traced from masks; jacket and neck get a fitted gradient; dots become one pattern;
   eyes and mouth re-traced at x6.
5. **New character, animatable** (8 min, 2 s). 40 paths, 7,238 points, none written fresh. Tilt ±6° leaves no gap;
   blink and three mouths in `acting_sheet.png`.
6. **Line-up and Jev** (3 min, 5 s). 13 requests.

## What tracing kept and lost

Kept: silhouette, proportions, head angle, where the planes sit, colours. Lost: soft gradients (bands), anything
under 50 px, edge smoothness (the source is 570 px wide), halftone dots, and everything hidden: skin under glasses,
beard and cap is flat base colour. This presenter has **no white sticker edge** (pixels, and Jev 0.09): none added.

## Whose geometry

Every outline is the artist's path after selection, copying, scale / rotate / shift, one jaw warp and one dome warp
(about 40 numbers). Mine: those numbers, all colours, what was deleted, the shadow band (the silhouette shifted).

## Where my habits still show

- A beanie and a moustache: the same stock ideas as the old loop.
- The face is flatter than the original, whose beard carried the modelling. The beard's outline stays as a faint
  5 % plane; drop it if it reads as him.
- Enlarged, rounded eyes drift toward a generic cartoon eye. The open mouth is stretched lips, not the artist's
  (frame 2 has the real one, unused).
- One reference gives one hat and no hair.

## Jev

"Which is drawn more like the original, ignoring who it is?" Probability for ours, shown first / second: whole
figure **0.66 / 0.56**, head only **0.48 / 0.43**. Control, tidied trace against old loop: 0.95 / 0.98. With the
traced glasses and beard put back on ours (a diagnostic, not a deliverable): **0.86 / 0.86**. "Same illustrator?":
ours 0.80, old 0.60, original 0.96. Jev rewards what is depicted: the old result kept glasses, beard and skin tone.

## To automate for the studio

1. Part masks instead of boxes plus hand rules.
2. Layer completion under glasses, hair and hats.
3. The x6 pass for eyes and mouth; mouths from several frames.
4. An edit recipe (pick, delete, move, warp, recolour) Claude writes and code runs, with the tilt check.
5. A parts library per look: several hats, hair, facial hair.
6. A judge that matches content first, or the creator's eye.
