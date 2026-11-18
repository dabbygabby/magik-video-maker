Upgrade the rig of an existing, approved cartoon character drawing so it can walk and hold things. **Do not change how it looks.** Keep every shape, colour, proportion and detail; only regroup shapes and add anchors.

The approved drawing:
<svg_in>
{{svg}}
</svg_in>

Changes (and nothing else):
1. Put the legs (each leg with its foot/shoe, plus that side's trouser or dress part below the hips if it is drawn as a separate shape) into two new groups inside `#body`: `<g id="leg-l" data-pivot="X Y">` (the leg on the viewer's left) and `<g id="leg-r" data-pivot="X Y">`, with the pivot at the hip joint. If the legs are hidden by a long dress or kurta, group the visible lower legs and feet. Keep the drawing order (legs behind the torso shapes that overlap them).
2. Add `data-hand="X Y"` to `#arm-l` and `#arm-r`: the centre of the palm in viewBox units, where a held prop will be attached.
3. Keep every existing id, `data-pivot`, opacity and group exactly as it is (`body`, `head`, `brows`, `eyes`, `eye-l`, `eye-r`, the three mouths, `arm-l`, `arm-r`, accessories).

Rules: same viewBox, same allowed elements as the original (no text, image, use, script, style, filter, mask, clipPath, class, CSS, comments); ids only on named groups and gradients.

Return JSON: `{"svg": "<svg …>…</svg>", "notes": "one sentence: which shapes went into each leg group"}`.
