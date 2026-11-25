Look at this drawing of a prop from a 2D flat-vector story reel: **{{prop_id}}** ({{description}}).

Say which side of the object the drawing shows, so the reel can tell when a camera elsewhere in the room would see another side of it:

- `drawn_from`: `front` (its front faces us: a car's bonnet and headlights, a phone's or a TV's screen, a cup's handle-less side), `three_quarter` (turned about 45 degrees: the front and one side both show), `side` (in profile), `back` (we see the side opposite its front), or `top` (seen from above, or a flat thing like a sheet of paper or a card lying face up).
- `drawn_facing`: for `three_quarter` and `side`, the way its front points: `right` or `left` on the picture. Otherwise `none`.
- `same_all_round`: true when the object looks the same from every side (a plain glass, a bottle, a ball, a round pot, a stick), so it never needs another drawing. False when another side looks different (a car, a phone, a laptop, a chair, a bag with a flap, a mug with a handle).
- `why`: one short sentence.

Return JSON only.
