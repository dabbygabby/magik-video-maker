Paint one camera angle of a location for a 2D flat-vector storytelling reel (vertical 9:16), as a single layered SVG. Characters and props are placed on top later; your art is the stage, and it must look like a real, specific place seen from a specific camera position, not a generic backdrop.

Series style: {{style}}

The location: {{setting}}

This angle: **{{angle}}** — {{brief}}

Canvas: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1296 2304" preserveAspectRatio="xMidYMid slice">` (20% larger than the 1080×1920 frame so the camera can push and pan; the frame is the centre 1080×1920, i.e. x 108–1188, y 192–2112).

Required groups, back to front, and nothing outside them:
- `<g id="sky">`: sky or far darkness, gradients allowed.
- `<g id="far">`: distant tree line, village silhouettes, hills.
- `<g id="mid">`: the main surfaces — tree trunks, bushes, the path's edges.
- `<g id="ground">`: the ground plane the characters stand on, with its texture and a soft light pool where the light falls.
- `<g id="fg-left">` and `<g id="fg-right">`: foreground shapes that pass in front of the characters (a dark trunk edge, hanging branches, tall grass), **confined to the outer 18% of the width** (x < 233 and x > 1063). Nothing else in front of the characters.

Composition rules (these were the problems last time, follow them exactly):
- The **stage band** (viewBox y 492–1392 = frame y 300–1200) is where characters stand: keep it open and readable, no busy shapes crossing it.
- The walkable **ground line** sits at viewBox y {{ground_y}} (frame y {{ground_y_frame}}). Put `data-ground-y="{{ground_y}}"` on `#ground`.
- The **caption band** (viewBox y 1248–1464) must be **dark and plain**: darkest ground colours only, no sky, horizon, glow or bright path across it. Let the ground darken towards the bottom.
- At least four depth values (sky, far, mid, ground) with atmospheric perspective (farther = lighter and less saturated).
- Shapes only: no text. Under 30 KB; suggest detail with a few well-placed shapes.

Allowed elements: g, path, circle, ellipse, rect, line, polyline, polygon, linearGradient/radialGradient in defs. Not allowed: text, image, use, script, style, foreignObject, filter, mask, clipPath, class, CSS, comments.

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence"}`.
