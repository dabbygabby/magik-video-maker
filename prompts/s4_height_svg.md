Redraw an approved cartoon character's **{{view_label}}** **{{height_label}}**: {{height_brief}}. It must be unmistakably the same character (head shape, hair, face features, outfit, palette, accessories, proportions), because shots cut between this drawing and the eye-level one.

The character:
{{character}}

The approved eye-level drawing (reuse its shapes, colours and details as literally as the new camera height allows):
<source_svg>
{{source_svg}}
</source_svg>

Canvas: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900">`, no width/height, feet resting at y ≈ 880 with the ground point at (300, 880), exactly where the eye-level drawing's feet are; the figure is about as tall as the eye-level drawing, and uses its exact colours.

Structure (exactly the eye-level drawing's groups):
{{structure}}
Pivots: hips, shoulders, base of the neck. `data-hand` = palm centre. Arms rotate ±60° without detaching; eyes blink by vertical scaling; the three mouths share one place. {{faces}}

Drawing rules: flat fills from the palette plus tints, soft shapes, minimal warm dark-brown outlines (never pure black). Allowed: g, path, circle, ellipse, rect, line, polyline, polygon, gradients in defs. Not allowed: text, image, use, script, style, foreignObject, filter, mask, clipPath, class, CSS, comments. Under 30 KB.

{{rules:s4_height_svg.drawing}}

{{change_request}}

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence"}`.
