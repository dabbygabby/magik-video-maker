Draw one prop for a 2D flat-vector storytelling reel, in exactly the same style as the story's characters (flat fills, soft shapes, warm low-key palette, minimal warm dark-brown outlines, never pure black). It will be placed in many shots, next to the characters, so it must read clearly at phone size and look solid and well-made: correct anatomy for animals, believable proportions, a few well-chosen details. No cartoonish distortion beyond the characters' own style.

Series style: {{style}}

A character from the same story, for scale and style reference:
<character_svg>
{{reference_svg}}
</character_svg>

The prop: **{{prop_id}}** — {{brief}}

Canvas: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="{{viewbox}}">`, no width/height. Ground point {{ground}} (where it rests on the ground, or for hand-held props the bottom centre). Fill the canvas generously; nothing outside the viewBox.

Named groups for animation (as listed in the brief) as `<g id="…">`, with `data-pivot="X Y"` on any group that rotates. {{anchors}} A part that hangs loose and should swing on its own when the prop moves (the cloth of a flag, a rope's end, a handkerchief, a tassel, a tail) is a group `<g id="cloth" data-drag="0.7" data-pivot="X Y">`: `data-drag` from 0.05 (stiff) to 1 (very floppy), the pivot where it hangs from; no `transform` on it or around it.

Allowed elements: g, path, circle, ellipse, rect, line, polyline, polygon, gradients in defs. Not allowed: text, image, use, script, style, foreignObject, filter, mask, clipPath, class, CSS, comments. Under 25 KB.

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence"}`.
