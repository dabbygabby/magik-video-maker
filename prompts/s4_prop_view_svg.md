Draw a prop from a 2D flat-vector storytelling reel from another side. A shot's camera sees it from there, so it must be unmistakably the same object: same build, same proportions, same colours, same details, just turned.

Series style: {{style}}

The prop: **{{prop_id}}** ({{description}}). Its drawing shows it {{drawn_label}}:
<prop_svg>
{{prop_svg}}
</prop_svg>

Draw it **{{view_label}}**: {{view_brief}}.

How to turn it:
- Keep every part the drawing has (wheels, lights, buttons, handle, straps, labels as shapes), placed where they really are on the object; parts on the side we can't see now are left out, and parts that only show from this side (its other face, its back, its thickness) are drawn plainly in the same colours.
- Same canvas: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="{{viewbox}}">`, no width/height. It rests on the same ground point {{ground}} and is about as tall as the drawing above; it may be narrower or wider, the way the object really is from this side, centred on the ground point.
- Reuse the drawing's exact hex colours, outline colour and outline width; no new colours.
- Keep these named groups with the same ids (and a `data-pivot` where noted): {{groups}}. {{anchors}}

{{change_request}}

Allowed elements: g, path, circle, ellipse, rect, line, polyline, polygon, gradients in defs. Not allowed: text, image, use, script, style, foreignObject, filter, mask, clipPath, class, CSS, comments. Under 25 KB.

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence"}`.
