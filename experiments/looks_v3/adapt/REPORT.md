# Adapt experiment: new cast characters from traced parts (20 Nov 2026)

`reelgen/looktrace/adapt.py`: Claude writes an edit recipe, code runs it on the traced parts. Rebuild from the kept
recipes and Jev answers: `.venv/bin/python experiments/looks_v3/adapt/run.py` (50 s, no network calls).
Per brief: `<look>/<brief>/lineup.png`, `acting_sheet.png`, four `.svg`, `recipes.json`, `result.json`.

**Verdict: a look can only cast the kinds of people it has drawn.** With a donor of the right kind the result
passes; without one it is the donor in a costume.

## Would it pass as the artist's own?

| Look / brief | Passes | Does not | Why |
|---|---|---|---|
| paper_editorial / uncle | a, b, d | c | His face, shading and halftone shadow carry over; grey dome of hair, moustache cut from the beard. c has no dots (its donor's shadow was traced flat). |
| paper_editorial / woman | none | a-d | The only donor is one bearded man in a cap. Shaved and repainted he is still that man: jaw, nose, neck. "Hair" is his cap in black, the braid a strip of beard. |
| paper_editorial / boy | none | a-d | Same: an adult face on a narrower body reads as a young man in a cap, not a ten-year-old. d also leaves the head cut and a piece floating. |
| in_a_nutshell / boy | a, b | c, d | The girl is the right kind of donor: her head, eyes and bob in black, red shirt. On the wizard, taking the beard away leaves a long blank chin. |
| in_a_nutshell / woman | a, d (as a girl) | b, c | Drawn like the artist's girl, but a child's proportions, not 25. The braid is a pigtail hung lower. The closed mouth is her open mouth squashed. |
| in_a_nutshell / uncle | b, d (nearly) | a, c | An old man built on the girl works better than the wizard without his hat, who Jev still takes for the wizard (same person 0.51 and 0.39). The moustache is a rough patch. |

Jev "same artist": 0.44 to 0.81. It ranks the passes above the fails inside a brief, but it scored the
paper woman 0.71: it does not read "wrong person for the brief". The creator's eye decides.

## What holds mechanically

- All 24 candidates pass `svgkit.validate_svg`: 24 to 37 KB (limit 40), 43 to 58 paths. Traced outlines are smoothed
  and refitted (2,400 to 4,300 points from about 20,000); they look cleaner than the raw trace.
- Blink, brows and the three mouths work on every candidate; head tilt on 22 of 24 (two open a 0.2 % gap at the
  neck). The paper look has three frames of one man,
  so all three mouths are traced; elsewhere two of three are a squash or stretch of the one drawn.
- Checks that caught real faults and sent the recipe back: a gap opening on head tilt, a floating part, eyes hidden
  behind borrowed hair, a head left cut under a dropped hat, hair or clothes still the donor's own.

## What does not

- **Arms.** No donor in either look has a hanging arm. Busts get the shoulder cut from the torso (a flap when raised
  70 degrees); the girl's sleeves are scraps behind her bib; the wizard's are part of his robe, so only his hands turn.
  No candidate has an arm raise worth showing. Legs: none.
- **Heads under hats.** Every donor's skull stops at its hat or hair. The recipe must keep the head covered, which is
  why every paper candidate wears a dome.
- **Bare skin under a beard** is flat: it was never drawn.
- **Donor flaws travel.** The caption burnt into the girl's bib is on every character built from her. The clown,
  chicken and creature are too holed to use; Claude is told so and left them alone.
- The studio's Cast check wants a figure 70 % of the canvas tall with two legs; a bust is 40 to 55 %.

## Cost

28 Claude calls (Opus, about $5.75 at list price, 40 to 100 s per brief), about 90 Jev requests. Three rounds: the
first exposed cut heads, a clown's mouth on a plain face and broken donors as base; the prompt and checks were
tightened; the third placed borrowed head parts from between the eyes instead of from the skin's box.

## Next

1. Trace more people per look (a woman, a child, a standing figure with arms down): the largest gain by far.
2. `complete.py`: skulls under hats, skin under beards, bodies behind props.
3. A parts library per look across videos, so hair, hats and hands come from many drawings.
4. Arms from the hose rig (sleeve colour and width measured from the donor, the donor's hand on the end).
