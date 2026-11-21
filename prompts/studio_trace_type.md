The attached picture is a close crop of lettering from one frame of an illustrator's work: a headline, a caption or a small label. An animation studio will set these words again in a font instead of tracing them, so it needs to know exactly what is written and which fonts could have been used.

Measured from the pixels already (for your information, do not repeat them): fill colour(s) {{fill_colours}}; outline {{outline}}.

Give three things.

## 1. `lines`

The words exactly as they are set, one string per line of lettering, top to bottom.

- Keep the capital and small letters as drawn: a headline in capitals stays in capitals. Keep punctuation, digits and symbols (`//`, `—`, `?`, `'`).
- Read only this block of lettering. Ignore other lettering that only pokes into the crop from above or below, and anything that is a drawing rather than a letter.
- If a letter is cut off or smeared, write the letter it most likely is. Do not correct spelling and do not finish a sentence.

## 2. `styles` and `runs`

A style is one look of the letters: one typeface at one weight and slant in one colour. Most blocks have one style. A block has two when a word is set differently (another colour, an italic or serif accent word, a number in an accent colour).

- `styles`: each with `look` (a few words: "heavy geometric sans, white", "italic high-contrast serif, orange") and `fonts` (see 3).
- `runs`: the text cut into pieces in reading order, each `{"text", "style"}` with `style` an index into `styles`. A run never crosses a line. One style for the whole block means one run per line. Joined in order, the runs must spell exactly the text of `lines`.

## 3. `fonts` for each style

Up to {{max_fonts}} candidate families from **Google Fonts** that could be this typeface, the most likely first. Each is `{"family", "weight", "italic"}`: the family's exact Google Fonts name (`Poppins`, `Baloo 2`, `JetBrains Mono`, `Instrument Serif`), a weight from 100 to 900 in steps of 100 that the family really has, and whether it is the italic.

- Every candidate will be set in these words and compared with the picture letter by letter, so make them real alternatives: different families that share the picture's construction (the shape of `a`, `g`, `e`, `t`, `y`, `R`, how round the bowls are, how the strokes end, the width of the letters). Do not list five weights of one family; at most two entries may share a family.
- Judge the weight from the strokes in the picture.
- Set `italic` true only when the letters are a true italic or clearly slanted and the family has an italic.
- If the lettering is a display face that Google Fonts does not have, give the closest families anyway.

Return JSON: `{"lines": [...], "styles": [{"look", "fonts": [{"family", "weight", "italic"}]}], "runs": [{"text", "style"}]}`.
