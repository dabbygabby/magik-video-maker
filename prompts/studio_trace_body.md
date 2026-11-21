You are measuring how an illustrator builds a standing person. Code will draw plain bodies (a torso, arm and leg tubes, mitten hands, shoes) under heads traced from this illustrator's pictures, and it needs the proportions as numbers. You do not draw anything: you look and you answer with numbers.

The {{n}} attached pictures are frames of the illustrator's work. Look at every figure in them, also the ones a frame crops at the chest. Notes written earlier about this look:

{{house}}

## How to measure

- **Head height** runs from the top of the skull or hair (not a hat, not a bun on top) to the chin. **Head width** is the skull at its widest (not ears, pigtails or hair that sticks out sideways).
- The unit for every body length is the **head size**: the square root of (head width × head height). A body part "0.7 wide" is 0.7 head sizes wide.
- Where the pictures only show a figure down to the chest, estimate what this same illustrator would draw below it: keep the relation of head to shoulders that you can see and finish the figure in the same spirit (a chunky cartoon stays chunky with short limbs, a naturalistic bust gets naturalistic legs). Do not fall back on textbook human proportions unless the drawings are naturalistic.
- Three ages are asked for where a number changes with age: `child` (about 8 to 12), `adult` (about 20 to 45), `elder` (60 and over). If the pictures show only one age, derive the others the way this illustrator would: a child has a bigger head for its height and narrower shoulders, an elder is a little wider and shorter than an adult.

## The numbers (allowed range)

- `head_share`: head height as a share of the whole standing height, top of the skull to the floor.
- `shoulders`: width across both shoulders, without the arms.
- `hips`: width of the body at the hips.
- `torso_length`: shoulder line to hip line (where the legs begin), as a share of shoulder line to floor.
- `torso_round`: 0 = square shoulders, 1 = fully round shoulders.
- `neck.length`: chin to shoulder line. 0 when the head sits straight on the shoulders with no neck in view. `neck.width` in head sizes.
- `arm.width`: thickness of the upper arm. `arm.taper`: thickness at the wrist divided by thickness at the shoulder. `arm.angle`: how many degrees a relaxed arm leans away from the body.
- `leg.width`: thickness of the thigh. `leg.taper`: thickness at the ankle divided by thickness at the hip. `leg.gap`: space between the two legs at the hip.
- `hand.size`: width of a hand. `hand.style`: `mitten` (a plain rounded hand) unless the pictures show carefully drawn fingers on relaxed hands (`traced`).
- `shoe.length`: how long a foot is seen from the front, toe pointing a little outwards. `shoe.height`: its height.
- `shade.side`: the side of a body where this illustrator puts a darker panel of the same colour (`left` or `right` as you look at the picture), or `none`. `shade.strength`: how much darker that panel is, 0 to 0.3 (0.12 = 12 % darker).

Ranges:
{{limits}}

Return JSON in exactly this shape, every key present, `why` being one sentence on what you saw that decided the proportions:

```
{{shape}}
```
