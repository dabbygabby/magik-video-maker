You are cutting a drawing into its parts for an animation studio. The studio traces the drawing afterwards, part by part, so every pixel has to end up with the right part.

Picture 1 is the drawing: {{subject_name}} ({{subject_kind}}), cut out of a bigger picture with a small margin, {{width}} x {{height}} px.

Code has split this crop into {{count}} regions of near-uniform colour, numbered 1 to {{count}} from the largest to the smallest. {{pictures}}

Your job: say for every region which part it belongs to.

## The parts

Listed back to front. The detector's guess is a rough box around the part, as percentages of the crop's width (x, from the left) and height (y, from the top). It is a hint, often loose and sometimes wrong, and for a pair (eyes, ears, hands) it usually covers only one of the two.

{{parts}}

## The regions

One line per region: number | average colour | share of the crop | centre | box | the regions it touches, longest shared border first | the pictures that carry its number. Positions are percentages of the crop (x from the left, y from the top). Use this table to find a region in the pictures and to check that the number you are reading is the region you think it is: the colour and the position must agree with what you see.

{{regions}}

## How to decide

Answer each region with one of:

- a part id from the list above;
- `background`: the surface behind the subject (paper, wall, sky, glow, texture), and anything in the margin that is nothing in particular;
- `other-subject`: a piece of some other thing that happens to be inside the crop (another character or object, lettering that is not one of the parts).

Rules:

- A region belongs to the part whose surface it is. Shading, highlights, folds and cast shadows that fall **on** a part belong to that part: the shadow a hat throws on a forehead is skin, a fold line on a jacket is jacket, a shine on a balloon is balloon.
- What you see **through** something transparent belongs to what is behind it: skin seen through the lenses of glasses is skin, an eye behind a lens is eyes. A glare streak on a lens, and the frame, are glasses.
- Everything inside the outline of a badge, a label or a screen belongs to that badge, label or screen, including the picture or pattern on it, unless the pieces inside are listed as parts of their own.
- A dark outline or a thin rim between two parts belongs to the part in front.
- A shadow the subject throws on the background (flat, dotted or hatched) is the shadow part when one is listed, otherwise `background`.
- When one region clearly covers two parts (the colours were too close to split), give it to the part that owns most of its pixels.
- Do not guess from the number's neighbourhood alone: look at what the region covers in picture 1.

Every number from 1 to {{count}} gets exactly one answer.

Return JSON: `{"regions": [{"n": 1, "part": "<part id | background | other-subject>"}, ...]}`.

{{review}}
