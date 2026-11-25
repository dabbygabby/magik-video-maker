Redraw an approved cartoon character in a **{{view_label}}**: {{view_brief}}. It must be unmistakably the same character (head shape, hair, face features, outfit, palette, accessories, proportions), because shots cut between this view and the front view.

The character:
{{character}}

The approved front view (reuse its shapes, colours and details as literally as the turn allows):
<front_svg>
{{front_svg}}
</front_svg>

Canvas: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 900">`, no width/height, feet resting at y ≈ 880 with the ground point at (300, 880); the figure fills 75–95% of the height and is exactly as tall as the front view, with the same head size and the front view's exact colours.

Structure (exactly the front view's groups, plus legs and hands):
{{structure}}
Pivots: hips, shoulders, base of the neck. `data-hand` = palm centre. Arms rotate ±60° without detaching; eyes blink by vertical scaling; the three mouths share one place. {{faces}}

Drawing rules: flat fills from the palette plus tints, soft shapes, minimal warm dark-brown outlines (never pure black). Allowed: g, path, circle, ellipse, rect, line, polyline, polygon, gradients in defs. Not allowed: text, image, use, script, style, foreignObject, filter, mask, clipPath, class, CSS, comments. Under 30 KB.

{{rules:s4_view_svg.drawing}}

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence"}`.
