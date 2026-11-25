Repaint one camera angle of a location for a 2D flat-vector storytelling reel (vertical 9:16) from a different camera height, as a single layered SVG. Characters and props are placed on top later; your art is the stage. It must be the SAME place as the eye-level angle below, not a new one.

Series style: {{style}}

The location: {{setting}}

This angle: **{{angle}}** ({{camera}}): {{description}}

Paint exactly the same place as this eye-level angle: the same objects in the same places, the same palette and the same light, now seen **{{height_label}}**: {{height_brief}}.

The eye-level angle, in full:
<eye_svg>
{{eye_svg}}
</eye_svg>

Canvas: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1296 2304" preserveAspectRatio="xMidYMid slice">` (20% larger than the 1080×1920 frame so the camera can push and pan; the frame is the centre 1080×1920, i.e. x 108–1188, y 192–2112).

Required groups, back to front, and nothing outside them:
- `<g id="sky">`: sky or far darkness, gradients allowed.
- `<g id="far">`: distant tree line, village silhouettes, hills, far walls.
- `<g id="mid">`: the main surfaces and furniture.
- `<g id="ground">`: the ground plane the characters stand on, with its texture and a soft light pool where the light falls.
- `<g id="fg-left">` and `<g id="fg-right">`: foreground shapes that pass in front of the characters, **confined to the outer 18% of the width** (x < 233 and x > 1063). Nothing else in front of the characters.

Composition rules:
- The **stage band** (viewBox y 492–1392 = frame y 300–1200) is where characters stand: keep it open and readable, no busy shapes crossing it.
- The caption band (viewBox y 1248–1464, centre of the frame) must stay dark and plain: no bright sky, glow or pale path there. A low camera's horizon may fall inside it: keep that edge (the foot of the far wall, the tree line) dark and soft.
- The walkable **ground line** sits at viewBox y {{ground_y}} (frame y {{ground_y_frame}}). Put `data-ground-y="{{ground_y}}"` and `data-horizon-y="{{horizon_y}}"` on `#ground`.
- {{horizon_note}}
{{set_rules}}
- Shapes only: no text. Under 30 KB; suggest detail with a few well-placed shapes.

Living groups carry `data-motion`, optional `data-pivot="x y"`, `data-amp` and `data-period` attributes (the animation kit moves them). Allowed elements: g, path, circle, ellipse, rect, line, polyline, polygon, linearGradient/radialGradient in defs. Not allowed: text, image, use, script, style, foreignObject, filter, mask, clipPath, class, CSS, comments.

{{change_request}}

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence"}`.
