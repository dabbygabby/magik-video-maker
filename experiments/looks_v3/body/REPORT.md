# Body experiment: full standing, rigged figures from traced heads (20 Nov 2026)

`reelgen/looktrace/body.py`: the head a recipe built stays the artist's traced shapes; torso, arms, legs, hands and
shoes are flat shapes drawn by code from numbers. Rebuild from the kept answers:
`.venv/bin/python experiments/looks_v3/body/run.py` (80 s, no Claude or Jev calls).
Look at `overview.png` first. Per brief: `<look>/<brief>/rows.png`, `<id>.svg`, `<id>_hose.json`, `<id>_rig_sheet.png`.

**Verdict: all 12 figures pass every check and rig; about 5 of them would pass as the artist's own, all in In a
nutshell.** The bodies gesture like the library cast. They look drawn by code wherever the artist would have added
a second tone, a fold or a pattern.

## Would it pass as the artist's own?

| Figure | Verdict | Why |
|---|---|---|
| nutshell boy a, b (girl's head) | passes | A child's proportions, T-shirt and shorts in the bust's colours, her bib kept on the chest. |
| nutshell boy d (wizard's head) | no | The fault is the bust: a long adult face without its beard. The body is fine. |
| nutshell woman a, b (girl's head) | passes at reel size | Reads as a grown woman now (head 30 % of the height). The kurta is one plain mustard column: this is where code shows most. b's braid helps. |
| nutshell woman c (wizard's head) | no | The bust again. |
| nutshell uncle a (girl's head) | nearly | Waistcoat over cream sleeves, cream bib and trousers match the bust. The face is still the girl's under grey hair. |
| nutshell uncle b, c (wizard's head) | b passes, c nearly | An old man with the wizard's collar on a wide body. The head is small for this look. |
| paper uncle a, b, c | no | A softly shaded portrait head on flat tubes is two different drawings. The look's dotted cast shadow is gone too. |

Jev "same artist" against the original: 0.47 to 0.75 in In a nutshell (the busts scored 0.6 to 0.86), 0.28 to 0.35
in Paper editorial. "Same head as the bust": 0.85 to 0.92 everywhere, so the head survives the move.

## What holds

- Every figure passes `svgkit.validate_svg`, the Cast step's geometry check (850 units tall, hips and palms in
  place) and `rig_convert.convert` with arms and legs: rest difference 0.07 to 0.33 % (limit 1.2), 13 to 24 KB.
- Every pose of the kit's library solves; no hand ends more than 3 units from its target; no arm covers the eyes
  or mouth in any gesture; blink, brows and the three mouths are the bust's own.
- Proportions follow age: head 37 % of the height at 10, 30 % at 25, 32 % at 60 (In a nutshell).
- Outfits follow the brief and the bust: red T-shirt and shorts, mustard kurta over leggings, brown waistcoat over
  cream sleeves.

## Where the code-drawn body shows

- **Flat limbs.** A hose is one colour per stretch, so arms and legs lack the darker panel this look puts on
  everything. The torso has one.
- **The torso is a rounded box.** No folds, no pattern (the wizard's stars), a straight hem.
- **Hands.** Mittens at rest, the rig's generic hands in gestures. The look's only whole traced hand is a fist that
  held a ball; hung on an arm it reads as a lump, so it is switched off (`hand.style` in the spec).
- **Shoulders narrowed.** The look's adults would be 360 to 430 units wide; they are drawn 304 to 325, or one
  hand cannot reach the other in the "count" gesture.
- **Hands made smaller.** The look's hands would be 68 to 83 units wide; they are drawn 58, because the rig's made
  hands stop at about 50.
- **Kept collars are shrunk** to 77 to 87 % to fit the new shoulders.
- **The numbers are one reading.** Claude measured adult heads at 30 % of the height; the look's own notes say
  40 to 45 %. Edit `library/looks/<look>/trace/body.json` and rerun.

## Cost

7 Claude calls (Opus): 2 body specs, 4 outfits, 1 set of recipes for the re-traced paper look. About 70 Jev
requests. A figure takes 4 s to draw and check once the answers are in.

## Next

1. Paper editorial: give the torso the look's own shading (a gradient fill, the dotted shadow drawn by the kit from
   the live outline), or keep that look to busts.
2. Limbs with a second tone need the rig to carry one; see the hand-over note for the three small rig changes.
3. A relaxed traced hand and a traced shoe per look would replace the two most generic pieces.
