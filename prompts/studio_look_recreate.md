You are a senior vector illustrator. Rebuild the attached reference artwork as one SVG, as faithfully as you can. This is a calibration: we are learning how to draw in this look, so the point is to match **how it is drawn** (framing, construction, line quality, attitude, shading, light, colour, title), not to be loose and not to "improve" it.

Attached images: {{images_note}}

Look: {{name}}. Round {{round}}.

The canvas is 1080 units wide and {{canvas_h}} units high (`viewBox="0 0 1080 {{canvas_h}}"`), the same coordinates as the grid labels. Read positions off the grid.

## What the reference has that you leave out

{{ignore}}

Leave out the app interface and the small word-by-word subtitle. Keep the designed title if there is one.

## Stand-ins (never copy these)

Never reproduce a real person's likeness, a photo or video frame, a logo, a brand or product name, or a copyrighted character. Where the reference has one, draw a stand-in built the same way, in the same place, at the same size and in the same colours:

- a photo or video inset becomes a flat panel in its dominant colours with one simple generic silhouette (head and shoulders), keeping the frame, border and any label around it;
- a portrait, caricature or avatar of a real person becomes a clearly different, generic person drawn with exactly the same construction (same shape language, shading, line weight, proportions, pose, size and crop). Change who it is: a different hair and beard colour and style (or none), different headwear or none (never the same hat with the same badge), different or no glasses, different clothes in another colour from the look's palette. Someone who knows the original must not recognise them;
- a logo becomes a simple generic mark (a dot, a ring, a plain five-point star) of the same size and colour, never the reference logo's own shape (if theirs is a many-rayed burst, yours is not a burst);
- a brand or product name becomes placeholder words of about the same length ("App Name"); ordinary words stay as they are.

## Measurements read off the grid (canvas units)

{{measurements}}

## What matters most (get these right first)

{{must_capture}}

## The rules of this look

{{rules}}

**Not in this look (do not add any of these):**

{{absent}}

## The art director's breakdown of the other layers

{{analysis}}

{{revision}}

## How to build it

Work like an illustrator, back to front, big shapes before detail:

1. **Lay it out from the measurements.** Put the subject's box, the head, the props and the title lines where the numbers say. If the subject is cut by a frame edge in the reference, cut it the same way: draw past the canvas edge. Keep the tilts: if the head leans 8°, the head and everything on it leans 8°. Nothing in this kind of art is perfectly upright and symmetric unless the reference is.
2. **Background** (`<g id="bg">`): the wash or gradient with the reference's real colours, far shapes and patterns in the tones they have there, decorations at their real sizes and counts.
3. **Glow** (`<g id="glow">`): halos, light discs and radial glows behind the subject. Match size and how hard or soft the edge is: a disc with a defined edge is a flat circle, not a blur.
4. **Subject** (`<g id="subject">`): the main figure or object, built from the pieces listed under "Regions" below. Silhouette first: the outline of the whole figure, including the gaps where the background shows through between an arm and the body. Then each part: a base shape, then only the shadow or highlight shapes the reference really has, clipped to the base (`clipPath`).
5. **Foreground** (`<g id="fg">`): shapes in front of the subject or overlapping the frame edges.
6. **Title** (`<g id="title">`): same words, line breaks, positions and sizes, same accent colour. Use `<text>` with `text-anchor="middle"`. Fonts you have: {{fonts}} Set every piece of text in the artwork (titles, labels, words on cards and screens) with them, each in the face that matches its kind. Give each line enough `letter-spacing` and line gap that letters and lines never touch each other. A stroke in the fill colour (`stroke-width` 4-12, `stroke-linejoin="round"`) makes letters rounder and fatter; an outline in another colour goes on a copy of the text underneath with a wider stroke. Omit the group if the reference has no title.

Line quality: follow the look's corner language exactly. Where it says ends and corners are round, use `stroke-linecap="round"`, `stroke-linejoin="round"` and curves that never come to a point: a smile is a thick curved stroke or a shape with rounded tips, never a crescent with sharp corners. Use cubic Béziers with few points.

## Regions (each is its own group, refined in close-up afterwards)

{{regions}}

Draw each region's pieces inside a group with exactly that region's group id, placed where it belongs in the stacking order (inside `subject`, or inside `title` for the title). If a region's pieces sit at two different depths (one hand in front of a prop, the other behind it), use a second group with the suffix `-b` (`r-hands` and `r-hands-b`). Everything that belongs to a region goes in its group(s); a first decent version is enough here.

## SVG rules

- `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 {{canvas_h}}">`, top-level groups in this order with these ids: `bg`, `glow`, `subject`, `fg`, `title` (omit a group only if the reference has nothing for it).
- Allowed elements: `g`, `path`, `circle`, `ellipse`, `rect`, `line`, `polyline`, `polygon`, `text`, `tspan`, and `defs` with `linearGradient`, `radialGradient`, `stop`, `clipPath`, `mask`, `pattern`. A halftone or dot texture is a `pattern` of a few small circles used as a `fill`, never hundreds of separate circles.
- Not allowed: `image`, `use`, `script`, `style`, `foreignObject`, `filter`, `class`, CSS, external references, comments.
- Every gradient, clipPath, mask and pattern id starts with `rc-`.
- Under 70 KB.

Return JSON: `{"svg": "<svg ...>...</svg>", "notes": "what you matched and what you could not, in two sentences"}`.
