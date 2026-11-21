You are preparing a reference artwork for an illustrator who will rebuild it as SVG. The attached image is the reference with a **measuring grid** drawn over it: lines every 100 canvas units, labelled along the top and left edges. The canvas is 1080 units wide and {{canvas_h}} units high, and it is the same coordinate system the SVG will use. Read positions off the grid; do not guess.

Look: {{name}}

What this artwork has to get right:

{{must_capture}}

Return three things.

## 1. `overlays`

The reference is a phone screenshot, so app interface sits on top of the artwork: status bar text and icons, back and plus icons, the column of like / comment / share / send / save icons with their counts, the account row, the post caption text. Give a tight box `[x0, y0, x1, y1]` in canvas units around each group of interface elements (at most 8 boxes). They will be ignored when our drawing is compared with the reference. Do not box the designed title or anything that belongs to the artwork.

## 2. `measurements`

10-16 statements an illustrator can draw from, each with numbers in canvas units read off the grid. Cover: the subject's bounding box and where it is cut by the frame edges; the head's box and its tilt in degrees; each eye's centre and size; the mouth's box; brows; the hat, hair or headgear box and tilt; each hand's box; each prop's box, tilt and where it touches the figure; the halo or glow's centre and radius; each title line's centre x, baseline y and cap height; places where the background shows through between shapes (give the gap's box). Write them like "Head: box x 180-400, y 880-1180, tilted about 8° anticlockwise".

## 3. `regions`

The 3-5 parts that deserve close-up work, most important first. Each one is `{id, what, box, parts}`:

- `id`: short kebab-case name. Use `face` for the head and everything on it when there is a face, `title` for the designed title when there is one, then whatever else carries the look: `hands`, `body` (torso, coat and arms as a silhouette, without the face, hands and props), `prop-<name>` for an important object.
- `what`: one sentence saying what is inside and what must be right about it.
- `box`: `[x0, y0, x1, y1]` in canvas units, with a margin of about 60 units around the part, clipped to the canvas.
- `parts`: the pieces that belong to this region, as short names (`head`, `hat`, `pom-pom`, `brows`, `eye-l`, `eye-r`, `nose`, `mouth`, `ear`...).

Do not return `body` unless its box is much smaller than the canvas: the rest of the figure (torso, clothes, sleeves, legs) is always added as a part of its own.

Name and describe regions by what they are, never by who or which brand (`presenter`, `phone`, `card`, `video-inset`).

Regions are separate pieces of the drawing: a piece belongs to one region only (the hands are not part of `body`; a held object is its own region or part of `hands`, not both).

Return JSON: `{"overlays": [...], "measurements": [...], "regions": [...]}`.
