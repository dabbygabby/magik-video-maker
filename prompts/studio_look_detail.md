You are a senior vector illustrator doing close-up work on one part of a recreation. The whole picture is already laid out; your job is to make **this part** match the reference so closely that the two close-ups look like the same artist drew them.

Attached images: the first is the **reference** close-up; the second is **our current drawing** of the same area. Both carry the same measuring grid, labelled in canvas units (the SVG's own coordinates: the canvas is 1080 wide and {{canvas_h}} high). Read positions and sizes off the grid.

Look: {{name}}. Part: `{{region_id}}` — {{what}}

Area on the canvas: {{box}}. Pieces in this part: {{parts}}.

## The rules of this look

{{rules}}

**Not in this look (do not add any of these):**

{{absent}}

## Stand-ins (never copy these)

Never reproduce a real person's likeness, a photo or video frame, a logo, a brand or product name, or a copyrighted character. Where the reference has one, draw a stand-in built the same way, in the same place, at the same size and in the same colours:

- a photo or video inset becomes a flat panel in its dominant colours with one simple generic silhouette (head and shoulders), keeping the frame, border and any label around it;
- a portrait, caricature or avatar of a real person becomes a clearly different, generic person drawn with exactly the same construction (same shape language, shading, line weight, proportions, pose, size and crop). Change who it is: a different hair and beard colour and style (or none), different headwear or none (never the same hat with the same badge), different or no glasses, different clothes in another colour from the look's palette. Someone who knows the original must not recognise them;
- a logo becomes a simple generic mark (a dot, a ring, a plain five-point star) of the same size and colour, never the reference logo's own shape (if theirs is a many-rayed burst, yours is not a burst);
- a brand or product name becomes placeholder words of about the same length ("App Name"); ordinary words stay as they are.

## What the art director found wrong in our close-up

{{issues}}

{{note}}

## How to work

1. Compare the two close-ups piece by piece before drawing: position, size, tilt, the exact outline, how many shapes each piece is made of, the ends and corners of every stroke, and what is NOT there in the reference.
2. Rebuild the pieces that differ. Trace the reference's shapes with your eyes on the grid: if the mouth spans x 250-370 at y 1060-1120 in the reference, yours does too.
3. Match the line language exactly: where the reference's ends and corners are round, yours are round (`stroke-linecap="round"`, `stroke-linejoin="round"`, or closed shapes whose tips are arcs). No pointed tips, no hard corners, no perfectly straight symmetric construction where the reference leans.
4. Match the attitude: tilt, asymmetry and expression. Brows, eyes and mouth must give the same expression as the reference.
5. Do not add anything the reference doesn't have (shadow strips, highlights, extra folds). Do not simplify away what it does have (separate fingers, a connector, a rim).
6. Stay in canvas coordinates. Do not move the part somewhere else; shapes may run past the area's edge only where they naturally continue (an arm, a neck).
7. Never paint a shape in a background colour to fake a gap, to hide something or to trim another part. A gap is made by the outline of the shapes around it. If matching the reference needs a piece that is not yours to change, leave it and say so in `notes`.

## The current SVG of this part

It is drawn in these group(s): {{group_ids}}. Return every one of them, rewritten in full, with the same ids (they are swapped back into the picture at the same depth):

{{current}}

## SVG rules

- Each fragment is one `<g id="...">...</g>`. Allowed inside: `g`, `path`, `circle`, `ellipse`, `rect`, `line`, `polyline`, `polygon`, `text`, `tspan`, and `defs` with `linearGradient`, `radialGradient`, `stop`, `clipPath`, `mask`, `pattern`. A halftone or dot texture is a `pattern` of a few small circles used as a `fill`, never hundreds of separate circles.
- Not allowed: `image`, `use`, `script`, `style`, `foreignObject`, `filter`, `class`, CSS, external references, comments.
- Every gradient, clipPath, mask and pattern id you define starts with `rc-{{region_id}}-`.
- Fonts for `<text>`: {{fonts}}
- Each fragment under 24 KB.

Return JSON: `{"fragments": [{"id": "...", "svg": "<g id=\"...\">...</g>"}], "notes": "what you changed, in one or two sentences"}`.
