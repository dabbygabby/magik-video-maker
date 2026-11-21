# Kit experiment: new characters from clean shapes only (21 Nov 2026)

`reelgen/looktrace/kit.py` measures how the artist builds a head on the clean redraw of their own character, and
builds new characters from those numbers: every shape is a circle, a rounded rectangle, a pill or a few-point curve.
No traced path anywhere. Rebuild from the kept recipes: `.venv/bin/python experiments/looks_v3/kit/run.py` (40 s).
Look at `overview.png` first, then `reconstruction.png` and `<brief>/lineup.png`.

**Verdict: the maker rebuilds the artist's own girl (every required part overlaps 0.98 or better), all 9 new
candidates pass every check and rig, and 6 of them would pass as the artist's own.** Head and body are now one
shape language. The weak spot is no longer the drawing but the kit's size: one measurable face, no full-length figure.

## a. The artist's girl, rebuilt from her own numbers

| part | head | eyes | brows | cheeks | mouth | hair | nose | pigtails |
|---|---|---|---|---|---|---|---|---|
| overlap | 0.980 | 0.989 | 0.991 | 0.987 | 0.984 | 0.981 | 0.990 | 0.905 |

Wanted: 0.95 for the first six. What the measuring found: the hair is a true circle (2 px off over 1,100), the jaw a
half circle centred just above the eye line, the fringe one big arc with a wedge cut out, the ears circles, the mouth a circle with a
band of teeth and a tongue. Pigtails stay at 0.905: the artist's own two are not mirror images (they overlap each other 0.84), the maker's are one leaning oval, mirrored.

## b. Three briefs, three candidates each

All 9 pass `svgkit.validate_svg`, the Cast geometry check and `rig_convert.convert` with arms and legs. Files are
8 to 10 KB; rest difference 0.10 to 0.35 % (limit 1.2); no gesture covers the face.

| Candidate | Would it pass as the artist's own? |
|---|---|
| boy a (parted short hair, T-shirt, shorts) | yes |
| boy b (cap) | yes |
| boy c (glasses, hair swept back) | no: the swept-back hair reads as a band round a bare head |
| woman a (braid, bindi, kurta, red neck band) | yes |
| woman b (same with glasses, V neck) | yes |
| woman c (hair swept back into the braid) | no: same hairstyle fault |
| uncle a (bare crown, side hair, moustache, waistcoat) | yes |
| uncle b (hair combed back, glasses) | nearly: the hair is a thin ring |
| uncle c (cap, moustache, tan waistcoat) | yes |

## Where a code-made choice shows

- **Every face is the girl's.** She is the only character of this look whose head could be measured (the other four
  fail on "eyes are not two circles": lids, a helmet, a clown, a chicken). So a man of 60 has a child's big round
  eyes and round jaw. Colour, hair and a moustache carry the age; the face does not.
- **Hair beyond hers is invented.** Her dome, fringe and wedge are measured. "Short", "long", the bare crown with
  side hair, the bun and the braid are code built from the same circles and ovals. The swept-back hairline is the
  one that fails.
- **Closed and half-open mouths are constructions.** She only shows an open mouth. Half is the same circle, teeth
  and tongue at a smaller size; closed is a flat pill. The artist may draw them otherwise.
- **Moustache, beard, glasses, cap** are plain bars, a band round the jaw, rings, a half dome. Nothing in the look
  shows the artist's own.
- **The body is a reading, not a measurement.** No screenshot of this look shows anyone full-length. Proportions
  come from `body.json` (one Claude reading, then edited by hand). Limbs are one tone per stretch, because the rig's
  tubes cannot carry a second one; the torso and shoes have the look's darker panel.
- **Hands** are a circle with a thumb at rest and the rig's generic hands in gestures.

## What a look needs in its screenshots for this to work

1. One character per kind of person you want to cast (child, adult, elder), facing the camera, eyes open, face
   uncovered, head at least 400 px wide. Each becomes a face the maker can build on.
2. One figure standing full-length with arms and legs in view, for the body's proportions, hands and shoes.
3. A closed mouth and a half-open one somewhere, so the three mouth states are measured instead of constructed.
4. More than one hairstyle and, if the stories need them, glasses, a beard, a hat: whatever is not shown is code.

## Cost

3 Claude calls (Opus, one per brief, about 20 s each), no Jev. The kit takes 30 s to measure once; a candidate takes
4 s to draw and check.

## Next

1. Add a second eye construction (an oval with a lid) so the wizard can be measured: that gives an adult face.
2. Replace the swept-back hairline with a shape measured on a drawing that shows one.
3. Connect `kit.make_character` to the Cast step in place of the traced-parts path.
