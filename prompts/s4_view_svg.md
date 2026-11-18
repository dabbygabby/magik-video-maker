Redraw an approved cartoon character in a **three-quarter view**: body and face turned about 40° towards the viewer's right, so we see the front of the face and a bit of its left side, the far eye slightly smaller, the nose pointing right. It must be unmistakably the same character (head shape, hair, face features, outfit, palette, accessories, proportions), because shots cut between this view and the front view.

The character:
{{character}}

The approved front view (reuse its shapes, colours and details as literally as the turn allows):
<front_svg>
{{front_svg}}
</front_svg>

Canvas: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900">`, no width/height, feet resting at y ≈ 880 with the ground point at (300, 880); the figure fills 75–95% of the height.

Structure (exactly the front view's groups, plus legs and hands):
```
<g id="body" data-pivot="300 880">
  <g id="leg-l" data-pivot="X Y">…</g> <g id="leg-r" data-pivot="X Y">…</g>   ← hips
  … torso, clothing …
  <g id="arm-l" data-pivot="X Y" data-hand="X Y">…</g>                      ← far arm, partly behind the torso
  <g id="arm-r" data-pivot="X Y" data-hand="X Y">…</g>                      ← near arm
  <g id="head" data-pivot="X Y"> … <g id="brows"/> <g id="eyes"><g id="eye-l"/><g id="eye-r"/></g>
     <g id="mouth-closed"/> <g id="mouth-half" opacity="0"/> <g id="mouth-open" opacity="0"/> … accessories … </g>
</g>
```
Pivots: hips, shoulders, base of the neck. `data-hand` = palm centre. Arms rotate ±60° without detaching; eyes blink by vertical scaling; the three mouths share one place.

Drawing rules: flat fills from the palette plus tints, soft shapes, minimal warm dark-brown outlines (never pure black). Allowed: g, path, circle, ellipse, rect, line, polyline, polygon, gradients in defs. Not allowed: text, image, use, script, style, foreignObject, filter, mask, clipPath, class, CSS, comments. Under 30 KB.

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence"}`.
